from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from . import models


@admin.register(models.Usuario)
class UsuarioAdmin(UserAdmin):
    list_display = ('username', 'email', 'first_name', 'last_name', 'rol', 'is_active')
    list_filter = ('rol', 'is_active')
    fieldsets = UserAdmin.fieldsets + (('Rol en el sistema', {'fields': ('rol',)}),)
    add_fieldsets = UserAdmin.add_fieldsets + (
        ('Datos adicionales', {'fields': ('email', 'first_name', 'last_name', 'rol')}),)


@admin.register(models.Movimiento)
class MovimientoAdmin(admin.ModelAdmin):
    list_display = ('id', 'fecha', 'tipo', 'lote', 'cantidad', 'usuario', 'anulado')
    list_filter = ('tipo', 'anulado')


@admin.register(models.RegistroAuditoria)
class RegistroAuditoriaAdmin(admin.ModelAdmin):
    list_display = ('fecha', 'usuario', 'accion', 'entidad', 'entidad_id', 'ip')
    list_filter = ('accion',)


admin.site.register(models.Rol)
admin.site.register(models.Categoria)
admin.site.register(models.Producto)
admin.site.register(models.Lote)
admin.site.register(models.Alerta)
admin.site.register(models.Configuracion)
admin.site.register(models.OrdenCompra)
admin.site.register(models.DetalleOrdenCompra)
