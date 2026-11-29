"""
Controladores (vistas) del sistema.
  - Vistas web (FBV) protegidas por rol con @permiso_requerido.
  - ViewSets de Django Rest Framework al final del archivo (API JSON en /api/).
"""
import csv
from datetime import datetime, time, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, IntegerField, ProtectedError, Q, Sum
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from rest_framework import viewsets

from . import serializer
from .forms import (AjusteForm, AnularForm, CategoriaForm, ConfiguracionForm,
                    DetalleFormSet, EntradaForm, EntradaRapidaForm,
                    OrdenCompraForm, ProductoForm, SalidaForm, UsuarioForm)
from .models import (Alerta, Categoria, Configuracion, Lote, Movimiento,
                     OrdenCompra, Producto, RegistroAuditoria, Usuario)
from .permisos import PermisoPorRol, permiso_requerido, tiene_permiso
from .services import (StockError, anular_movimiento, evaluar_bajo_stock,
                       registrar_ajuste, registrar_auditoria, registrar_entrada,
                       registrar_salida, sincronizar_alertas)


# =====================================================================
# UTILIDADES
# =====================================================================
def _productos_con_stock():
    """Productos con la columna calculada `stock` (suma de sus lotes)."""
    return Producto.objects.select_related('categoria').annotate(
        stock=Coalesce(Sum('lotes__cantidad_actual'), 0, output_field=IntegerField()))


def _lotes_por_vencer(dias):
    """Lotes con stock que vencen dentro de `dias` días (o ya vencidos)."""
    limite = timezone.localdate() + timedelta(days=dias)
    return Lote.objects.filter(cantidad_actual__gt=0, fecha_vencimiento__isnull=False,
                               fecha_vencimiento__lte=limite, producto__activo=True)


def _paginar(request, queryset, por_pagina=25):
    pagina = Paginator(queryset, por_pagina).get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)
    return pagina, params.urlencode()


