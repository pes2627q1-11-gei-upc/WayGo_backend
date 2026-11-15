from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Prefetch
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.permissions import IsRegisteredUser
from .models import Vehicle, VehicleUser
from .serializers import VehicleSelectionSerializer, VehicleSerializer
from .services import get_makes_catalog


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


class VehicleSelectView(APIView):
    permission_classes = [IsRegisteredUser]

    @extend_schema(
        tags=["Vehicles"],
        summary="Select one of the current user's registered vehicles",
        description=(
            "Activates the selected vehicle for the authenticated user and "
            "deactivates their other vehicles. The vehicle must already be "
            "associated with the user's account."
        ),
        request=VehicleSelectionSerializer,
        responses={
            200: VehicleSerializer,
            400: OpenApiResponse(description="The submitted data is invalid."),
            401: OpenApiResponse(description="Authentication is required."),
            403: OpenApiResponse(
                description="A registered user account is required."
            ),
            404: OpenApiResponse(
                description="The vehicle is not associated with this user."
            ),
        },
    )
    def post(self, request):
        selection = VehicleSelectionSerializer(data=request.data)
        selection.is_valid(raise_exception=True)
        license_plate = selection.validated_data["license_plate"]

        with transaction.atomic():
            user = get_user_model().objects.select_for_update().get(pk=request.user.pk)
            association = (
                VehicleUser.objects.select_related("vehicle")
                .filter(user=user, vehicle__license_plate=license_plate)
                .first()
            )
            if association is None:
                return Response(
                    {"detail": "Vehicle is not registered to this user."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            VehicleUser.objects.filter(user=user, active=True).update(active=False)
            association.active = True
            association.save(update_fields=["active"])

        vehicle = association.vehicle
        vehicle.request_user_links = [association]
        return Response(
            VehicleSerializer(vehicle, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )


class VehicleMakesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="List vehicle makes and models from OpenEV Data",
        responses={200: OpenApiResponse(description="OpenEV Data makes catalog")},
    )
    def get(self, request):
        return Response(get_makes_catalog())
