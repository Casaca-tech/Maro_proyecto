"""
Lógica de negocio del inventario.
Todas las operaciones que cambian el stock pasan por aquí y se ejecutan dentro
de una transacción (transaction.atomic) con bloqueo de filas: o se guarda todo
o no se guarda nada (RNF05 - integridad).
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import IntegerField, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import (Alerta, Configuracion, Lote, Movimiento, Producto,
                     RegistroAuditoria)


class StockError(Exception):
    """Error de negocio (stock insuficiente, cantidad inválida, etc.)."""


# ---------------------------------------------------------------- auditoría
def registrar_auditoria(usuario, accion, entidad='', entidad_id='', detalle='', request=None):
    ip = request.META.get('REMOTE_ADDR') if request is not None else None
    RegistroAuditoria.objects.create(
        usuario=usuario if (usuario is not None and usuario.pk) else None,
        accion=accion, entidad=entidad, entidad_id=str(entidad_id or ''),
        detalle=detalle, ip=ip,
    )


# ---------------------------------------------------------------- alertas
ESTADOS_ABIERTOS = [Alerta.ACTIVA, Alerta.ATENDIDA, Alerta.DESCARTADA]


def evaluar_bajo_stock(producto, stock=None):
    """
    RF05: crea la alerta si stock < mínimo; si ya no hay problema, cierra
    las alertas abiertas como RESUELTA.
    """
    if stock is None:
        stock = producto.stock_total()
    abiertas = Alerta.objects.filter(producto=producto, tipo=Alerta.BAJO_STOCK,
                                     estado__in=ESTADOS_ABIERTOS)
    if producto.activo and stock < producto.stock_minimo:
        detalle = f'Stock actual ({stock}) es menor al mínimo ({producto.stock_minimo})'
        if abiertas.exists():
            abiertas.filter(estado=Alerta.ACTIVA).update(detalle=detalle)
        else:
            Alerta.objects.create(producto=producto, tipo=Alerta.BAJO_STOCK,
                                  estado=Alerta.ACTIVA, detalle=detalle)
    else:
        abiertas.update(estado=Alerta.RESUELTA)


def sincronizar_alertas_vencimiento(lotes=None):
    """
    RF06: alerta por cada lote con stock que vence dentro del período
    configurable (o que ya venció). `lotes` limita el análisis a un queryset.
    """
    dias = Configuracion.obtener().dias_alerta_vencimiento
    hoy = timezone.localdate()
    limite = hoy + timedelta(days=dias)

    base = Lote.objects.all() if lotes is None else lotes
    en_riesgo = base.filter(cantidad_actual__gt=0, fecha_vencimiento__isnull=False,
                            fecha_vencimiento__lte=limite, producto__activo=True
                            ).select_related('producto')
    ids_en_riesgo = []
    for lote in en_riesgo:
        ids_en_riesgo.append(lote.pk)
        restantes = (lote.fecha_vencimiento - hoy).days
        if restantes >= 0:
            detalle = f'El lote {lote.numero_lote} vence en {restantes} días'
        else:
            detalle = f'El lote {lote.numero_lote} venció hace {-restantes} días'
        abiertas = Alerta.objects.filter(lote=lote, tipo=Alerta.VENCIMIENTO,
                                         estado__in=ESTADOS_ABIERTOS)
        if abiertas.exists():
            abiertas.filter(estado=Alerta.ACTIVA).update(detalle=detalle)
        else:
            Alerta.objects.create(producto=lote.producto, lote=lote,
                                  tipo=Alerta.VENCIMIENTO, estado=Alerta.ACTIVA,
                                  detalle=detalle)

    # Alertas cuya condición ya no se cumple (lote agotado, fecha corregida, etc.)
    cerrar = Alerta.objects.filter(tipo=Alerta.VENCIMIENTO, lote__isnull=False,
                                   estado__in=ESTADOS_ABIERTOS).exclude(lote_id__in=ids_en_riesgo)
    if lotes is not None:
        cerrar = cerrar.filter(lote__in=lotes)
    cerrar.update(estado=Alerta.RESUELTA)


def sincronizar_alertas():
    """Recalcula TODAS las alertas (dashboard, pantalla de alertas y comando programado)."""
    productos = Producto.objects.annotate(
        stock=Coalesce(Sum('lotes__cantidad_actual'), 0, output_field=IntegerField()))
    for producto in productos:
        evaluar_bajo_stock(producto, stock=producto.stock)
    sincronizar_alertas_vencimiento()


# ---------------------------------------------------------------- movimientos
def _crear_movimiento(*, lote, usuario, tipo, cantidad, observacion='', origen=None):
    return Movimiento.objects.create(
        lote=lote, usuario=usuario, tipo=tipo, cantidad=cantidad,
        stock_lote_resultante=lote.cantidad_actual,
        observacion=observacion, movimiento_origen=origen)


@transaction.atomic
def registrar_entrada(*, usuario, producto, numero_lote, cantidad,
                      fecha_vencimiento=None, observacion=''):
    """RF02: entrada de productos. Crea el lote si no existe o suma a uno existente."""
    if not cantidad or cantidad <= 0:
        raise StockError('La cantidad debe ser mayor que cero.')
    if not producto.activo:
        raise StockError('El producto está desactivado.')

    lote, creado = Lote.objects.select_for_update().get_or_create(
        producto=producto, numero_lote=numero_lote.strip(),
        defaults={'fecha_vencimiento': fecha_vencimiento,
                  'fecha_ingreso': timezone.localdate(), 'cantidad_actual': 0})

    if not creado and fecha_vencimiento:
        if lote.fecha_vencimiento and lote.fecha_vencimiento != fecha_vencimiento:
            raise StockError(f'El lote {lote.numero_lote} ya existe con otra fecha de vencimiento '
                             f'({lote.fecha_vencimiento:%d-%m-%Y}).')
        lote.fecha_vencimiento = fecha_vencimiento

    lote.cantidad_actual += cantidad
    lote.save()
    mov = _crear_movimiento(lote=lote, usuario=usuario, tipo=Movimiento.ENTRADA,
                            cantidad=cantidad, observacion=observacion)
    evaluar_bajo_stock(producto)
    sincronizar_alertas_vencimiento(Lote.objects.filter(pk=lote.pk))
    return mov


@transaction.atomic
def registrar_salida(*, usuario, lote, cantidad, observacion=''):
    """RF02: salida desde un lote. No permite dejar el stock en negativo."""
    lote = Lote.objects.select_for_update().select_related('producto').get(pk=lote.pk)
    if not cantidad or cantidad <= 0:
        raise StockError('La cantidad debe ser mayor que cero.')
    if cantidad > lote.cantidad_actual:
        raise StockError(f'Stock insuficiente: el lote {lote.numero_lote} solo tiene '
                         f'{lote.cantidad_actual} unidades.')
    lote.cantidad_actual -= cantidad
    lote.save()
    mov = _crear_movimiento(lote=lote, usuario=usuario, tipo=Movimiento.SALIDA,
                            cantidad=-cantidad, observacion=observacion)
    evaluar_bajo_stock(lote.producto)
    sincronizar_alertas_vencimiento(Lote.objects.filter(pk=lote.pk))
    return mov


@transaction.atomic
def registrar_ajuste(*, usuario, lote, nueva_cantidad, observacion):
    """RF08: ajuste de inventario (conteo físico). La observación es obligatoria."""
    lote = Lote.objects.select_for_update().select_related('producto').get(pk=lote.pk)
    if nueva_cantidad < 0:
        raise StockError('La nueva cantidad no puede ser negativa.')
    delta = nueva_cantidad - lote.cantidad_actual
    if delta == 0:
        raise StockError('La cantidad indicada es igual al stock actual del lote.')
    lote.cantidad_actual = nueva_cantidad
    lote.save()
    mov = _crear_movimiento(lote=lote, usuario=usuario, tipo=Movimiento.AJUSTE,
                            cantidad=delta, observacion=observacion)
    evaluar_bajo_stock(lote.producto)
    sincronizar_alertas_vencimiento(Lote.objects.filter(pk=lote.pk))
    return mov


@transaction.atomic
def anular_movimiento(*, usuario, movimiento, motivo):
    """RF08: anula un movimiento generando el movimiento contrario (no se borra nada)."""
    movimiento = Movimiento.objects.select_for_update().get(pk=movimiento.pk)
    if movimiento.anulado or movimiento.tipo == Movimiento.ANULACION:
        raise StockError('Este movimiento no se puede anular (ya está anulado o es una anulación).')
    lote = Lote.objects.select_for_update().select_related('producto').get(pk=movimiento.lote_id)
    delta = -movimiento.cantidad
    if lote.cantidad_actual + delta < 0:
        raise StockError('No se puede anular: el stock del lote quedaría negativo '
                         '(parte de esa mercadería ya fue utilizada).')
    lote.cantidad_actual += delta
    lote.save()
    mov = _crear_movimiento(lote=lote, usuario=usuario, tipo=Movimiento.ANULACION, cantidad=delta,
                            observacion=f'Anula movimiento #{movimiento.pk}. Motivo: {motivo}',
                            origen=movimiento)
    movimiento.anulado = True
    movimiento.save(update_fields=['anulado'])
    evaluar_bajo_stock(lote.producto)
    sincronizar_alertas_vencimiento(Lote.objects.filter(pk=lote.pk))
    return mov
