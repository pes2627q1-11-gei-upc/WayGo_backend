from rest_framework import serializers

from apps.stations.models import BikeStation, ChargingPoint

from .models import Favorite


class FavoriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Favorite
        fields = ["id", "point", "added_at"]
        read_only_fields = ["id", "added_at"]

    def validate(self, attrs):
        user = self.context["request"].user
        if Favorite.objects.filter(user=user, point=attrs["point"]).exists():
            raise serializers.ValidationError(
                {"point": "Ya existe en la lista de favoritos."}
            )
        return attrs


class FavoritePointSerializer(serializers.Serializer):
    """Representación enriquecida del punto favorito (bici o cargador)."""

    def to_representation(self, instance):
        common = {
            "point_id": instance.point_id,
            "name": instance.name,
            "address": instance.address,
        }

        try:
            station = instance.bikestation
        except BikeStation.DoesNotExist:
            station = None
        if station is not None:
            return {
                **common,
                "type": "bike_station",
                "available_electric_bikes": station.available_electric_bikes,
                "available_mechanical_bikes": station.available_mechanical_bikes,
                "available_slots": station.available_slots,
                "system": station.system,
            }

        try:
            charging_point = instance.chargingpoint
        except ChargingPoint.DoesNotExist:
            charging_point = None
        if charging_point is not None:
            return {
                **common,
                "type": "charging_point",
                "number_of_chargers": charging_point.number_of_chargers,
                "status": charging_point.status,
                "speed_category": charging_point.speed_category,
                "current_type": charging_point.current_type,
            }

        return {**common, "type": "unknown"}


class FavoriteListSerializer(serializers.ModelSerializer):
    point = FavoritePointSerializer(read_only=True)

    class Meta:
        model = Favorite
        fields = ["id", "point", "added_at"]
