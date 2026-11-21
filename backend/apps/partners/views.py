from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from .permissions import HasCaliuAPIKey
from .serializers import NearbyMobilityPointSerializer, NearbyMobilityQuerySerializer
from .services import nearby_mobility_points

lat_parameter = OpenApiParameter(
    name="lat",
    type=OpenApiTypes.FLOAT,
    location=OpenApiParameter.QUERY,
    description="Latitud del evento.",
    required=True,
)


lon_parameter = OpenApiParameter(
    name="lon",
    type=OpenApiTypes.FLOAT,
    location=OpenApiParameter.QUERY,
    description="Longitud del evento.",
    required=True,
)


radius_parameter = OpenApiParameter(
    name="radius",
    type=OpenApiTypes.INT,
    location=OpenApiParameter.QUERY,
    description="Radio de búsqueda en metros (por defecto 1500, máximo 5000).",
    required=False,
)


api_key_parameter = OpenApiParameter(
    name="X-API-Key",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.HEADER,
    description="Clave de API asignada a Caliu.",
    required=True,
)


@extend_schema(
    summary="Opciones de movilidad cercanas (para Caliu)",
    description="Devuelve estaciones de Bicing/AMBici y puntos de carga cercanos a un punto, ordenados por distancia.",
    parameters=[lat_parameter, lon_parameter, radius_parameter, api_key_parameter],
    responses={200: NearbyMobilityPointSerializer(many=True)},
)
class NearbyMobilityView(APIView):
    authentication_classes = []
    permission_classes = [HasCaliuAPIKey]

    def get(self, request):
        query_serializer = NearbyMobilityQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        datos = query_serializer.validated_data
        resultado = nearby_mobility_points(
            lat=datos["lat"], lon=datos["lon"], radius_m=datos["radius"]
        )
        serializer = NearbyMobilityPointSerializer(resultado, many=True)
        return Response({"results": serializer.data})
