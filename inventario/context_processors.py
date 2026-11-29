from .models import Alerta
from .permisos import PERMISOS, tiene_permiso


def globales(request):
    """Variables disponibles en TODAS las plantillas."""
    if not request.user.is_authenticated:
        return {}
    # {% if perm.productos_editar %} ...
    perm = {clave.replace('.', '_'): tiene_permiso(request.user, clave) for clave in PERMISOS}
    return {
        'perm': perm,
        'alertas_activas': (Alerta.objects.filter(estado=Alerta.ACTIVA).count()
                            if perm['alertas_ver'] else 0),
    }