def _fecha(texto):
    try:
        return datetime.strptime(texto, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None


def _rango_fechas(request):
    """Lee ?desde=&hasta= (YYYY-MM-DD) y devuelve (desde, hasta, inicio_dt, fin_dt)."""
    desde, hasta = _fecha(request.GET.get('desde')), _fecha(request.GET.get('hasta'))
    inicio = timezone.make_aware(datetime.combine(desde, time.min)) if desde else None
    fin = timezone.make_aware(datetime.combine(hasta + timedelta(days=1), time.min)) if hasta else None
    return desde, hasta, inicio, fin


def _errores_a_mensajes(request, form):
    for campo, errores in form.errors.items():
        for error in errores:
            etiqueta = form.fields[campo].label if campo in form.fields else ''
            messages.error(request, f'{etiqueta}: {error}' if etiqueta else error)


def _form_generico(request, form, titulo, volver, boton='Guardar', subtitulo=''):
    return render(request, 'inventario/form_generico.html', {
        'form': form, 'titulo': titulo, 'volver_url': volver, 'boton': boton, 'subtitulo': subtitulo})


def _confirmar_eliminar(request, texto, volver):
    return render(request, 'inventario/confirmar_eliminar.html', {'texto': texto, 'volver_url': volver})


# =====================================================================
# DASHBOARD
# =====================================================================
@login_required
def dashboard(request):
    sincronizar_alertas()
    dias = Configuracion.obtener().dias_alerta_vencimiento
    activos = _productos_con_stock().filter(activo=True)
    contexto = {
        'total_productos': activos.count(),
        'bajo_stock': activos.filter(stock__lt=F('stock_minimo')).count(),
        'por_vencer': _lotes_por_vencer(dias).count(),
        'ordenes_pendientes': OrdenCompra.objects.filter(estado=OrdenCompra.PENDIENTE).count(),
        'movimientos': (Movimiento.objects.select_related('lote__producto', 'usuario')
                        [:8] if tiene_permiso(request.user, 'inventario.ver') else []),
        'alertas': (Alerta.objects.filter(estado=Alerta.ACTIVA).select_related('producto')[:5]
                    if tiene_permiso(request.user, 'alertas.ver') else []),
    }
    return render(request, 'inventario/dashboard.html', contexto)


# =====================================================================
# PRODUCTOS (RF01, RF03)  + modales "agregar / quitar stock"
# =====================================================================
@permiso_requerido('productos.ver')
def productos(request):
    q = request.GET.get('q', '').strip()
    filtro = request.GET.get('filtro', '')
    categoria = request.GET.get('categoria', '')
    dias = Configuracion.obtener().dias_alerta_vencimiento

    qs = Producto.objects.all()
    if q:
        qs = qs.filter(Q(nombre__icontains=q) | Q(descripcion__icontains=q))
    if categoria.isdigit():
        qs = qs.filter(categoria_id=categoria)
    if filtro == 'inactivos':
        qs = qs.filter(activo=False)
    elif filtro != 'todos':
        qs = qs.filter(activo=True)
    if filtro == 'vencimiento':
        qs = qs.filter(pk__in=_lotes_por_vencer(dias).values('producto_id'))

    qs = _productos_con_stock().filter(pk__in=qs.values('pk'))
    if filtro == 'bajo_stock':
        qs = qs.filter(stock__lt=F('stock_minimo'))

    lotes = []
    if tiene_permiso(request.user, 'inventario.operar'):
        lotes = (Lote.objects.filter(cantidad_actual__gt=0, producto__activo=True)
                 .select_related('producto').order_by(F('fecha_vencimiento').asc(nulls_last=True)))
    return render(request, 'inventario/productos_lista.html', {
        'productos': qs.order_by('nombre'), 'categorias': Categoria.objects.all(),
        'lotes': lotes, 'q': q, 'filtro': filtro, 'categoria_sel': categoria})


@permiso_requerido('productos.editar')
def producto_crear(request):
    form = ProductoForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        producto = form.save()
        evaluar_bajo_stock(producto)
        registrar_auditoria(request.user, 'CREAR', 'Producto', producto.pk, producto.nombre, request)
        messages.success(request, f'Producto «{producto.nombre}» registrado.')
        return redirect('productos')
    return _form_generico(request, form, 'Registrar producto', 'productos')


@permiso_requerido('productos.editar')
def producto_editar(request, pk):
    producto = get_object_or_404(Producto, pk=pk)
    form = ProductoForm(request.POST or None, instance=producto)
    if request.method == 'POST' and form.is_valid():
        producto = form.save()
        evaluar_bajo_stock(producto)
        registrar_auditoria(request.user, 'MODIFICAR', 'Producto', producto.pk, producto.nombre, request)
        messages.success(request, 'Producto actualizado.')
        return redirect('productos')
    return _form_generico(request, form, f'Editar producto: {producto.nombre}', 'productos')


@require_POST
@permiso_requerido('productos.editar')
def producto_toggle(request, pk):
    """RF01: desactivar / reactivar (no se borra para conservar el historial)."""
    producto = get_object_or_404(Producto, pk=pk)
    producto.activo = not producto.activo
    producto.save(update_fields=['activo'])
    evaluar_bajo_stock(producto)
    accion = 'ACTIVAR' if producto.activo else 'DESACTIVAR'
    registrar_auditoria(request.user, accion, 'Producto', producto.pk, producto.nombre, request)
    messages.success(request, f'Producto «{producto.nombre}» {"activado" if producto.activo else "desactivado"}.')
    return redirect('productos')


@permiso_requerido('productos.editar')
def producto_eliminar(request, pk):
    producto = get_object_or_404(Producto, pk=pk)
    if request.method == 'POST':
        try:
            nombre = producto.nombre
            producto.delete()
            registrar_auditoria(request.user, 'ELIMINAR', 'Producto', pk, nombre, request)
            messages.success(request, 'Producto eliminado.')
        except ProtectedError:
            messages.error(request, 'No se puede eliminar: el producto tiene lotes u órdenes asociadas. '
                                    'Use "Desactivar" para conservar el historial.')
        return redirect('productos')
    return _confirmar_eliminar(request, f'el producto «{producto.nombre}»', 'productos')


@require_POST
@permiso_requerido('inventario.operar')
def producto_agregar_stock(request, pk):
    """Modal pequeño: agregar stock (entrada) a un producto."""
    producto = get_object_or_404(Producto, pk=pk)
    form = EntradaRapidaForm(request.POST)
    if form.is_valid():
        try:
            registrar_entrada(usuario=request.user, producto=producto, **form.cleaned_data)
            messages.success(request, f'Se agregaron {form.cleaned_data["cantidad"]} unidades a «{producto.nombre}».')
        except StockError as error:
            messages.error(request, str(error))
    else:
        _errores_a_mensajes(request, form)
    return redirect('productos')


@require_POST
@permiso_requerido('inventario.operar')
def producto_quitar_stock(request, pk):
    """Modal pequeño: quitar stock (salida) de un lote del producto."""
    producto = get_object_or_404(Producto, pk=pk)
    form = SalidaForm(request.POST)
    if form.is_valid():
        lote = form.cleaned_data['lote']
        if lote.producto_id != producto.pk:
            messages.error(request, 'El lote seleccionado no pertenece a este producto.')
        else:
            try:
                registrar_salida(usuario=request.user, **form.cleaned_data)
                messages.success(request, f'Se quitaron {form.cleaned_data["cantidad"]} unidades de «{producto.nombre}».')
            except StockError as error:
                messages.error(request, str(error))
    else:
        _errores_a_mensajes(request, form)
    return redirect('productos')


# =====================================================================
# CATEGORÍAS
# =====================================================================
@permiso_requerido('productos.ver')
def categorias(request):
    form = CategoriaForm(request.POST or None)
    if request.method == 'POST':
        if not tiene_permiso(request.user, 'categorias.editar'):
            raise PermissionDenied
        if form.is_valid():
            categoria = form.save()
            registrar_auditoria(request.user, 'CREAR', 'Categoría', categoria.pk, categoria.nombre, request)
            messages.success(request, 'Categoría creada.')
            return redirect('categorias')
    return render(request, 'inventario/categorias.html', {
        'form': form, 'categorias': Categoria.objects.annotate(total=Count('productos'))})


@permiso_requerido('categorias.editar')
def categoria_editar(request, pk):
    categoria = get_object_or_404(Categoria, pk=pk)
    form = CategoriaForm(request.POST or None, instance=categoria)
    if request.method == 'POST' and form.is_valid():
        form.save()
        registrar_auditoria(request.user, 'MODIFICAR', 'Categoría', categoria.pk, categoria.nombre, request)
        messages.success(request, 'Categoría actualizada.')
        return redirect('categorias')
    return _form_generico(request, form, 'Editar categoría', 'categorias')


@permiso_requerido('categorias.editar')
def categoria_eliminar(request, pk):
    categoria = get_object_or_404(Categoria, pk=pk)
    if request.method == 'POST':
        try:
            nombre = categoria.nombre
            categoria.delete()
            registrar_auditoria(request.user, 'ELIMINAR', 'Categoría', pk, nombre, request)
            messages.success(request, 'Categoría eliminada.')
        except ProtectedError:
            messages.error(request, 'No se puede eliminar: tiene productos asociados.')
        return redirect('categorias')
    return _confirmar_eliminar(request, f'la categoría «{categoria.nombre}»', 'categorias')


# =====================================================================
# INVENTARIO: LOTES Y MOVIMIENTOS (RF02, RF04, RF08)
# =====================================================================
@permiso_requerido('inventario.ver')
def inventario(request):
    dias = Configuracion.obtener().dias_alerta_vencimiento
    lotes_qs = Lote.objects.select_related('producto')
    if request.GET.get('todos') != '1':
        lotes_qs = lotes_qs.filter(cantidad_actual__gt=0)
    lotes = list(lotes_qs.order_by(F('fecha_vencimiento').asc(nulls_last=True), 'producto__nombre'))
    for lote in lotes:
        lote.estado = lote.calcular_estado(dias)
    movimientos = Movimiento.objects.select_related('lote__producto', 'usuario')[:30]
    return render(request, 'inventario/inventario.html', {
        'lotes': lotes, 'movimientos': movimientos, 'dias': dias,
        'mostrar_todos': request.GET.get('todos') == '1'})


def _vista_movimiento(request, form_class, servicio, titulo, boton):
    form = form_class(request.POST or None, initial={'producto': request.GET.get('producto'),
                                                      'lote': request.GET.get('lote')})
    if request.method == 'POST' and form.is_valid():
        try:
            servicio(usuario=request.user, **form.cleaned_data)
        except StockError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, 'Movimiento registrado correctamente.')
            return redirect('inventario')
    return _form_generico(request, form, titulo, 'inventario', boton)


