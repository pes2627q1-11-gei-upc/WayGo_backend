from django.http import Http404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import viewsets
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework_gis.filters import InBBoxFilter

from .filters import BikeStationFilter, ChargingPointFilter
from .models import BikeStation, ChargerType, ChargingPoint
from .serializers import (
    BikeStationDetailSerializer,
    BikeStationListSerializer,
    ChargerTypeSerializer,
    ChargingPointDetailSerializer,
    ChargingPointListSerializer,
)

# Define a reusable bounding box parameter for our map views
bbox_parameter = OpenApiParameter(
    name="in_bbox",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    description="Bounding box limits to filter the points in the map. Format: min_lon,min_lat,max_lon,max_lat",
)


@extend_schema_view(
    list=extend_schema(
        summary="List Charging Points (Map Markers)",
        description="Returns a lightweight GeoJSON list of charging points within the requested bounding box.",
        parameters=[bbox_parameter],
        responses={200: ChargingPointListSerializer},
    ),
    retrieve=extend_schema(
        summary="Get Charging Point Details",
        description="Returns detailed information about a specific charging point, including its nested chargers.",
        responses={
            200: ChargingPointDetailSerializer,
            404: OpenApiResponse(
                description="El identificador del punto de carga no existe o no es válido"
            ),
        },
    ),
)
class ChargingPointViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = ChargingPoint.objects.all()
    permission_classes = [AllowAny]
    # Filtro espacial nativo de DRF-GIS
    bbox_filter_field = "location"
    filter_backends = (InBBoxFilter, DjangoFilterBackend)
    filterset_class = ChargingPointFilter

    def get_serializer_class(self):
        if self.action == "list":
            return ChargingPointListSerializer
        return ChargingPointDetailSerializer

    def get_object(self):
        """Historia de Usuario #101: Gestionar identificadores no válidos y errores."""
        try:
            return super().get_object()
        except Http404:
            raise NotFound(
                detail="El punto de carga solicitado no existe o el identificador es inválido."
            ) from None


@extend_schema_view(
    list=extend_schema(
        summary="List Bike Stations (Map Markers)",
        description="Returns a lightweight GeoJSON list of bike stations within the requested bounding box.",
        parameters=[bbox_parameter],
        responses={200: BikeStationListSerializer},
    ),
    retrieve=extend_schema(
        summary="Get Bike Station Details",
        description="Returns detailed information about a specific bike station, including available bikes and empty slots.",
        responses={
            200: BikeStationDetailSerializer,
            404: OpenApiResponse(
                description="La estación de bicicletas solicitada no existe o el identificador es inválido"
            ),
        },
    ),
)
class BikeStationViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = BikeStation.objects.all()
    permission_classes = [AllowAny]
    bbox_filter_field = "location"
    filter_backends = (InBBoxFilter, DjangoFilterBackend)
    filterset_class = BikeStationFilter

    def get_serializer_class(self):
        if self.action == "list":
            return BikeStationListSerializer
        return BikeStationDetailSerializer

    def get_object(self):
        try:
            return super().get_object()
        except Http404:
            raise NotFound(
                detail="La estación de bicicletas solicitada no existe o el identificador es inválido."
            ) from None


@extend_schema(
    summary="List Charger Types",
    description="Returns all available charger/connector types to populate frontend filter options.",
)
class ChargerTypeViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = ChargerType.objects.all()
    serializer_class = ChargerTypeSerializer
    permission_classes = [AllowAny]
