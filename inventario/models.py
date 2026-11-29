"""
Modelo de datos (traducción del modelo entidad-relación a Django ORM).
Se mantienen los nombres de tabla originales con db_table.
"""
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum
from django.utils import timezone

from .permisos import ADMINISTRADOR


# =====================================================================
# ROLES Y USUARIOS
# =====================================================================
class Rol(models.Model):
    nombre = models.CharField('Nombre', max_length=50, unique=True)

    class Meta:
        db_table = 'rol'
        verbose_name = 'Rol'
        verbose_name_plural = 'Roles'

    def __str__(self):
        return self.nombre


class Usuario(AbstractUser):
    """
    Extiende el usuario nativo de Django (AbstractUser):
      - password  -> hash bcrypt (ver PASSWORD_HASHERS en settings.py)
      - is_active -> columna "activo" del modelo ER
      - rol       -> FK a la tabla rol
    """
    email = models.EmailField('Correo electrónico', max_length=191, unique=True)
    rol = models.ForeignKey(Rol, on_delete=models.PROTECT, null=True, blank=True,
                            related_name='usuarios', verbose_name='Rol')

    class Meta:
        db_table = 'usuario'
        verbose_name = 'Usuario'
        verbose_name_plural = 'Usuarios'

    def __str__(self):
        return self.nombre_completo

    @property
    def nombre_completo(self):
        return self.get_full_name() or self.username

    @property
    def nombre_rol(self):
        # El superusuario creado con createsuperuser actúa como Administrador
        if self.is_superuser:
            return ADMINISTRADOR
        return self.rol.nombre if self.rol_id else 'Sin rol'

    def tiene_rol(self, *roles):
        return self.nombre_rol in roles


# =====================================================================
# PRODUCTOS
# =====================================================================
class Categoria(models.Model):
    nombre = models.CharField('Nombre', max_length=80, unique=True)

    class Meta:
        db_table = 'categoria'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class Producto(models.Model):
    nombre = models.CharField('Nombre', max_length=150)
    descripcion = models.TextField('Descripción', blank=True)
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT,
                                  related_name='productos', verbose_name='Categoría')
    unidad_medida = models.CharField('Unidad de medida', max_length=20, blank=True,
                                     help_text='Ej: unidad, caja, ml, kg')
    stock_minimo = models.PositiveIntegerField('Stock mínimo', default=0)
    activo = models.BooleanField('Activo', default=True)

    class Meta:
        db_table = 'producto'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre

    def stock_total(self):
        """Stock actual = suma de la cantidad disponible de todos sus lotes."""
        return self.lotes.aggregate(t=Sum('cantidad_actual'))['t'] or 0


class Lote(models.Model):
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT,
                                 related_name='lotes', verbose_name='Producto')
    numero_lote = models.CharField('N° de lote', max_length=50)
    fecha_vencimiento = models.DateField('Fecha de vencimiento', null=True, blank=True)
    cantidad_actual = models.PositiveIntegerField('Cantidad disponible', default=0)
    fecha_ingreso = models.DateField('Fecha de ingreso', default=timezone.localdate)

    class Meta:
        db_table = 'lote'
        ordering = ['fecha_vencimiento', 'id']
        constraints = [
            models.UniqueConstraint(fields=['producto', 'numero_lote'], name='uq_lote_producto_numero'),
        ]

    def __str__(self):
        return f'{self.producto.nombre} - Lote {self.numero_lote}'

    def calcular_estado(self, dias_alerta):
        """Devuelve: sin_fecha | vigente | proximo | vencido."""
        if not self.fecha_vencimiento:
            return 'sin_fecha'
        restantes = (self.fecha_vencimiento - timezone.localdate()).days
        if restantes < 0:
            return 'vencido'
        if restantes <= dias_alerta:
            return 'proximo'
        return 'vigente'

    @property
    def dias_para_vencer(self):
        if not self.fecha_vencimiento:
            return None
        return (self.fecha_vencimiento - timezone.localdate()).days


# =====================================================================
# MOVIMIENTOS DE INVENTARIO (historial / trazabilidad)
# =====================================================================
class Movimiento(models.Model):
    ENTRADA, SALIDA, AJUSTE, ANULACION = 'ENTRADA', 'SALIDA', 'AJUSTE', 'ANULACION'
    TIPOS = [(ENTRADA, 'Entrada'), (SALIDA, 'Salida'),
             (AJUSTE, 'Ajuste'), (ANULACION, 'Anulación')]

    lote = models.ForeignKey(Lote, on_delete=models.PROTECT, related_name='movimientos')
    usuario = models.ForeignKey(Usuario, on_delete=models.PROTECT, related_name='movimientos')
    tipo = models.CharField('Tipo', max_length=20, choices=TIPOS)
    # Cantidad CON SIGNO: +50 entrada, -2 salida, +/- ajuste, anulación = opuesto del original
    cantidad = models.IntegerField('Cantidad')
    stock_lote_resultante = models.IntegerField('Stock del lote tras el movimiento', null=True, blank=True)
    fecha = models.DateTimeField('Fecha y hora', default=timezone.now)
    observacion = models.TextField('Observación', blank=True)
    anulado = models.BooleanField('Anulado', default=False)
    movimiento_origen = models.ForeignKey('self', on_delete=models.PROTECT, null=True, blank=True,
                                          related_name='anulaciones',
                                          verbose_name='Movimiento anulado')

    class Meta:
        db_table = 'movimiento_inventario'
        ordering = ['-fecha', '-id']

    def __str__(self):
        return f'#{self.pk} {self.tipo} {self.cantidad}'