@permiso_requerido('inventario.operar')
def entrada_crear(request):
    return _vista_movimiento(request, EntradaForm, registrar_entrada, 'Registrar entrada de inventario', 'Registrar entrada')


@permiso_requerido('inventario.operar')
def salida_crear(request):
    return _vista_movimiento(request, SalidaForm, registrar_salida, 'Registrar salida de inventario', 'Registrar salida')


@permiso_requerido('inventario.operar')
def ajuste_crear(request):
    return _vista_movimiento(request, AjusteForm, registrar_ajuste, 'Ajuste de inventario (conteo físico)', 'Registrar ajuste')


@require_POST
@permiso_requerido('inventario.operar')
def movimiento_anular(request, pk):
    movimiento = get_object_or_404(Movimiento, pk=pk)
    form = AnularForm(request.POST)
    if form.is_valid():
        try:
            anular_movimiento(usuario=request.user, movimiento=movimiento, motivo=form.cleaned_data['motivo'])
            messages.success(request, f'Movimiento #{pk} anulado.')
        except StockError as error:
            messages.error(request, str(error))
    else:
        _errores_a_mensajes(request, form)
    return redirect('inventario')


# =====================================================================
# ALERTAS (RF05, RF06)
# =====================================================================
@permiso_requerido('alertas.ver')
def alertas(request):
    sincronizar_alertas()
    estado = request.GET.get('estado', Alerta.ACTIVA)
    tipo = request.GET.get('tipo', '')
    qs = Alerta.objects.select_related('producto', 'lote')
    if estado in dict(Alerta.ESTADOS):
        qs = qs.filter(estado=estado)
    if tipo in dict(Alerta.TIPOS):
        qs = qs.filter(tipo=tipo)
    pagina, querystring = _paginar(request, qs)
    return render(request, 'inventario/alertas.html', {
        'pagina': pagina, 'querystring': querystring, 'estado': estado, 'tipo': tipo,
        'estados': Alerta.ESTADOS, 'tipos': Alerta.TIPOS,
        'dias': Configuracion.obtener().dias_alerta_vencimiento})


