from django.core.cache import cache
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import (
    BikeSuitabilityQuerySerializer,
    BikeSuitabilityResponseSerializer,
)
from .services import XemaServiceError, get_bike_suitability

lat_parameter = OpenApiParameter(
    name="lat",
    type=OpenApiTypes.FLOAT,
    location=OpenApiParameter.QUERY,
    description="Latitud del usuario.",
    required=True,
)

lon_parameter = OpenApiParameter(
    name="lon",
    type=OpenApiTypes.FLOAT,
    location=OpenApiParameter.QUERY,
    description="Longitud del usuario.",
    required=True,
)

date_parameter = OpenApiParameter(
    name="date",
    type=OpenApiTypes.DATETIME,
    location=OpenApiParameter.QUERY,
    description="Fecha de predicción (ISO 8601). Por defecto, ahora.",
    required=False,
)


@extend_schema(
    summary="Idoneidad climática para ir en bici",
    description="Consulta al servicio de XEMA si las condiciones climáticas son adecuadas para ir en bici en una ubicación y fecha concretas.",
    parameters=[lat_parameter, lon_parameter, date_parameter],
    responses={200: BikeSuitabilityResponseSerializer, 503: OpenApiTypes.OBJECT},
)
class BikeSuitabilityView(APIView):
    def get(self, request):
        query_serializer = BikeSuitabilityQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        datos = query_serializer.validated_data

        clave_cache = (
            f"xema:{round(datos['lat'], 2)}:{round(datos['lon'], 2)}:"
            f"{datos['date'].strftime('%Y-%m-%dT%H')}:{request.user.language}"
        )
        resultado = cache.get(clave_cache)
        if resultado is None:
            try:
                resultado = get_bike_suitability(
                    lat=datos["lat"],
                    lon=datos["lon"],
                    prediction_date=datos["date"].isoformat(),
                    language=request.user.language,
                )
            except XemaServiceError:
                return Response(
                    {"detail": "Servicio de clima no disponible en este momento."},
                    status=503,
                )
            cache.set(clave_cache, resultado, timeout=1800)

        return Response(resultado)
