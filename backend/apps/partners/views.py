from rest_framework.response import Response
from rest_framework.views import APIView

from .permissions import HasCaliuAPIKey


class NearbyMobilityView(APIView):
    authentication_classes = []
    permission_classes = [HasCaliuAPIKey]

    def get(self, request):
        return Response({"message": "Hello, Caliu!"})