# =====================================================================
# ALERTAS Y CONFIGURACIÓN
# =====================================================================
class Alerta(models.Model):
    BAJO_STOCK, VENCIMIENTO = 'BAJO_STOCK', 'VENCIMIENTO'
    TIPOS = [(BAJO_STOCK, 'Bajo stock'), (VENCIMIENTO, 'Vencimiento')]

    ACTIVA, ATENDIDA, DESCARTADA, RESUELTA = 'ACTIVA', 'ATENDIDA', 'DESCARTADA', 'RESUELTA'
    ESTADOS = [(ACTIVA, 'Activa'), (ATENDIDA, 'Atendida'),
               (DESCARTADA, 'Descartada'), (RESUELTA, 'Resuelta (automática)')]

    producto = models.ForeignKey(Producto, on_delete=models.CASCADE, related_name='alertas')
    lote = models.ForeignKey(Lote, on_delete=models.SET_NULL, null=True, blank=True, related_name='alertas')
    tipo = models.CharField('Tipo', max_length=20, choices=TIPOS)
    fecha_generacion = models.DateTimeField('Fecha de generación', default=timezone.now)
    estado = models.CharField('Estado', max_length=20, choices=ESTADOS, default=ACTIVA)
    detalle = models.CharField('Detalle', max_length=255, blank=True)

    class Meta:
        db_table = 'alerta'
        ordering = ['-fecha_generacion', '-id']

    def __str__(self):
        return f'{self.get_tipo_display()} - {self.producto}'


class Configuracion(models.Model):
    """Parámetros del sistema (una sola fila). RF06: período configurable."""
    dias_alerta_vencimiento = models.PositiveIntegerField(
        'Días de anticipación para alertar vencimientos', default=30)

    class Meta:
        db_table = 'configuracion'
        verbose_name = 'Configuración'
        verbose_name_plural = 'Configuración'

    @classmethod
    def obtener(cls):
        obj, _ = cls.objects.get_or_create(pk=1, defaults={'dias_alerta_vencimiento': 30})
        return obj


# =====================================================================
# ÓRDENES DE COMPRA
# =====================================================================
class OrdenCompra(models.Model):
    PENDIENTE, RECIBIDA, CANCELADA = 'PENDIENTE', 'RECIBIDA', 'CANCELADA'
    ESTADOS = [(PENDIENTE, 'Pendiente'), (RECIBIDA, 'Recibida'), (CANCELADA, 'Cancelada')]

    usuario = models.ForeignKey(Usuario, on_delete=models.PROTECT, related_name='ordenes')
    proveedor = models.CharField('Proveedor', max_length=120, blank=True)
    fecha_emision = models.DateField('Fecha de emisión', default=timezone.localdate)
    estado = models.CharField('Estado', max_length=20, choices=ESTADOS, default=PENDIENTE)
    observacion = models.TextField('Observación', blank=True)

    class Meta:
        db_table = 'orden_compra'
        ordering = ['-fecha_emision', '-id']

    def __str__(self):
        return f'OC-{self.pk:04d}'

    @property
    def codigo(self):
        return f'OC-{self.pk:04d}'


class DetalleOrdenCompra(models.Model):
    orden_compra = models.ForeignKey(OrdenCompra, on_delete=models.CASCADE, related_name='detalles')
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name='detalles_orden')
    cantidad_solicitada = models.PositiveIntegerField('Cantidad solicitada',
                                                      validators=[MinValueValidator(1)])

    class Meta:
        db_table = 'detalle_orden_compra'

    def __str__(self):
        return f'{self.producto} x {self.cantidad_solicitada}'


# =====================================================================
# AUDITORÍA (RNF05)
# =====================================================================
class RegistroAuditoria(models.Model):
    """Bitácora de quién hizo qué, cuándo y desde dónde."""
    usuario = models.ForeignKey(Usuario, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='registros_auditoria')
    accion = models.CharField('Acción', max_length=30)
    entidad = models.CharField('Entidad', max_length=50, blank=True)
    entidad_id = models.CharField('ID entidad', max_length=20, blank=True)
    detalle = models.TextField('Detalle', blank=True)
    ip = models.GenericIPAddressField('IP', null=True, blank=True)
    fecha = models.DateTimeField('Fecha y hora', default=timezone.now)

    class Meta:
        db_table = 'registro_auditoria'
        ordering = ['-fecha', '-id']

    def __str__(self):
        return f'{self.fecha:%d-%m-%Y %H:%M} {self.accion} {self.entidad}'