@require_POST
@permiso_requerido('alertas.gestionar')
def alerta_accion(request, pk):
    alerta = get_object_or_404(Alerta, pk=pk)
    acciones = {'atender': Alerta.ATENDIDA, 'descartar': Alerta.DESCARTADA, 'reabrir': Alerta.ACTIVA}
    accion = request.POST.get('accion')
    if accion not in acciones:
        raise PermissionDenied
    alerta.estado = acciones[accion]
    alerta.save(update_fields=['estado'])
    registrar_auditoria(request.user, 'ALERTA_' + accion.upper(), 'Alerta', alerta.pk, alerta.detalle, request)
    messages.success(request, 'Alerta actualizada.')
    return redirect('alertas')


@require_POST
@permiso_requerido('alertas.configurar')
def alerta_eliminar(request, pk):
    alerta = get_object_or_404(Alerta, pk=pk)
    registrar_auditoria(request.user, 'ELIMINAR', 'Alerta', alerta.pk, alerta.detalle, request)
    alerta.delete()
    messages.success(request, 'Alerta eliminada.')
    return redirect('alertas')


@permiso_requerido('alertas.configurar')
def alertas_config(request):
    form = ConfiguracionForm(request.POST or None, instance=Configuracion.obtener())
    if request.method == 'POST' and form.is_valid():
        form.save()
        sincronizar_alertas()
        registrar_auditoria(request.user, 'CONFIGURAR', 'Configuración', 1,
                            f'Días alerta vencimiento = {form.cleaned_data["dias_alerta_vencimiento"]}', request)
        messages.success(request, 'Configuración guardada y alertas recalculadas.')
        return redirect('alertas')
    return _form_generico(request, form, 'Configuración de alertas', 'alertas',
                          subtitulo='Cantidad de días de anticipación con que se avisa que un lote está por vencer.')


