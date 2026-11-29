"""Formularios del sistema (validan los datos antes de guardarlos)."""
from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet, inlineformset_factory

from .models import (Categoria, Configuracion, DetalleOrdenCompra, Lote,
                     OrdenCompra, Producto, Usuario)


class FechaInput(forms.DateInput):
    """<input type="date"> que muestra bien el valor inicial."""
    input_type = 'date'

    def __init__(self, **kwargs):
        kwargs.setdefault('format', '%Y-%m-%d')
        super().__init__(**kwargs)


class EstiloMixin:
    """Agrega las clases CSS del sistema a todos los campos."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            clase = 'check' if isinstance(campo.widget, forms.CheckboxInput) else 'input'
            campo.widget.attrs['class'] = f"{campo.widget.attrs.get('class', '')} {clase}".strip()


# ------------------------------------------------------------------ catálogo
class CategoriaForm(EstiloMixin, forms.ModelForm):
    class Meta:
        model = Categoria
        fields = ('nombre',)


class ProductoForm(EstiloMixin, forms.ModelForm):
    class Meta:
        model = Producto
        fields = ('nombre', 'descripcion', 'categoria', 'unidad_medida', 'stock_minimo', 'activo')
        widgets = {'descripcion': forms.Textarea(attrs={'rows': 3})}


# ------------------------------------------------------------------ usuarios
class UsuarioForm(EstiloMixin, forms.ModelForm):
    password1 = forms.CharField(label='Contraseña', required=False,
                                widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))
    password2 = forms.CharField(label='Repetir contraseña', required=False,
                                widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))

    class Meta:
        model = Usuario
        fields = ('username', 'first_name', 'last_name', 'email', 'rol', 'is_active')
        labels = {'username': 'Nombre de usuario', 'first_name': 'Nombre',
                  'last_name': 'Apellido', 'is_active': 'Activo'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['rol'].required = True
        self.fields['first_name'].required = True
        self.fields['last_name'].required = True
        if self.instance.pk:
            self.fields['password1'].help_text = 'Déjela en blanco para mantener la contraseña actual.'
        else:
            self.fields['password1'].required = True
            self.fields['password2'].required = True

    def clean(self):
        datos = super().clean()
        p1, p2 = datos.get('password1'), datos.get('password2')
        if p1 or p2:
            if p1 != p2:
                self.add_error('password2', 'Las contraseñas no coinciden.')
            else:
                try:
                    validate_password(p1, self.instance)
                except ValidationError as error:
                    self.add_error('password1', error)
        return datos

    def save(self, commit=True):
        usuario = super().save(commit=False)
        if self.cleaned_data.get('password1'):
            usuario.set_password(self.cleaned_data['password1'])  # se guarda con bcrypt
        if commit:
            usuario.save()
        return usuario


# ------------------------------------------------------------------ movimientos
class LoteChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, lote):
        venc = f'{lote.fecha_vencimiento:%d-%m-%Y}' if lote.fecha_vencimiento else 'sin vencimiento'
        return f'{lote.producto.nombre} · Lote {lote.numero_lote} · disp. {lote.cantidad_actual} · vence {venc}'


class EntradaForm(EstiloMixin, forms.Form):
    producto = forms.ModelChoiceField(queryset=Producto.objects.filter(activo=True))
    numero_lote = forms.CharField(label='N° de lote', max_length=50)
    fecha_vencimiento = forms.DateField(label='Fecha de vencimiento', required=False, widget=FechaInput())
    cantidad = forms.IntegerField(label='Cantidad', min_value=1)
    observacion = forms.CharField(label='Observación', required=False,
                                  widget=forms.Textarea(attrs={'rows': 2}))


class EntradaRapidaForm(EntradaForm):
    """Versión para el modal de "Agregar stock": el producto viene de la URL."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        del self.fields['producto']


class SalidaForm(EstiloMixin, forms.Form):
    lote = LoteChoiceField(
        queryset=(Lote.objects.filter(cantidad_actual__gt=0, producto__activo=True)
                  .select_related('producto').order_by('producto__nombre', 'fecha_vencimiento')),
        label='Lote (producto)')
    cantidad = forms.IntegerField(label='Cantidad', min_value=1)
    observacion = forms.CharField(label='Observación', required=False,
                                  widget=forms.Textarea(attrs={'rows': 2}))

    def clean(self):
        datos = super().clean()
        lote, cantidad = datos.get('lote'), datos.get('cantidad')
        if lote and cantidad and cantidad > lote.cantidad_actual:
            self.add_error('cantidad', f'El lote solo tiene {lote.cantidad_actual} unidades disponibles.')
        return datos


class AjusteForm(EstiloMixin, forms.Form):
    lote = LoteChoiceField(queryset=Lote.objects.select_related('producto')
                           .order_by('producto__nombre', 'fecha_vencimiento'),
                           label='Lote (producto)')
    nueva_cantidad = forms.IntegerField(label='Cantidad real contada', min_value=0)
    observacion = forms.CharField(label='Motivo del ajuste', widget=forms.Textarea(attrs={'rows': 2}))


class AnularForm(EstiloMixin, forms.Form):
    motivo = forms.CharField(label='Motivo de la anulación', max_length=200)


# ------------------------------------------------------------------ alertas
class ConfiguracionForm(EstiloMixin, forms.ModelForm):
    class Meta:
        model = Configuracion
        fields = ('dias_alerta_vencimiento',)


# ------------------------------------------------------------------ órdenes de compra
class OrdenCompraForm(EstiloMixin, forms.ModelForm):
    class Meta:
        model = OrdenCompra
        fields = ('proveedor', 'fecha_emision', 'estado', 'observacion')
        widgets = {'fecha_emision': FechaInput(), 'observacion': forms.Textarea(attrs={'rows': 2})}


class DetalleForm(EstiloMixin, forms.ModelForm):
    class Meta:
        model = DetalleOrdenCompra
        fields = ('producto', 'cantidad_solicitada')


class BaseDetalleFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        vistos = set()
        for form in self.forms:
            if not hasattr(form, 'cleaned_data') or self._should_delete_form(form):
                continue
            producto = form.cleaned_data.get('producto')
            if producto:
                if producto.pk in vistos:
                    raise ValidationError('No repita el mismo producto en la orden; sume las cantidades.')
                vistos.add(producto.pk)


DetalleFormSet = inlineformset_factory(
    OrdenCompra, DetalleOrdenCompra, form=DetalleForm, formset=BaseDetalleFormSet,
    extra=0, min_num=1, validate_min=True, can_delete=True)
