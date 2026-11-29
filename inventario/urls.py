"""Rutas de la aplicación: pantallas web + API REST (/api/)."""
from django.contrib.auth import views as auth_views
from django.urls import include, path
from rest_framework import routers

from . import views

# ---------------------------------------------------------------- API (DRF)
enrutador = routers.DefaultRouter()
enrutador.register(r'categorias', views.CategoriaViewSet, basename='api_categoria')
enrutador.register(r'productos', views.ProductoViewSet, basename='api_producto')
enrutador.register(r'lotes', views.LoteViewSet, basename='api_lote')
enrutador.register(r'movimientos', views.MovimientoViewSet, basename='api_movimiento')
enrutador.register(r'alertas', views.AlertaViewSet, basename='api_alerta')
enrutador.register(r'ordenes', views.OrdenCompraViewSet, basename='api_orden')
enrutador.register(r'usuarios', views.UsuarioViewSet, basename='api_usuario')

# ---------------------------------------------------------------- Autenticación
urlpatterns = [
    path('login/', auth_views.LoginView.as_view(
        template_name='registration/login.html', redirect_authenticated_user=True), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),

    # Recuperación de contraseña (4 pasos). Django genera un token de un solo uso
    # y el nuevo password se guarda con bcrypt.
    path('recuperar/', auth_views.PasswordResetView.as_view(
        template_name='registration/password_reset_form.html',
        email_template_name='registration/password_reset_email_maro.html',
        subject_template_name='registration/password_reset_subject_maro.txt'),
        name='password_reset'),
    path('recuperar/enviado/', auth_views.PasswordResetDoneView.as_view(
        template_name='registration/password_reset_done.html'), name='password_reset_done'),
    path('recuperar/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(
        template_name='registration/password_reset_confirm.html'), name='password_reset_confirm'),
    path('recuperar/completado/', auth_views.PasswordResetCompleteView.as_view(
        template_name='registration/password_reset_complete.html'), name='password_reset_complete'),
]

# ---------------------------------------------------------------- Pantallas
urlpatterns += [
    path('', views.dashboard, name='dashboard'),

    path('productos/', views.productos, name='productos'),
    path('productos/nuevo/', views.producto_crear, name='producto_crear'),
    path('productos/<int:pk>/editar/', views.producto_editar, name='producto_editar'),
    path('productos/<int:pk>/estado/', views.producto_toggle, name='producto_toggle'),
    path('productos/<int:pk>/eliminar/', views.producto_eliminar, name='producto_eliminar'),
    path('productos/<int:pk>/agregar-stock/', views.producto_agregar_stock, name='producto_agregar_stock'),
    path('productos/<int:pk>/quitar-stock/', views.producto_quitar_stock, name='producto_quitar_stock'),

    path('categorias/', views.categorias, name='categorias'),
    path('categorias/<int:pk>/editar/', views.categoria_editar, name='categoria_editar'),
    path('categorias/<int:pk>/eliminar/', views.categoria_eliminar, name='categoria_eliminar'),

    path('inventario/', views.inventario, name='inventario'),
    path('inventario/entrada/', views.entrada_crear, name='entrada_crear'),
    path('inventario/salida/', views.salida_crear, name='salida_crear'),
    path('inventario/ajuste/', views.ajuste_crear, name='ajuste_crear'),
    path('inventario/movimiento/<int:pk>/anular/', views.movimiento_anular, name='movimiento_anular'),

    path('alertas/', views.alertas, name='alertas'),
    path('alertas/configuracion/', views.alertas_config, name='alertas_config'),
    path('alertas/<int:pk>/accion/', views.alerta_accion, name='alerta_accion'),
    path('alertas/<int:pk>/eliminar/', views.alerta_eliminar, name='alerta_eliminar'),
    path('alertas/<int:pk>/orden/', views.alerta_orden, name='alerta_orden'),

    path('ordenes/', views.ordenes, name='ordenes'),
    path('ordenes/nueva/', views.orden_crear, name='orden_crear'),
    path('ordenes/<int:pk>/', views.orden_detalle, name='orden_detalle'),
    path('ordenes/<int:pk>/editar/', views.orden_editar, name='orden_editar'),
    path('ordenes/<int:pk>/estado/', views.orden_estado, name='orden_estado'),
    path('ordenes/<int:pk>/eliminar/', views.orden_eliminar, name='orden_eliminar'),

    path('reportes/', views.reportes, name='reportes'),

    path('usuarios/', views.usuarios, name='usuarios'),
    path('usuarios/nuevo/', views.usuario_crear, name='usuario_crear'),
    path('usuarios/<int:pk>/editar/', views.usuario_editar, name='usuario_editar'),
    path('usuarios/<int:pk>/estado/', views.usuario_toggle, name='usuario_toggle'),
    path('usuarios/<int:pk>/eliminar/', views.usuario_eliminar, name='usuario_eliminar'),

    path('auditoria/', views.auditoria, name='auditoria'),

    path('api/', include(enrutador.urls)),
]
