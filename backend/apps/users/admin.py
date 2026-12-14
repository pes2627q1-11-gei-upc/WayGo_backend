from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.forms import ReadOnlyPasswordHashField

from django.utils import timezone

from .models import User


class UserCreationForm(forms.ModelForm):
    password1 = forms.CharField(label="Password", widget=forms.PasswordInput)
    password2 = forms.CharField(label="Confirm password", widget=forms.PasswordInput)

    class Meta:
        model = User
        fields = ("email", "username", "name")

    def clean_password2(self):
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            raise forms.ValidationError("The two password fields didn't match.")
        return password2

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password1"])
        if commit:
            user.save()
            self.save_m2m()
        return user


class UserChangeForm(forms.ModelForm):
    password = ReadOnlyPasswordHashField()

    class Meta:
        model = User
        fields = "__all__"


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    list_display = ("email", "username", "is_blocked", "blocked_at", "is_staff")
    list_filter = ("is_blocked", "is_staff", "is_active")
    ordering = ("email",)
    search_fields = ("email", "username", "name")
    readonly_fields = ("blocked_at", "last_login", "date_joined")
    actions = ["block_selected_users", "unblock_selected_users"]
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal info", {"fields": ("username", "name", "language")}),
        (
            "Moderation",
            {
                "fields": (
                    "is_blocked",
                    "blocked_at",
                    "blocked_reason",
                )
            },
        ),
        (
            "Permissions",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "username", "name", "password1", "password2"),
            },
        ),
    )

    @admin.action(description="Bloquear cuentas seleccionadas")
    def block_selected_users(self, request, queryset):
        queryset.update(
            is_blocked=True,
            blocked_at=timezone.now(),
            blocked_reason="Bloqueado manualmente desde Django Admin.",
        )

    @admin.action(description="Desbloquear cuentas seleccionadas")
    def unblock_selected_users(self, request, queryset):
        queryset.update(
            is_blocked=False,
            blocked_at=None,
            blocked_reason="",
        )


# Register your models here.
