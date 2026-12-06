from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import BikeSuitabilityQuerySerializer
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
)
class BikeSuitabilityView(APIView):
    def get(self, request):
        query_serializer = BikeSuitabilityQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        datos = query_serializer.validated_data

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

        return Response(resultado)