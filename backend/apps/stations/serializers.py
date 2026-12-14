from rest_framework import serializers
from rest_framework_gis.serializers import GeoFeatureModelSerializer

from .models import BikeStation, Charger, ChargerType, ChargingPoint, MobilityPoint


class ChargerTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChargerType
        fields = ["charger_id", "name", "image"]


class ChargerSerializer(serializers.ModelSerializer):
    charger_type = ChargerTypeSerializer(read_only=True)

    class Meta:
        model = Charger
        fields = [
            "charger_id",
            "power",
            "price",
            "schedule",
            "charger_type",
            "currency",
            "price_per_kwh",
            "price_per_minute",
            "connection_fee",
            "parking_fee_per_hour",
            "parking_grace_minutes",
            "is_free",
            "tariff_updated_at",
        ]


class ChargingPointListSerializer(GeoFeatureModelSerializer):
    """
    Historia de Usuario #93: Endpoint para obtener estaciones.
    Solo envía los datos estrictamente necesarios para dibujar el marcador en Flutter.
    """

    class Meta:
        model = ChargingPoint
        geo_field = "location"
        fields = ["point_id", "status", "speed_category", "current_type"]


class ChargingPointDetailSerializer(GeoFeatureModelSerializer):
    """
    Historia de Usuario #99: Endpoint de detalle.
    Incluye todos los cargadores anidados y metadatos completos.
    """

    chargers = ChargerSerializer(many=True, read_only=True)

    class Meta:
        model = ChargingPoint
        geo_field = "location"
        fields = [
            "point_id",
            "name",
            "address",
            "number_of_chargers",
            "status",
            "speed_category",
            "current_type",
            "chargers",
        ]


class BikeStationListSerializer(GeoFeatureModelSerializer):
    """
    Serializador ligero para los marcadores de bicicletas en el mapa (US #93).
    """

    class Meta:
        model = BikeStation
        geo_field = "location"
        fields = ["point_id", "system", "operational"]


class BikeStationDetailSerializer(GeoFeatureModelSerializer):
    """
    Serializador detallado para la ficha de la estación de bicicletas (US #99).
    """

    class Meta:
        model = BikeStation
        geo_field = "location"
        fields = [
            "point_id",
            "name",
            "address",
            "system",
            "capacity",
            "available_electric_bikes",
            "available_mechanical_bikes",
            "available_slots",
            "operational",
            "last_updated",
        ]


class MobilityPointSuggestionSerializer(serializers.ModelSerializer):
    kind = serializers.SerializerMethodField()
    latitude = serializers.FloatField(source="location.y", read_only=True)
    longitude = serializers.FloatField(source="location.x", read_only=True)

    class Meta:
        model = MobilityPoint
        fields = ["point_id", "name", "address", "kind", "latitude", "longitude"]

    def get_kind(self, obj) -> str:
        if hasattr(obj, "chargingpoint"):
            return "charging_point"
        elif hasattr(obj, "bikestation"):
            return "bike_station"
        return "unknown"
