from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

# Rango geográfico que admite XEMA (Catalunya)
LAT_MIN, LAT_MAX = 40.522, 42.864
LON_MIN, LON_MAX = 0.154, 3.323


class BikeSuitabilityQuerySerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=LAT_MIN, max_value=LAT_MAX)
    lon = serializers.FloatField(min_value=LON_MIN, max_value=LON_MAX)
    date = serializers.DateTimeField(required=False)

    def validate(self, datos):
        ahora = timezone.now()
        fecha = datos.get("date", ahora)

        if fecha < ahora or fecha > ahora + timedelta(days=3):
            raise serializers.ValidationError(
                "La fecha debe estar entre ahora y los próximos 3 días."
            )

        datos["date"] = fecha
        return datos


class BikeSuitabilityResponseSerializer(serializers.Serializer):
    suitability = serializers.ChoiceField(
        choices=[0, 1, 2],
        help_text="0 = no recomendado, 1 = con precaución, 2 = buenas condiciones",
    )
    suitabilityDescription = serializers.CharField()
    reasons = serializers.ListField(child=serializers.CharField())
