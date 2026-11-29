from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q


class EmailOUsuarioBackend(ModelBackend):
    """Permite iniciar sesión con el nombre de usuario o con el correo."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        Usuario = get_user_model()
        if username is None:
            username = kwargs.get(Usuario.USERNAME_FIELD)
        if not username or password is None:
            return None
        usuario = (Usuario.objects
                   .filter(Q(username__iexact=username) | Q(email__iexact=username))
                   .order_by('id').first())
        if usuario is None:
            # Gasta el mismo tiempo que un login real (evita timing attacks)
            Usuario().set_password(password)
            return None
        if usuario.check_password(password) and self.user_can_authenticate(usuario):
            return usuario
        return None
