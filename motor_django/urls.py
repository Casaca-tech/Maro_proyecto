"""Rutas principales del proyecto."""
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    # Todas las rutas del sistema (web + API) viven en inventario/urls.py
    path('', include('inventario.urls')),
]
