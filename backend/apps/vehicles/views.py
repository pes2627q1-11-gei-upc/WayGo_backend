from django.db.models import Prefetch
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import generics
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.permissions import IsRegisteredUser

from .models import CHARGER_TYPE_CHOICES, Vehicle, VehicleUser
from .serializers import VehicleSerializer
from .services import get_makes_catalog


@extend_schema_view(
    get=extend_schema(tags=["vehicles"]),
    post=extend_schema(tags=["vehicles"]),
)
class VehicleListCreateView(generics.ListCreateAPIView):
    serializer_class = VehicleSerializer
    permission_classes = [IsRegisteredUser]

    def get_queryset(self):
        return (
            Vehicle.objects.filter(users=self.request.user)
            .prefetch_related(
                Prefetch(
                    "user_links",
                    queryset=VehicleUser.objects.filter(user=self.request.user),
                    to_attr="request_user_links",
                )
            )
            .distinct()
        )


@extend_schema_view(get=extend_schema(tags=["vehicles"]))
class VehicleDetailView(generics.RetrieveAPIView):
    serializer_class = VehicleSerializer
    permission_classes = [IsRegisteredUser]
    lookup_field = "license_plate"
    http_method_names = ["get", "head", "options"]

    def get_queryset(self):
        return Vehicle.objects.filter(users=self.request.user).prefetch_related(
            Prefetch(
                "user_links",
                queryset=VehicleUser.objects.filter(user=self.request.user),
                to_attr="request_user_links",
            )
        )


class VehicleMakesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="List vehicle makes and models from OpenEV Data",
        responses={200: OpenApiResponse(description="OpenEV Data makes catalog")},
        tags=["vehicles"],
    )
    def get(self, request):
        return Response(get_makes_catalog())


class VehicleChargerTypesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="List supported vehicle charger types",
        responses={200: OpenApiResponse(description="Charger type values and labels")},
        tags=["vehicles"],
    )
    def get(self, request):
        return Response(
            [{"value": value, "label": label} for value, label in CHARGER_TYPE_CHOICES]
        )
