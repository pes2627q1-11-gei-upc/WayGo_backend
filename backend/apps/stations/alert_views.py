from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.permissions import IsRegisteredUser

from .alert_serializers import (
    AvailabilityAlertCreateSerializer,
    AvailabilityAlertSerializer,
)
from .availability import notify_available_point
from .models import AvailabilityAlert, BikeStation, Charger


class AvailabilityAlertCreateView(APIView):
    permission_classes = [IsAuthenticated, IsRegisteredUser]

    @extend_schema(
        tags=["Availability alerts"],
        summary="List the authenticated user's pending availability alerts",
        responses={200: AvailabilityAlertSerializer(many=True)},
    )
    def get(self, request):
        alerts = (
            AvailabilityAlert.objects.filter(
                user=request.user,
                active=True,
            )
            .select_related("point")
            .order_by("created_at")
        )
        return Response(AvailabilityAlertSerializer(alerts, many=True).data)

    @extend_schema(
        tags=["Availability alerts"],
        summary="Create an availability alert for a bike station or charging point",
        request=AvailabilityAlertCreateSerializer,
        responses={
            201: AvailabilityAlertSerializer,
            400: OpenApiResponse(description="The station or alert data is invalid."),
        },
    )
    def post(self, request):
        serializer = AvailabilityAlertCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not request.user.firebase_installations.exists():
            return Response(
                {"detail": "Registra primer un dispositiu per rebre notificacions."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        data = serializer.validated_data
        alert, created = AvailabilityAlert.objects.get_or_create(
            user=request.user,
            point=data["point"],
            kind=data["kind"],
            active=True,
        )
        if data["kind"] == AvailabilityAlert.Kind.BIKE:
            station = BikeStation.objects.get(point_id=data["point_id"])
            if (
                station.available_electric_bikes + station.available_mechanical_bikes
                > 0
            ):
                notify_available_point.delay(data["kind"], data["point_id"])
        elif Charger.objects.filter(
            charging_point_id=data["point_id"],
            status=Charger.Status.AVAILABLE,
        ).exists():
            notify_available_point.delay(data["kind"], data["point_id"])
        result = AvailabilityAlertSerializer(alert)
        response_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(result.data, status=response_status)


class AvailabilityAlertDeleteView(APIView):
    permission_classes = [IsAuthenticated, IsRegisteredUser]

    @extend_schema(
        tags=["Availability alerts"],
        summary="Delete one of the authenticated user's pending availability alerts",
        responses={
            204: OpenApiResponse(description="The pending alert was deleted."),
            404: OpenApiResponse(description="The pending alert was not found."),
        },
    )
    def delete(self, request, alert_id):
        alert = get_object_or_404(
            AvailabilityAlert,
            pk=alert_id,
            user=request.user,
            active=True,
        )
        alert.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
