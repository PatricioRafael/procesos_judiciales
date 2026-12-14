from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.models import User

from common.mixins import BootstrapFormMixin
from usuarios.models import Perfil


class UsuarioCreateForm(BootstrapFormMixin, forms.Form):
    username = forms.CharField(label="Nombre de usuario", max_length=150)
    first_name = forms.CharField(label="Nombres", max_length=150)
    last_name = forms.CharField(label="Apellidos", max_length=150)
    email = forms.EmailField(label="Correo electrónico", required=False)
    password = forms.CharField(label="Contraseña temporal", widget=forms.PasswordInput, strip=False,
                               help_text="Vence en 24 horas. Entréguela por un canal privado.")
    rol = forms.ChoiceField(label="Rol", choices=Perfil.Rol.choices)

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        from django.contrib.auth.validators import UnicodeUsernameValidator
        validator = UnicodeUsernameValidator()
        validator(username)
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Ya existe un usuario con ese nombre de usuario.")
        return username


    def clean(self):
        data = super().clean()
        if data.get("password"):
            user = User(**{k: data.get(k, "") for k in ("username", "email", "first_name", "last_name")})
            try:
                validate_password(data["password"], user)
            except forms.ValidationError as exc:
                self.add_error("password", exc)
        return data


class UsuarioUpdateForm(BootstrapFormMixin, forms.Form):
    username = forms.CharField(label="Nombre de usuario", max_length=150)
    first_name = forms.CharField(label="Nombres", max_length=150)
    last_name = forms.CharField(label="Apellidos", max_length=150)
    email = forms.EmailField(label="Correo electrónico", required=False)
    rol = forms.ChoiceField(label="Rol", choices=Perfil.Rol.choices)
    is_active = forms.BooleanField(label="Usuario activo", required=False)

    def __init__(self, *args, user_instance=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user_instance = user_instance

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        from django.contrib.auth.validators import UnicodeUsernameValidator
        validator = UnicodeUsernameValidator()
        validator(username)
        qs = User.objects.filter(username__iexact=username)
        if self.user_instance:
            qs = qs.exclude(pk=self.user_instance.pk)
        if qs.exists():
            raise forms.ValidationError("Ya existe otro usuario con ese nombre de usuario.")
        return username


class ResetearPasswordForm(BootstrapFormMixin, forms.Form):
    password = forms.CharField(label="Nueva contraseña", widget=forms.PasswordInput, strip=False)

    def __init__(self, *args, user_instance=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user_instance = user_instance

    def clean_password(self):
        password = self.cleaned_data["password"]
        validate_password(password, self.user_instance)
        return password


class IngresoInstitucional(AuthenticationForm):
    def confirm_login_allowed(self, user):
        from .acceso import vencida
        from .models import EstadoAcceso, es_abogado, es_admin_juridico

        estado = EstadoAcceso.objects.filter(usuario=user).first()
        if not (es_abogado(user) or es_admin_juridico(user)) or (estado and vencida(estado)):
            raise self.get_invalid_login_error()


class CambioClaveForm(PasswordChangeForm):
    def clean_new_password1(self):
        clave = self.cleaned_data["new_password1"]
        if self.user.check_password(clave):
            raise forms.ValidationError("Elija una contraseña distinta de la actual.")
        return clave
