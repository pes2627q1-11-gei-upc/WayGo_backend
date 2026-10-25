from django.contrib.auth.password_validation import (
    validate_password as django_validate_password,
)
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import User
from .services import check_verification_code


class RegisterSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("email", "username", "name", "password")
        extra_kwargs = {
            "password": {"write_only": True},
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