@permiso_requerido('ordenes.editar')
def alerta_orden(request, pk):
    """Botón "Generar orden" de una alerta de bajo stock: abre la orden ya rellenada."""
    alerta = get_object_or_404(Alerta, pk=pk)
    producto = alerta.producto
    sugerida = max(producto.stock_minimo * 2 - producto.stock_total(), 1)
    return redirect(f"{reverse('orden_crear')}?producto={producto.pk}&cantidad={sugerida}")


# =====================================================================
# ÓRDENES DE COMPRA (RF07)
# =====================================================================
@permiso_requerido('ordenes.ver')
def ordenes(request):
    estado = request.GET.get('estado', '')
    qs = OrdenCompra.objects.select_related('usuario').annotate(items=Count('detalles')).order_by('-fecha_emision', '-id')
    if estado in dict(OrdenCompra.ESTADOS):
        qs = qs.filter(estado=estado)
    pagina, querystring = _paginar(request, qs)
    return render(request, 'inventario/ordenes_lista.html', {
        'pagina': pagina, 'querystring': querystring, 'estado': estado, 'estados': OrdenCompra.ESTADOS})


def _guardar_orden(request, orden=None):
    """Lógica común de crear / editar orden (cabecera + detalle en una transacción)."""
    es_nueva = orden is None
    base = orden or OrdenCompra()
    initial = []
    if es_nueva and request.method == 'GET' and request.GET.get('producto', '').isdigit():
        initial = [{'producto': request.GET['producto'],
                    'cantidad_solicitada': request.GET.get('cantidad') or 1}]
    form = OrdenCompraForm(request.POST or None, instance=base)
    formset = DetalleFormSet(request.POST or None, instance=base, initial=initial or None)
    if request.method == 'POST' and form.is_valid() and formset.is_valid():
        with transaction.atomic():
            orden = form.save(commit=False)
            if es_nueva:
                orden.usuario = request.user
            orden.save()
            formset.instance = orden
            formset.save()
        registrar_auditoria(request.user, 'CREAR' if es_nueva else 'MODIFICAR', 'OrdenCompra',
                            orden.pk, orden.codigo, request)
        messages.success(request, f'Orden {orden.codigo} guardada.')
        return redirect('orden_detalle', pk=orden.pk)
    return render(request, 'inventario/orden_form.html', {
        'form': form, 'formset': formset, 'orden': None if es_nueva else orden})


@permiso_requerido('ordenes.editar')
def orden_crear(request):
    return _guardar_orden(request)


@permiso_requerido('ordenes.editar')
def orden_editar(request, pk):
    orden = get_object_or_404(OrdenCompra, pk=pk)
    if orden.estado != OrdenCompra.PENDIENTE:
        messages.warning(request, 'Solo se pueden editar órdenes en estado Pendiente.')
        return redirect('orden_detalle', pk=pk)
    return _guardar_orden(request, orden)


@permiso_requerido('ordenes.ver')
def orden_detalle(request, pk):
    orden = get_object_or_404(OrdenCompra.objects.select_related('usuario'), pk=pk)
    return render(request, 'inventario/orden_detalle.html', {
        'orden': orden, 'detalles': orden.detalles.select_related('producto__categoria')})


@require_POST
@permiso_requerido('ordenes.editar')
def orden_estado(request, pk):
    orden = get_object_or_404(OrdenCompra, pk=pk)
    nuevo = request.POST.get('estado')
    if orden.estado != OrdenCompra.PENDIENTE or nuevo not in (OrdenCompra.RECIBIDA, OrdenCompra.CANCELADA):
        messages.error(request, 'Cambio de estado no permitido.')
    else:
        orden.estado = nuevo
        orden.save(update_fields=['estado'])
        registrar_auditoria(request.user, 'ESTADO_ORDEN', 'OrdenCompra', orden.pk, f'{orden.codigo} -> {nuevo}', request)
        messages.success(request, f'Orden {orden.codigo} marcada como {orden.get_estado_display()}.'
                         + (' Recuerde registrar la entrada de los productos en Movimientos.'
                            if nuevo == OrdenCompra.RECIBIDA else ''))
    return redirect('orden_detalle', pk=pk)


