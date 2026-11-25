from rest_framework import serializers

from apps.partners.utils import build_maps_url
from apps.stations.models import BikeStation, Charger


class NearbyMobilityPointSerializer(serializers.Serializer):
    def to_representation(self, instance):
        if isinstance(instance, BikeStation):
            return {
                "type": "bike_station",
                "point_id": instance.point_id,
                "name": instance.name,
                "address": instance.address,
                "distance_meters": instance.distance.m,
                "maps_url": build_maps_url(instance.location.y, instance.location.x),
                "available_electric_bikes": instance.available_electric_bikes,
                "available_mechanical_bikes": instance.available_mechanical_bikes,
                "available_slots": instance.available_slots,
                "system": instance.system,
            }
        else:
            return {
                "type": "charging_point",
                "point_id": instance.point_id,
                "name": instance.name,
                "address": instance.address,
                "distance_meters": instance.distance.m,
                "maps_url": build_maps_url(instance.location.y, instance.location.x),
                "number_of_chargers": instance.number_of_chargers,
                "status": instance.status,
                "speed_category": instance.speed_category,
                "current_type": instance.current_type,
                "available_chargers": instance.chargers.filter(
                    status=Charger.Status.AVAILABLE
                ).count(),
            }


class NearbyMobilityQuerySerializer(serializers.Serializer):
    lat = serializers.FloatField()
    lon = serializers.FloatField()
    radius = serializers.IntegerField(
        required=False, default=1500, min_value=10, max_value=5000
    )
