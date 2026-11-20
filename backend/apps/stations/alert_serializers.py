from rest_framework import serializers

from .models import AvailabilityAlert, BikeStation, ChargingPoint


class AvailabilityAlertCreateSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=AvailabilityAlert.Kind.choices)
    point_id = serializers.CharField(max_length=100)

    def validate(self, attrs):
        model = (
            BikeStation
            if attrs["kind"] == AvailabilityAlert.Kind.BIKE
            else ChargingPoint
        )
        try:
            attrs["point"] = model.objects.get(
                point_id=attrs["point_id"]
            ).mobilitypoint_ptr
        except model.DoesNotExist as exc:
            raise serializers.ValidationError(
                {
                    "point_id": "No existeix una estació d'aquest tipus amb aquest identificador."
                }
            ) from exc
        return attrs


class AvailabilityAlertSerializer(serializers.ModelSerializer):
    point_id = serializers.CharField(read_only=True)
    point_name = serializers.CharField(source="point.name", read_only=True)

    class Meta:
        model = AvailabilityAlert
        fields = (
            "id",
            "kind",
            "point_id",
            "point_name",
            "active",
            "created_at",
            "notified_at",
        )
        read_only_fields = fields
