"""
Roles y permisos del sistema.

Cada "permiso" es una clave (ej. 'productos.editar') que indica qué roles
pueden realizar esa acción. Se usa en:
  - las vistas (decorador @permiso_requerido)
  - las plantillas (variable `perm`, ej. {% if perm.productos_editar %})
  - la API REST (clase PermisoPorRol)
"""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS, BasePermission

# Nombres de los roles (deben coincidir con fixtures/roles.json)
ADMINISTRADOR = 'Administrador'
BODEGA = 'Encargado de Bodega'
COMPRADOR = 'Comprador'
AUDITOR = 'Auditor'

TODOS = (ADMINISTRADOR, BODEGA, COMPRADOR, AUDITOR)

PERMISOS = {
    'productos.ver':       TODOS,
    'productos.editar':    (ADMINISTRADOR,),
    'categorias.editar':   (ADMINISTRADOR,),
    'inventario.ver':      (ADMINISTRADOR, BODEGA, AUDITOR),
    'inventario.operar':   (ADMINISTRADOR, BODEGA),
    'alertas.ver':         (ADMINISTRADOR, BODEGA, COMPRADOR),
    'alertas.gestionar':   (ADMINISTRADOR, BODEGA, COMPRADOR),
    'alertas.configurar':  (ADMINISTRADOR,),
    'ordenes.ver':         (ADMINISTRADOR, COMPRADOR, AUDITOR),
    'ordenes.editar':      (ADMINISTRADOR, COMPRADOR),
    'reportes.ver':        TODOS,
    'usuarios.ver':        (ADMINISTRADOR, AUDITOR),
    'usuarios.editar':     (ADMINISTRADOR,),
    'auditoria.ver':       (ADMINISTRADOR, AUDITOR),
}


def tiene_permiso(usuario, clave):
    """True si el rol del usuario está autorizado para la acción `clave`."""
    if not usuario.is_authenticated:
        return False
    return usuario.nombre_rol in PERMISOS.get(clave, ())


def permiso_requerido(clave):
    """Decorador para vistas: exige sesión iniciada y el permiso indicado."""
    def decorador(vista):
        @wraps(vista)
        @login_required
        def envoltura(request, *args, **kwargs):
            if not tiene_permiso(request.user, clave):
                raise PermissionDenied  # muestra templates/403.html
            return vista(request, *args, **kwargs)
        return envoltura
    return decorador


class PermisoPorRol(BasePermission):
    """
    Permiso de DRF. Cada ViewSet declara:
        permiso_lectura   = 'productos.ver'
        permiso_escritura = 'productos.editar'   (o None si es solo lectura)
    """

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        if request.method in SAFE_METHODS:
            clave = getattr(view, 'permiso_lectura', None)
        else:
            clave = getattr(view, 'permiso_escritura', None)
        return bool(clave) and tiene_permiso(request.user, clave)
