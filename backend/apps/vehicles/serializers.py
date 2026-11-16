from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework import serializers

from .models import Vehicle, VehicleUser


class VehicleSerializer(serializers.ModelSerializer):
    active = serializers.SerializerMethodField()
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = Vehicle
        fields = ["license_plate", "brand", "model", "image_url", "active"]
        read_only_fields = ["active", "image_url"]
        extra_kwargs = {"license_plate": {"validators": []}}

    def get_active(self, obj):
        request_user = self.context["request"].user
        links = getattr(obj, "request_user_links", None)
        if links is not None:
            return links[0].active
        return VehicleUser.objects.get(vehicle=obj, user=request_user).active

    def get_image_url(self, obj):
        return None

    def validate_license_plate(self, value):
        return value.strip().upper()

    def create(self, validated_data):
        request_user = self.context["request"].user
        existing_vehicle = Vehicle.objects.filter(
            license_plate=validated_data["license_plate"]
        ).first()
        if existing_vehicle and (
            existing_vehicle.brand != validated_data["brand"]
            or existing_vehicle.model != validated_data["model"]
        ):
            raise serializers.ValidationError(
                {"license_plate": "Vehicle already exists with a different model."}
            )

        with transaction.atomic():
            user = get_user_model().objects.select_for_update().get(pk=request_user.pk)
            defaults = {
                key: value
                for key, value in validated_data.items()
                if key != "license_plate"
            }
            vehicle, _ = Vehicle.objects.get_or_create(
                license_plate=validated_data["license_plate"],
                defaults=defaults,
            )
            if (
                vehicle.brand != validated_data["brand"]
                or vehicle.model != validated_data["model"]
            ):
                raise serializers.ValidationError(
                    {"license_plate": "Vehicle already exists with a different model."}
                )
            if not VehicleUser.objects.filter(user=user, vehicle=vehicle).exists():
                is_first_vehicle = not VehicleUser.objects.filter(user=user).exists()
                VehicleUser.objects.create(
                    user=user,
                    vehicle=vehicle,
                    active=is_first_vehicle,
                )
        return vehicle


class VehicleSelectionSerializer(serializers.Serializer):
    license_plate = serializers.CharField(max_length=15)

    def validate_license_plate(self, value):
        return value.strip().upper()