@permiso_requerido('ordenes.editar')
def orden_eliminar(request, pk):
    orden = get_object_or_404(OrdenCompra, pk=pk)
    if orden.estado != OrdenCompra.PENDIENTE:
        messages.error(request, 'Solo se pueden eliminar órdenes pendientes. Use "Cancelada" para las demás.')
        return redirect('orden_detalle', pk=pk)
    if request.method == 'POST':
        codigo = orden.codigo
        orden.delete()
        registrar_auditoria(request.user, 'ELIMINAR', 'OrdenCompra', pk, codigo, request)
        messages.success(request, 'Orden eliminada.')
        return redirect('ordenes')
    return _confirmar_eliminar(request, f'la orden {orden.codigo}', 'ordenes')


# =====================================================================
# REPORTES (RF09)
# =====================================================================
def _fmt(fecha):
    return fecha.strftime('%d-%m-%Y') if fecha else '—'


def _fmt_dt(dt):
    return timezone.localtime(dt).strftime('%d-%m-%Y %H:%M:%S')


def _reporte_stock(request, dias):
    qs = _productos_con_stock().filter(activo=True).order_by('nombre')
    filas = [[p.nombre, p.categoria.nombre, p.unidad_medida or '—', p.stock, p.stock_minimo,
              'Bajo mínimo' if p.stock < p.stock_minimo else 'OK'] for p in qs]
    return 'Stock actual', ['Producto', 'Categoría', 'Unidad', 'Stock actual', 'Stock mínimo', 'Estado'], filas


def _reporte_bajo_stock(request, dias):
    qs = _productos_con_stock().filter(activo=True, stock__lt=F('stock_minimo')).order_by('nombre')
    filas = [[p.nombre, p.categoria.nombre, p.stock, p.stock_minimo, p.stock_minimo - p.stock] for p in qs]
    return 'Productos bajo stock mínimo', ['Producto', 'Categoría', 'Stock actual', 'Stock mínimo', 'Faltante'], filas


def _reporte_vencimientos(request, dias):
    qs = _lotes_por_vencer(dias).select_related('producto').order_by('fecha_vencimiento')
    filas = [[l.producto.nombre, l.numero_lote, _fmt(l.fecha_vencimiento), l.dias_para_vencer,
              l.cantidad_actual, 'VENCIDO' if l.dias_para_vencer < 0 else 'Próximo a vencer'] for l in qs]
    return (f'Productos próximos a vencer (≤ {dias} días)',
            ['Producto', 'Lote', 'Vencimiento', 'Días restantes', 'Cantidad', 'Estado'], filas)


def _reporte_movimientos(request, dias):
    desde, hasta, inicio, fin = _rango_fechas(request)
    qs = Movimiento.objects.select_related('lote__producto', 'usuario')
    if inicio:
        qs = qs.filter(fecha__gte=inicio)
    if fin:
        qs = qs.filter(fecha__lt=fin)
    filas = [[_fmt_dt(m.fecha), m.lote.producto.nombre, m.lote.numero_lote, m.get_tipo_display(),
              f'{m.cantidad:+d}', m.usuario.nombre_completo, m.observacion] for m in qs[:2000]]
    return ('Historial de movimientos',
            ['Fecha y hora', 'Producto', 'Lote', 'Tipo', 'Cantidad', 'Usuario', 'Observación'], filas)


def _reporte_ordenes(request, dias):
    qs = OrdenCompra.objects.select_related('usuario').annotate(items=Count('detalles')).order_by('-fecha_emision', '-id')
    filas = [[o.codigo, o.proveedor or '—', _fmt(o.fecha_emision), o.items, o.get_estado_display(),
              o.usuario.nombre_completo] for o in qs]
    return 'Órdenes de compra emitidas', ['N°', 'Proveedor', 'Emisión', 'Ítems', 'Estado', 'Creada por'], filas


REPORTES = {
    'stock':        ('Stock actual', 'reportes.ver', _reporte_stock),
    'bajo_stock':   ('Bajo stock mínimo', 'reportes.ver', _reporte_bajo_stock),
    'vencimientos': ('Próximos a vencer', 'reportes.ver', _reporte_vencimientos),
    'movimientos':  ('Historial de movimientos', 'inventario.ver', _reporte_movimientos),
    'ordenes':      ('Órdenes de compra', 'ordenes.ver', _reporte_ordenes),
}


