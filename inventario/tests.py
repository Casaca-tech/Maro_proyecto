"""
Pruebas automáticas (HU13). Ejecutar con:  python manage.py test
Django crea una base temporal "test_<nombre_bd>" y la elimina al terminar.
"""
from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Alerta, Categoria, Lote, Movimiento, Producto, Rol, Usuario
from .services import (StockError, anular_movimiento, registrar_entrada,
                       registrar_salida, sincronizar_alertas)


def crear_usuario(nombre_rol, username):
    rol, _ = Rol.objects.get_or_create(nombre=nombre_rol)
    return Usuario.objects.create_user(username=username, email=f'{username}@maro.cl',
                                       password='Clave12345!Test', rol=rol,
                                       first_name='Test', last_name=nombre_rol)


class ServiciosInventarioTest(TestCase):
    def setUp(self):
        self.usuario = crear_usuario('Administrador', 'admin_test')
        self.producto = Producto.objects.create(
            nombre='Guantes', categoria=Categoria.objects.create(nombre='Insumos'), stock_minimo=10)

    def test_contrasena_se_guarda_con_bcrypt(self):
        self.assertTrue(self.usuario.password.startswith('bcrypt_sha256$'))
        self.assertTrue(self.usuario.check_password('Clave12345!Test'))

    def test_entrada_crea_lote_suma_stock_y_registra_movimiento(self):
        mov = registrar_entrada(usuario=self.usuario, producto=self.producto,
                                numero_lote='L1', cantidad=50)
        self.assertEqual(self.producto.stock_total(), 50)
        self.assertEqual(mov.cantidad, 50)
        self.assertEqual(mov.usuario, self.usuario)
        registrar_entrada(usuario=self.usuario, producto=self.producto, numero_lote='L1', cantidad=5)
        self.assertEqual(Lote.objects.count(), 1)          # mismo lote: se suma
        self.assertEqual(self.producto.stock_total(), 55)

    def test_salida_no_permite_stock_negativo(self):
        registrar_entrada(usuario=self.usuario, producto=self.producto, numero_lote='L1', cantidad=5)
        lote = Lote.objects.get()
        with self.assertRaises(StockError):
            registrar_salida(usuario=self.usuario, lote=lote, cantidad=6)
        lote.refresh_from_db()
        self.assertEqual(lote.cantidad_actual, 5)           # no cambió nada
        self.assertEqual(Movimiento.objects.count(), 1)     # solo la entrada

    def test_alerta_bajo_stock_se_crea_y_se_resuelve(self):
        registrar_entrada(usuario=self.usuario, producto=self.producto, numero_lote='L1', cantidad=5)
        self.assertEqual(Alerta.objects.filter(tipo=Alerta.BAJO_STOCK, estado=Alerta.ACTIVA).count(), 1)
        registrar_entrada(usuario=self.usuario, producto=self.producto, numero_lote='L2', cantidad=20)
        self.assertEqual(Alerta.objects.filter(estado=Alerta.ACTIVA).count(), 0)
        self.assertEqual(Alerta.objects.filter(estado=Alerta.RESUELTA).count(), 1)

    def test_alerta_de_vencimiento(self):
        registrar_entrada(usuario=self.usuario, producto=self.producto, numero_lote='L1', cantidad=50,
                          fecha_vencimiento=timezone.localdate() + timedelta(days=5))
        sincronizar_alertas()
        self.assertEqual(Alerta.objects.filter(tipo=Alerta.VENCIMIENTO, estado=Alerta.ACTIVA).count(), 1)

    def test_anular_movimiento_revierte_el_stock_y_no_se_repite(self):
        mov = registrar_entrada(usuario=self.usuario, producto=self.producto, numero_lote='L1', cantidad=30)
        anular_movimiento(usuario=self.usuario, movimiento=mov, motivo='error de digitación')
        self.assertEqual(self.producto.stock_total(), 0)
        mov.refresh_from_db()
        self.assertTrue(mov.anulado)
        with self.assertRaises(StockError):
            anular_movimiento(usuario=self.usuario, movimiento=mov, motivo='otra vez')


class PermisosPorRolTest(TestCase):
    def test_pantallas_del_administrador_cargan(self):
        admin = crear_usuario('Administrador', 'admin_t')
        Categoria.objects.create(nombre='Insumos')
        self.client.force_login(admin)
        for nombre in ['dashboard', 'productos', 'producto_crear', 'categorias', 'inventario',
                       'entrada_crear', 'salida_crear', 'ajuste_crear', 'alertas', 'alertas_config',
                       'ordenes', 'orden_crear', 'reportes', 'usuarios', 'usuario_crear', 'auditoria']:
            respuesta = self.client.get(reverse(nombre))
            self.assertEqual(respuesta.status_code, 200, f'Falla la pantalla: {nombre}')

    def test_auditor_solo_lectura(self):
        auditor = crear_usuario('Auditor', 'auditor_t')
        self.client.force_login(auditor)
        self.assertEqual(self.client.get(reverse('auditoria')).status_code, 200)
        self.assertEqual(self.client.get(reverse('usuarios')).status_code, 200)
        self.assertEqual(self.client.get(reverse('entrada_crear')).status_code, 403)
        self.assertEqual(self.client.get(reverse('producto_crear')).status_code, 403)
        self.assertEqual(self.client.get(reverse('usuario_crear')).status_code, 403)

    def test_bodega_no_ve_auditoria_ni_usuarios(self):
        self.client.force_login(crear_usuario('Encargado de Bodega', 'bodega_t'))
        self.assertEqual(self.client.get(reverse('inventario')).status_code, 200)
        self.assertEqual(self.client.get(reverse('auditoria')).status_code, 403)
        self.assertEqual(self.client.get(reverse('usuarios')).status_code, 403)

    def test_sin_sesion_redirige_al_login(self):
        respuesta = self.client.get(reverse('productos'))
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn(reverse('login'), respuesta.url)
