from django.core.management.base import BaseCommand

from inventario.models import Rol, Usuario

DEMO = [
    ('admin_maro',   'Administrador',       'Vicente', 'Elgueta',   'admin@maro.cl'),
    ('bodega_maro',  'Encargado de Bodega', 'José',    'Navarrete', 'bodega@maro.cl'),
    ('comprador_maro', 'Comprador',         'Carla',   'Compras',   'compras@maro.cl'),
    ('auditor_maro', 'Auditor',             'Andrea',  'Auditora',  'auditor@maro.cl'),
]


class Command(BaseCommand):
    help = 'Crea un usuario de prueba por cada rol (SOLO para desarrollo).'

    def add_arguments(self, parser):
        parser.add_argument('--password', default='Maro2026!Demo')

    def handle(self, *args, **opts):
        for username, rol, nombre, apellido, email in DEMO:
            rol_obj = Rol.objects.get(nombre=rol)
            usuario, creado = Usuario.objects.get_or_create(
                username=username,
                defaults=dict(first_name=nombre, last_name=apellido, email=email, rol=rol_obj))
            if creado:
                usuario.set_password(opts['password'])  # bcrypt
                usuario.save()
            self.stdout.write(f"{'Creado' if creado else 'Ya existe'}: {username} ({rol})")
        self.stdout.write(self.style.WARNING(
            f"Contraseña de prueba: {opts['password']}  -> cámbiela o elimine estos usuarios en producción."))
