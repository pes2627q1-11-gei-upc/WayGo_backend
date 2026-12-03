from rest_framework import serializers

from apps.stations.models import BikeStation, ChargingPoint, MobilityPoint

from .models import Review, ReviewReaction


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
    likes_count = serializers.SerializerMethodField()
    dislikes_count = serializers.SerializerMethodField()
    my_reaction = serializers.SerializerMethodField()

    class Meta:
        model = Review
        fields = [
            "id",
            "point_id",
            "username",
            "date",
            "rating",
            "comment",
            "likes_count",
            "dislikes_count",
            "my_reaction",
        ]

    def get_likes_count(self, obj) -> int:
        annotated_count = getattr(obj, "likes_count", None)
        if annotated_count is not None:
            return annotated_count
        return obj.reactions.filter(kind=ReviewReaction.Kind.LIKE).count()

    def get_dislikes_count(self, obj) -> int:
        annotated_count = getattr(obj, "dislikes_count", None)
        if annotated_count is not None:
            return annotated_count
        return obj.reactions.filter(kind=ReviewReaction.Kind.DISLIKE).count()

    def get_my_reaction(self, obj) -> str | None:
        if hasattr(obj, "my_reaction"):
            return obj.my_reaction

        request = self.context.get("request")
        if (
            request is None
            or not request.user.is_authenticated
            or getattr(request.user, "is_guest", False)
        ):
            return None
        return (
            obj.reactions.filter(user=request.user)
            .values_list("kind", flat=True)
            .first()
        )


class ReviewUpdateSerializer(serializers.ModelSerializer):
    point_id = serializers.CharField(source="point.pk", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)
    date = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = Review
        fields = ["id", "point_id", "username", "date", "rating", "comment"]
        read_only_fields = ["id", "point_id", "username", "date"]


class ReviewReactionInputSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=ReviewReaction.Kind.choices)


class ReviewReactionStateSerializer(serializers.Serializer):
    review_id = serializers.IntegerField()
    reaction = serializers.ChoiceField(
        choices=ReviewReaction.Kind.choices,
        allow_null=True,
    )
    likes_count = serializers.IntegerField()
    dislikes_count = serializers.IntegerField()
