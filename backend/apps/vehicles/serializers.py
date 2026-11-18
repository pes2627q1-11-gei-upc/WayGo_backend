from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework import serializers

from .models import CHARGER_TYPE_CHOICES, Vehicle, VehicleUser
from .services import get_brand_logo_url


class VehicleSerializer(serializers.ModelSerializer):
    active = serializers.SerializerMethodField()
    image_url = serializers.SerializerMethodField()
    charger_types = serializers.ListField(
        child=serializers.ChoiceField(choices=CHARGER_TYPE_CHOICES),
        required=False,
        allow_empty=True,
        max_length=2,
    )
    max_ac_power_kw = serializers.DecimalField(
        max_digits=7, decimal_places=2, required=False, allow_null=True, default=0
    )
    max_dc_power_kw = serializers.DecimalField(
        max_digits=7, decimal_places=2, required=False, allow_null=True, default=0
    )
    battery_capacity_kwh = serializers.DecimalField(
        max_digits=7, decimal_places=2, required=False, allow_null=True, default=0
    )

    class Meta:
        model = Vehicle
        fields = [
            "license_plate",
            "brand",
            "model",
            "image_url",
            "active",
            "charger_types",
            "max_ac_power_kw",
            "max_dc_power_kw",
            "battery_capacity_kwh",
        ]
        read_only_fields = ["active", "image_url"]
        extra_kwargs = {
            "license_plate": {"validators": []},
        }

    def get_active(self, obj):
        request_user = self.context["request"].user
        links = getattr(obj, "request_user_links", None)
        if links is not None:
            return links[0].active
        return VehicleUser.objects.get(vehicle=obj, user=request_user).active

    def get_image_url(self, obj):
        return get_brand_logo_url(obj.brand)

    def validate_license_plate(self, value):
        return value.strip().upper()

    def validate_charger_types(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError(
                "No es pot repetir el mateix tipus de carregador."
            )
        return value

    def validate(self, attrs):
        for field in (
            "max_ac_power_kw",
            "max_dc_power_kw",
            "battery_capacity_kwh",
        ):
            value = attrs.get(field)
            if value is not None and value < 0:
                raise serializers.ValidationError(
                    {field: "El valor no pot ser negatiu."}
                )
        return attrs

    def create(self, validated_data):
        request_user = self.context["request"].user
        validated_data.setdefault("charger_types", [])

        validated_data["image_url"] = get_brand_logo_url(validated_data["brand"])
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
            vehicle, created = Vehicle.objects.get_or_create(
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
            if not created:
                fields_to_update = []
                for field in (
                    "image_url",
                    "charger_types",
                    "max_ac_power_kw",
                    "max_dc_power_kw",
                    "battery_capacity_kwh",
                ):
                    new_value = defaults.get(field)
                    current_value = getattr(vehicle, field)
                    if field == "image_url" and new_value != current_value:
                        setattr(vehicle, field, new_value)
                        fields_to_update.append(field)
                    elif new_value and not current_value:
                        setattr(vehicle, field, new_value)
                        fields_to_update.append(field)
                if fields_to_update:
                    vehicle.save(update_fields=fields_to_update)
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
