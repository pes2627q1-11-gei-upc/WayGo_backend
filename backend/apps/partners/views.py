from rest_framework.response import Response
from rest_framework.views import APIView

from .permissions import HasCaliuAPIKey
from .serializers import NearbyMobilityPointSerializer, NearbyMobilityQuerySerializer
from .services import nearby_mobility_points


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
