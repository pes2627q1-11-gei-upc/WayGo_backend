from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Prefetch
from drf_spectacular.utils import (
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.permissions import IsRegisteredUser

from .models import CHARGER_TYPE_CHOICES, Vehicle, VehicleUser
from .serializers import VehicleSelectionSerializer, VehicleSerializer
from .services import get_makes_catalog


@extend_schema_view(
    get=extend_schema(tags=["Vehicles"]),
    post=extend_schema(tags=["Vehicles"]),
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


@extend_schema_view(
    get=extend_schema(tags=["Vehicles"]),
    delete=extend_schema(tags=["Vehicles"]),
)
class VehicleDetailView(generics.RetrieveDestroyAPIView):
    serializer_class = VehicleSerializer
    permission_classes = [IsRegisteredUser]
    lookup_field = "license_plate"
    http_method_names = ["get", "delete", "head", "options"]

    def get_queryset(self):
        queryset = Vehicle.objects.filter(users=self.request.user)
        if self.request.method == "DELETE":
            queryset = queryset.select_for_update()
        return queryset.prefetch_related(
            Prefetch(
                "user_links",
                queryset=VehicleUser.objects.filter(user=self.request.user),
                to_attr="request_user_links",
            )
        )

    def destroy(self, request, *args, **kwargs):
        with transaction.atomic():
            vehicle = self.get_object()
            association = (
                VehicleUser.objects.select_for_update()
                .filter(user=request.user, vehicle=vehicle)
                .first()
            )
            if association is None:
                return Response(status=status.HTTP_404_NOT_FOUND)

            was_active = association.active
            association.delete()

            if was_active:
                next_association = (
                    VehicleUser.objects.select_for_update()
                    .filter(user=request.user)
                    .order_by("pk")
                    .first()
                )
                if next_association is not None:
                    next_association.active = True
                    next_association.save(update_fields=["active"])

            if not VehicleUser.objects.filter(vehicle=vehicle).exists():
                vehicle.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)


class VehicleSelectView(APIView):
    permission_classes = [IsRegisteredUser]

    @extend_schema(
        tags=["Vehicles"],
        summary="Select one of the current user's registered vehicles",
        request=VehicleSelectionSerializer,
        responses={200: VehicleSerializer},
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
        tags=["Vehicles"],
        summary="List vehicle makes and models from OpenEV Data",
        responses={200: OpenApiResponse(description="OpenEV Data makes catalog")},
    )
    def get(self, request):
        return Response(get_makes_catalog())


class VehicleChargerTypesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="List supported vehicle charger types",
        responses={200: OpenApiResponse(description="Charger type values and labels")},
        tags=["Vehicles"],
    )
    def get(self, request):
        return Response(
            [{"value": value, "label": label} for value, label in CHARGER_TYPE_CHOICES]
        )
