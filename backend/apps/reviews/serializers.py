from rest_framework import serializers

from apps.stations.models import BikeStation, ChargingPoint, MobilityPoint

from .models import Review


class ReviewCreateSerializer(serializers.ModelSerializer):
    point_id = serializers.PrimaryKeyRelatedField(
        source="point", queryset=MobilityPoint.objects.all()
    )
    username = serializers.CharField(source="user.username", read_only=True)
    date = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = Review
        fields = ["id", "point_id", "username", "date", "rating", "comment"]
        read_only_fields = ["id", "username", "date"]

    def validate_point_id(self, point):
        if not (
            BikeStation.objects.filter(point_id=point.pk).exists()
            or ChargingPoint.objects.filter(point_id=point.pk).exists()
        ):
            raise serializers.ValidationError(
                "El punt ha de ser una estació de bicicletes o un punt de càrrega."
            )
        return point


class ReviewReadSerializer(serializers.ModelSerializer):
    point_id = serializers.CharField(source="point.pk", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)
    date = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = Review
        fields = ["id", "point_id", "username", "date", "rating", "comment"]


class ReviewUpdateSerializer(serializers.ModelSerializer):
    point_id = serializers.CharField(source="point.pk", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)
    date = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = Review
        fields = ["id", "point_id", "username", "date", "rating", "comment"]
        read_only_fields = ["id", "point_id", "username", "date"]
