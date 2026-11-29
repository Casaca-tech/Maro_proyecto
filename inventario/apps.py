from django.apps import AppConfig


class InventarioConfig(AppConfig):
    default_auto_field = 'django.db.models.AutoField'
    name = 'inventario'
    verbose_name = 'Inventario Clínica Dental Maró'

    def ready(self):
        # Registra las señales de auditoría (login / logout / login fallido)
        from . import signals  # noqa: F401
