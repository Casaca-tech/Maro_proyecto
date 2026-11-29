from django.core.management.base import BaseCommand

from inventario.services import sincronizar_alertas


class Command(BaseCommand):
    help = 'Recalcula las alertas de bajo stock y de vencimiento (ejecutar a diario).'

    def handle(self, *args, **options):
        sincronizar_alertas()
        self.stdout.write(self.style.SUCCESS('Alertas sincronizadas correctamente.'))
