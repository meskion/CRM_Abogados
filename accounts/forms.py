from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import SetPasswordMixin


class UserManagementForm(SetPasswordMixin, forms.ModelForm):
    class Role:
        ADMIN = "admin"
        EMPLOYEE = "employee"

    role = forms.ChoiceField(
        label="Rol",
        choices=[(Role.EMPLOYEE, "Empleado"), (Role.ADMIN, "Administrador")],
    )
    is_active = forms.TypedChoiceField(
        label="Estado",
        choices=[("true", "Activo"), ("false", "Inactivo")],
        coerce=lambda value: value == "true",
        help_text="Las tareas y los eventos personales quedan asignados a la cuenta desactivada.",
    )
    password1, password2 = SetPasswordMixin.create_password_fields(
        label1="Contraseña", label2="Confirmar contraseña"
    )

    class Meta:
        model = get_user_model()
        fields = ["username", "first_name", "last_name", "email", "role", "is_active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial["role"] = self.Role.ADMIN if self.instance.is_staff else self.Role.EMPLOYEE
            self.initial["is_active"] = "true" if self.instance.is_active else "false"
            for name in ("password1", "password2"):
                self.fields[name].required = False
            self.fields["password1"].help_text = "Deja ambos campos vacíos para conservar la contraseña actual."
        else:
            self.initial["role"] = self.Role.EMPLOYEE
            self.initial["is_active"] = "true"

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")
        if bool(password1) != bool(password2):
            self.add_error("password2" if password1 else "password1", "Completa ambos campos de contraseña.")
        self.validate_passwords()
        return cleaned_data

    def _post_clean(self):
        super()._post_clean()
        self.validate_password_for_user(self.instance)

    def save(self, commit=True):
        user = super().save(commit=False)
        user.is_staff = self.cleaned_data["role"] == self.Role.ADMIN
        if self.cleaned_data.get("password1"):
            user.set_password(self.cleaned_data["password1"])
        if commit:
            user.save()
        return user
