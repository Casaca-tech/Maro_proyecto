"""Serializadores de DRF: convierten el modelo de datos a JSON."""
from rest_framework import serializers

from . import models


class RolSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.Rol
        fields = '__all__'


class UsuarioSerializer(serializers.ModelSerializer):
    rol_nombre = serializers.CharField(source='nombre_rol', read_only=True)

    class Meta:
        model = models.Usuario
        # La contraseña NUNCA se expone
        fields = ('id', 'username', 'first_name', 'last_name', 'email',
                  'rol', 'rol_nombre', 'is_active', 'last_login')


class CategoriaSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.Categoria
        fields = '__all__'


class ProductoSerializer(serializers.ModelSerializer):
    stock = serializers.IntegerField(read_only=True)
    categoria_nombre = serializers.CharField(source='categoria.nombre', read_only=True)

    class Meta:
        model = models.Producto
        fields = ('id', 'nombre', 'descripcion', 'categoria', 'categoria_nombre',
                  'unidad_medida', 'stock_minimo', 'activo', 'stock')


class LoteSerializer(serializers.ModelSerializer):
    producto_nombre = serializers.CharField(source='producto.nombre', read_only=True)

    class Meta:
        model = models.Lote
        fields = '__all__'


class MovimientoSerializer(serializers.ModelSerializer):
    producto = serializers.CharField(source='lote.producto.nombre', read_only=True)
    numero_lote = serializers.CharField(source='lote.numero_lote', read_only=True)
    usuario_nombre = serializers.CharField(source='usuario.nombre_completo', read_only=True)

    class Meta:
        model = models.Movimiento
        fields = ('id', 'fecha', 'tipo', 'cantidad', 'producto', 'numero_lote',
                  'usuario', 'usuario_nombre', 'observacion', 'anulado')


class AlertaSerializer(serializers.ModelSerializer):
    producto_nombre = serializers.CharField(source='producto.nombre', read_only=True)

    class Meta:
        model = models.Alerta
        fields = '__all__'


class DetalleOrdenSerializer(serializers.ModelSerializer):
    producto_nombre = serializers.CharField(source='producto.nombre', read_only=True)

    class Meta:
        model = models.DetalleOrdenCompra
        fields = ('id', 'producto', 'producto_nombre', 'cantidad_solicitada')


class OrdenCompraSerializer(serializers.ModelSerializer):
    detalles = DetalleOrdenSerializer(many=True, read_only=True)
    codigo = serializers.CharField(read_only=True)

    class Meta:
        model = models.OrdenCompra
        fields = ('id', 'codigo', 'usuario', 'proveedor', 'fecha_emision',
                  'estado', 'observacion', 'detalles')
