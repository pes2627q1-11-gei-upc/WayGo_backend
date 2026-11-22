from rest_framework import serializers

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