@permiso_requerido('reportes.ver')
def reportes(request):
    disponibles = {k: v[0] for k, v in REPORTES.items() if tiene_permiso(request.user, v[1])}
    tipo = request.GET.get('tipo', 'stock')
    if tipo not in disponibles:
        tipo = 'stock'
    dias = Configuracion.obtener().dias_alerta_vencimiento
    titulo, cabeceras, filas = REPORTES[tipo][2](request, dias)

    if request.GET.get('formato') == 'csv':
        respuesta = HttpResponse(content_type='text/csv; charset=utf-8')
        respuesta['Content-Disposition'] = f'attachment; filename="reporte_{tipo}_{timezone.localdate():%Y%m%d}.csv"'
        respuesta.write('\ufeff')  # BOM una sola vez: Excel lee bien las tildes
        escritor = csv.writer(respuesta, delimiter=';')
        escritor.writerow(cabeceras)
        escritor.writerows(filas)
        return respuesta

    desde, hasta, _, _ = _rango_fechas(request)
    return render(request, 'inventario/reportes.html', {
        'disponibles': disponibles, 'tipo': tipo, 'titulo': titulo, 'cabeceras': cabeceras,
        'filas': filas, 'desde': desde, 'hasta': hasta, 'generado': timezone.localtime()})


# =====================================================================
# USUARIOS (RNF01)
# =====================================================================
@permiso_requerido('usuarios.ver')
def usuarios(request):
    return render(request, 'inventario/usuarios_lista.html', {
        'usuarios': Usuario.objects.select_related('rol').order_by('first_name', 'username')})


@permiso_requerido('usuarios.editar')
def usuario_crear(request):
    form = UsuarioForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        usuario = form.save()
        registrar_auditoria(request.user, 'CREAR', 'Usuario', usuario.pk,
                            f'{usuario.username} ({usuario.nombre_rol})', request)
        messages.success(request, f'Usuario «{usuario.username}» creado.')
        return redirect('usuarios')
    return _form_generico(request, form, 'Nuevo usuario', 'usuarios')


@permiso_requerido('usuarios.editar')
def usuario_editar(request, pk):
    usuario = get_object_or_404(Usuario, pk=pk)
    form = UsuarioForm(request.POST or None, instance=usuario)
    if request.method == 'POST' and form.is_valid():
        usuario = form.save()
        registrar_auditoria(request.user, 'MODIFICAR', 'Usuario', usuario.pk,
                            f'{usuario.username} ({usuario.nombre_rol})', request)
        messages.success(request, 'Usuario actualizado.')
        return redirect('usuarios')
    return _form_generico(request, form, f'Editar usuario: {usuario.username}', 'usuarios')


@require_POST
@permiso_requerido('usuarios.editar')
def usuario_toggle(request, pk):
    usuario = get_object_or_404(Usuario, pk=pk)
    if usuario.pk == request.user.pk:
        messages.error(request, 'No puede desactivar su propio usuario.')
        return redirect('usuarios')
    usuario.is_active = not usuario.is_active
    usuario.save(update_fields=['is_active'])
    registrar_auditoria(request.user, 'ACTIVAR' if usuario.is_active else 'DESACTIVAR',
                        'Usuario', usuario.pk, usuario.username, request)
    messages.success(request, f'Usuario «{usuario.username}» {"activado" if usuario.is_active else "desactivado"}.')
    return redirect('usuarios')


@permiso_requerido('usuarios.editar')
def usuario_eliminar(request, pk):
    usuario = get_object_or_404(Usuario, pk=pk)
    if usuario.pk == request.user.pk:
        messages.error(request, 'No puede eliminar su propio usuario.')
        return redirect('usuarios')
    if request.method == 'POST':
        try:
            nombre = usuario.username
            usuario.delete()
            registrar_auditoria(request.user, 'ELIMINAR', 'Usuario', pk, nombre, request)
            messages.success(request, 'Usuario eliminado.')
        except ProtectedError:
            messages.error(request, 'No se puede eliminar: el usuario tiene movimientos u órdenes registradas. '
                                    'Desactívelo para conservar la trazabilidad.')
        return redirect('usuarios')
    return _confirmar_eliminar(request, f'el usuario «{usuario.username}»', 'usuarios')


