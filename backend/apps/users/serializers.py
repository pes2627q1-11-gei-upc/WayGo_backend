from collections.abc import Mapping

from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import (
    validate_password as django_validate_password,
)
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed

from apps.reviews.gamification import LEVEL_THRESHOLDS, get_user_gamification
from integrations.google_auth import InvalidGoogleToken, verify_google_id_token

from .models import LoginMethod, User
from .services import check_verification_code


class LoginSerializer(serializers.Serializer):
    identifier = serializers.CharField(max_length=254)
    password = serializers.CharField(
        write_only=True, trim_whitespace=False, style={"input_type": "password"}
    )

    def validate(self, attrs):
        request = self.context.get("request")
        identifier = attrs["identifier"].strip()
        if "@" in identifier:
            email = identifier.lower()
        else:
            user = (
                User.objects.filter(username__iexact=identifier).only("email").first()
            )
            email = user.email if user else identifier

        user = authenticate(
            request=request,
            email=email,
            password=attrs["password"],
        )
        if user is None:
            raise AuthenticationFailed("Email o contraseña incorrectos.")
        attrs["user"] = user
        return attrs


class RegisterSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("email", "username", "name", "password")
        extra_kwargs = {
            "password": {"write_only": True, "style": {"input_type": "password"}},
            "email": {"validators": []},
            "username": {"validators": []},
        }

    def validate_email(self, value):
        email = value.lower()
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError("Ya existe un usuario con este email.")
        return email

    def validate_username(self, value):
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("Ya existe un usuario con este username.")
        return value

    def validate_password(self, value):
        try:
            django_validate_password(value)
        except DjangoValidationError as e:
            raise serializers.ValidationError(
                e.messages, code="password_invalid"
            ) from e
        return value

    def create(self, validated_data):
        return User.objects.create_user(**validated_data, is_active=False)


GAMIFICATION_LEVELS = tuple(level for level, _ in LEVEL_THRESHOLDS)


class GamificationSerializer(serializers.Serializer):
    points = serializers.IntegerField()
    level = serializers.ChoiceField(choices=GAMIFICATION_LEVELS)
    trophies = serializers.ListField(
        child=serializers.ChoiceField(choices=GAMIFICATION_LEVELS)
    )


class UserProfileSerializer(serializers.ModelSerializer):
    EDITABLE_FIELDS = {
        "username",
        "name",
        "language",
        "email",
    }

    language_display = serializers.CharField(
        source="get_language_display", read_only=True
    )
    gamification = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "email",
            "name",
            "username",
            "language",
            "language_display",
            "gamification",
            "is_blocked",
        )
        read_only_fields = ("language_display", "gamification", "is_blocked")

    @extend_schema_field(GamificationSerializer)
    def get_gamification(self, user):
        return get_user_gamification(user)

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            unknown_fields = set(data) - self.EDITABLE_FIELDS
            if unknown_fields:
                raise serializers.ValidationError(
                    dict.fromkeys(
                        sorted(unknown_fields),
                        "Aquest camp no es pot modificar des del perfil.",
                    )
                )
        return super().to_internal_value(data)

    def validate_email(self, value):
        email = value.lower()
        users = User.objects.filter(email__iexact=email)
        if self.instance:
            users = users.exclude(pk=self.instance.pk)
        if users.exists():
            raise serializers.ValidationError("Ja existeix un usuari amb aquest email.")
        return email

    def validate_username(self, value):
        username = value.strip()
        users = User.objects.filter(username__iexact=username)
        if self.instance:
            users = users.exclude(pk=self.instance.pk)
        if users.exists():
            raise serializers.ValidationError(
                "Ja existeix un usuari amb aquest username."
            )
        return username

    def validate_name(self, value):
        return value.strip()


class GuestSessionUserSerializer(serializers.Serializer):
    id = serializers.CharField()
    is_guest = serializers.BooleanField()
    login_method = serializers.ChoiceField(choices=LoginMethod.choices)


class GuestSessionResponseSerializer(serializers.Serializer):
    access = serializers.CharField()
    user = GuestSessionUserSerializer()


class CurrentUserSerializer(serializers.Serializer):
    id = serializers.JSONField()
    is_guest = serializers.BooleanField()
    login_method = serializers.ChoiceField(choices=LoginMethod.choices)
    is_blocked = serializers.BooleanField(default=False)


class LoginResponseSerializer(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField()
    user = CurrentUserSerializer()


class VerifyEmailSerializer(serializers.Serializer):
    email = serializers.EmailField()
    code = serializers.CharField(min_length=6, max_length=6)

    @staticmethod
    def validate_email(value):
        email = value.lower()
        return email

    def validate(self, attrs):
        if check_verification_code(attrs["email"], attrs["code"]):
            return attrs
        raise serializers.ValidationError({"code": "Código incorrecto o caducado."})


class ResendCodeSerializer(serializers.Serializer):
    email = serializers.EmailField()

    @staticmethod
    def validate_email(value):
        email = value.lower()
        return email


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()

    @staticmethod
    def validate_email(value):
        return value.strip().lower()


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        style={"input_type": "password"},
    )

    def validate(self, attrs):
        try:
            user_id = force_str(urlsafe_base64_decode(attrs["uid"]))
            user = User.objects.get(pk=user_id, is_active=True)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist) as exc:
            raise serializers.ValidationError(
                {"token": "El enlace no es válido o ha caducado."}
            ) from exc

        if not user.has_usable_password() or not default_token_generator.check_token(
            user, attrs["token"]
        ):
            raise serializers.ValidationError(
                {"token": "El enlace no es válido o ha caducado."}
            )

        try:
            django_validate_password(attrs["new_password"], user=user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(
                {"new_password": exc.messages}, code="password_invalid"
            ) from exc

        attrs["user"] = user
        return attrs


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class GoogleLoginSerializer(serializers.Serializer):
    id_token = serializers.CharField()

    def validate(self, attrs):
        try:
            attrs["google_data"] = verify_google_id_token(attrs["id_token"])
        except InvalidGoogleToken as e:
            raise AuthenticationFailed("Token de Google no válido.") from e
        return attrs
