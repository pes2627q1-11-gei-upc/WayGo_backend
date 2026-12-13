from django.db.models import Case, IntegerField, Q, Value, When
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
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .filters import BikeStationFilter, ChargingPointFilter, SafeInBBoxFilter
from .models import BikeStation, ChargerType, ChargingPoint, MobilityPoint
from .reve import refresh_charging_point_on_demand
from .serializers import (
    BikeStationDetailSerializer,
    BikeStationListSerializer,
    ChargerTypeSerializer,
    ChargingPointDetailSerializer,
    ChargingPointListSerializer,
    MobilityPointSuggestionSerializer,
)

# Define a reusable bounding box parameter for our map views
bbox_parameter = OpenApiParameter(
    name="in_bbox",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    description="Bounding box limits to filter the points in the map. Format: min_lon,min_lat,max_lon,max_lat",
)


class NormalizedStationErrorMixin:
    def handle_exception(self, exc):
        response = super().handle_exception(exc)
        if isinstance(exc, ValidationError) and response is not None:
            response.data = {
                "detail": "Parámetros de consulta o datos inválidos.",
                "errors": response.data,
            }
        return response


@extend_schema_view(
    list=extend_schema(
        summary="List Charging Points (Map Markers)",
        description="Returns a lightweight GeoJSON list of charging points within the requested bounding box.",
        parameters=[bbox_parameter],
        responses={
            200: ChargingPointListSerializer,
            400: OpenApiResponse(
                description="Parámetros de filtrado o bbox inválidos."
            ),
        },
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
class ChargingPointViewSet(NormalizedStationErrorMixin, viewsets.ReadOnlyModelViewSet):
    queryset = ChargingPoint.objects.all()
    permission_classes = [AllowAny]

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        instance = refresh_charging_point_on_demand(instance)
        serializer = self.get_serializer(instance)
        return Response(serializer.data)

    # Filtro espacial nativo de DRF-GIS
    bbox_filter_field = "location"
    filter_backends = (SafeInBBoxFilter, DjangoFilterBackend)
    filterset_class = ChargingPointFilter

    def get_serializer_class(self):
        if self.action == "list":
            return ChargingPointListSerializer
        return ChargingPointDetailSerializer

    def get_object(self):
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
        responses={
            200: BikeStationListSerializer,
            400: OpenApiResponse(
                description="Parámetros de filtrado o bbox inválidos."
            ),
        },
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
class BikeStationViewSet(NormalizedStationErrorMixin, viewsets.ReadOnlyModelViewSet):
    queryset = BikeStation.objects.all()
    permission_classes = [AllowAny]
    bbox_filter_field = "location"
    filter_backends = (SafeInBBoxFilter, DjangoFilterBackend)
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
class ChargerTypeViewSet(NormalizedStationErrorMixin, viewsets.ReadOnlyModelViewSet):
    queryset = ChargerType.objects.all()
    serializer_class = ChargerTypeSerializer
    permission_classes = [AllowAny]


@extend_schema(
    summary="Search Stations & Adresses (autocomplete)",
    description="Returns a list of stations and addresses matching the search query for autocomplete suggestions.",
    parameters=[
        OpenApiParameter(
            name="q",
            type=OpenApiTypes.STR,
            location=OpenApiParameter.QUERY,
            required=True,
            description="Search text for station title or street address (min 3 characters).",
        ),
        OpenApiParameter(
            name="kind",
            type=OpenApiTypes.INT,
            location=OpenApiParameter.QUERY,
            required=False,
            enum=["charging_point", "bike_station"],
            description="Optional filter to return only a specific kind of station.",
        ),
        OpenApiParameter(
            name="limit",
            type=OpenApiTypes.INT,
            location=OpenApiParameter.QUERY,
            required=False,
            default=15,
            description="Maximum number of results to return (between 1 and 100, default 15).",
        ),
    ],
    responses={
        200: MobilityPointSuggestionSerializer(many=True),
        400: OpenApiResponse(
            description="Parámetros de consulta inválidos (p. ej., q demasiado corto o limit fuera de rango)."
        ),
    },
)
class MobilityPointSuggestionView(NormalizedStationErrorMixin, ListAPIView):
    serializer_class = MobilityPointSuggestionSerializer
    permission_classes = [AllowAny]
    pagination_class = None

    DEFAULT_LIMIT = 15
    MAX_LIMIT = 100

    def get_limit(self) -> int:
        raw_limit = self.request.query_params.get("limit")
        if raw_limit is None or raw_limit == "":
            return self.DEFAULT_LIMIT
        try:
            limit = int(raw_limit)
        except ValueError:
            raise ValidationError(
                {"limit": "El parámetro 'limit' debe ser un número entero."}
            ) from None
        if limit < 1:
            raise ValidationError(
                {"limit": "El parámetro 'limit' debe ser al menos 1."}
            )
        return min(limit, self.MAX_LIMIT)

    def rank_results(self, queryset, query: str, user):
        return queryset.annotate(
            text_relevance=Case(
                When(name__istartswith=query, then=Value(1)),
                When(address__istartswith=query, then=Value(2)),
                default=Value(3),
                output_field=IntegerField(),
            )
        ).order_by("text_relevance", "name")

    def get_queryset(self):
        query = (self.request.query_params.get("q") or "").strip()
        limit = self.get_limit()

        if len(query) < 2:
            return MobilityPoint.objects.none()

        qs = MobilityPoint.objects.select_related(
            "chargingpoint", "bikestation"
        ).filter(Q(name__icontains=query) | Q(address__icontains=query))

        kind = self.request.query_params.get("kind")
        if kind == "charging_point":
            qs = qs.filter(chargingpoint__isnull=False)
        elif kind == "bike_station":
            qs = qs.filter(bikestation__isnull=False)

        ranked_qs = self.rank_results(qs, query, self.request.user)
        return ranked_qs[:limit]