# =====================================================================
# AUDITORÍA (rol Auditor / Administrador)
# =====================================================================
@permiso_requerido('auditoria.ver')
def auditoria(request):
    vista = request.GET.get('vista', 'movimientos')
    usuario_id = request.GET.get('usuario', '')
    tipo = request.GET.get('tipo', '')
    desde, hasta, inicio, fin = _rango_fechas(request)

    if vista == 'movimientos':
        qs = Movimiento.objects.select_related('lote__producto', 'usuario')
        if tipo in dict(Movimiento.TIPOS):
            qs = qs.filter(tipo=tipo)
        opciones_tipo = Movimiento.TIPOS
    else:
        qs = RegistroAuditoria.objects.select_related('usuario')
        qs = (qs.filter(accion__in=['LOGIN', 'LOGOUT', 'LOGIN_FALLIDO']) if vista == 'accesos'
              else qs.exclude(accion__in=['LOGIN', 'LOGOUT', 'LOGIN_FALLIDO']))
        if tipo:
            qs = qs.filter(accion=tipo)
        acciones = RegistroAuditoria.objects.values_list('accion', flat=True).distinct().order_by('accion')
        opciones_tipo = [(a, a) for a in acciones]

    if usuario_id.isdigit():
        qs = qs.filter(usuario_id=usuario_id)
    if inicio:
        qs = qs.filter(fecha__gte=inicio)
    if fin:
        qs = qs.filter(fecha__lt=fin)

    pagina, querystring = _paginar(request, qs, 40)
    return render(request, 'inventario/auditoria.html', {
        'vista': vista, 'pagina': pagina, 'querystring': querystring,
        'usuarios': Usuario.objects.order_by('first_name', 'username'),
        'usuario_sel': usuario_id, 'tipo': tipo, 'opciones_tipo': opciones_tipo,
        'desde': request.GET.get('desde', ''), 'hasta': request.GET.get('hasta', '')})


# =====================================================================
# API REST (Django Rest Framework) -> /api/
# =====================================================================
class CategoriaViewSet(viewsets.ModelViewSet):
    queryset = Categoria.objects.all()
    serializer_class = serializer.CategoriaSerializer
    permission_classes = [PermisoPorRol]
    permiso_lectura, permiso_escritura = 'productos.ver', 'categorias.editar'


class ProductoViewSet(viewsets.ModelViewSet):
    queryset = _productos_con_stock().order_by('nombre')
    serializer_class = serializer.ProductoSerializer
    permission_classes = [PermisoPorRol]
    permiso_lectura, permiso_escritura = 'productos.ver', 'productos.editar'

    def perform_create(self, serializer_):
        evaluar_bajo_stock(serializer_.save())

    def perform_update(self, serializer_):
        evaluar_bajo_stock(serializer_.save())


class LoteViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Lote.objects.select_related('producto')
    serializer_class = serializer.LoteSerializer
    permission_classes = [PermisoPorRol]
    permiso_lectura = 'inventario.ver'


class MovimientoViewSet(viewsets.ReadOnlyModelViewSet):
    """Solo lectura: los movimientos se crean únicamente con las reglas de services.py."""
    queryset = Movimiento.objects.select_related('lote__producto', 'usuario')
    serializer_class = serializer.MovimientoSerializer
    permission_classes = [PermisoPorRol]
    permiso_lectura = 'inventario.ver'


class AlertaViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Alerta.objects.select_related('producto')
    serializer_class = serializer.AlertaSerializer
    permission_classes = [PermisoPorRol]
    permiso_lectura = 'alertas.ver'


class OrdenCompraViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = OrdenCompra.objects.prefetch_related('detalles__producto')
    serializer_class = serializer.OrdenCompraSerializer
    permission_classes = [PermisoPorRol]
    permiso_lectura = 'ordenes.ver'


class UsuarioViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Usuario.objects.select_related('rol')
    serializer_class = serializer.UsuarioSerializer
    permission_classes = [PermisoPorRol]
    permiso_lectura = 'usuarios.ver'
