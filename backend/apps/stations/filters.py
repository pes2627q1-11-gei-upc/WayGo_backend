import django_filters

from .models import BikeStation, Charger, ChargerType, ChargingPoint
from rest_framework.exceptions import ValidationError
from rest_framework_gis.filters import InBBoxFilter

class SafeInBBoxFilter(InBBoxFilter):
    def get_filter_bbox(self, request):
        bbox_string = request.query_params.get(self.bbox_param, None)
        if not bbox_string:
            return None

        try:
            parts = [float(x) for x in bbox_string.split(",")]
        except ValueError:
            raise ValidationError(
                {"in_bbox": "Formato inválido."}
            )

        if len(parts) != 4:
            raise ValidationError(
                {"in_bbox": "Se requieren 4 coordenadas."}
            )

        m_lon, m_lat, M_lon, M_lat = parts
        if not(-180 <= m_lon <= 180 and -90 <= m_lat <= 90 and -180 <= M_lon <= 180 and -90 <= M_lat <= 90):
            raise ValidationError(
                {"in_bbox": "Fuera de rangos válidos."}
            )

        return super().get_filter_bbox(request)

class ChargingPointFilter(django_filters.FilterSet):
    # --- Direct ChargingPoint Choice Fields (Multi-select) ---
    status = django_filters.MultipleChoiceFilter(
        choices=ChargingPoint.Status.choices,
        help_text="Filter by point status (can pass multiple: ?status=OPEN&status=UNKNOWN).",
    )
    speed_category = django_filters.MultipleChoiceFilter(
        choices=ChargingPoint.SpeedCategory.choices,
        help_text="Filter by charging speed (e.g., ?speed_category=Fast&speed_category=Super-fast).",
    )
    current_type = django_filters.MultipleChoiceFilter(
        choices=ChargingPoint.CurrentType.choices,
        help_text="Filter by current type (e.g., ?current_type=AC&current_type=DC).",
    )

    # --- Nested Charger Relations (Requires distinct=True!) ---
    charger_type = django_filters.ModelMultipleChoiceFilter(
        field_name="chargers__charger_type",
        queryset=ChargerType.objects.all(),
        distinct=True,
        help_text="Filter points having at least one charger of these ChargerType IDs.",
    )
    charger_status = django_filters.MultipleChoiceFilter(
        field_name="chargers__status",
        choices=Charger.Status.choices,
        distinct=True,
        help_text="Filter points having at least one charger in these statuses (e.g., AVAILABLE).",
    )

    # --- Numeric / Threshold Filters ---
    min_power = django_filters.NumberFilter(
        field_name="chargers__power",
        lookup_expr="gte",
        distinct=True,
        help_text="Minimum power in kW of at least one charger at the point.",
    )
    max_price = django_filters.NumberFilter(
        field_name="chargers__price",
        lookup_expr="lte",
        distinct=True,
        help_text="Maximum price of at least one charger at the point.",
    )

    class Meta:
        model = ChargingPoint
        fields = [
            "status",
            "speed_category",
            "current_type",
            "charger_type",
            "charger_status",
            "min_power",
            "max_price",
        ]


class BikeStationFilter(django_filters.FilterSet):
    # --- Multi-select System (Bicing, AMBici) ---
    system = django_filters.MultipleChoiceFilter(
        choices=BikeStation.SystemType.choices,
        help_text="Filter by bike system (e.g., ?system=Bicing&system=AMBici).",
    )

    # --- Boolean Filter ---
    operational = django_filters.BooleanFilter(
        help_text="Filter by operational status (true/false).",
    )

    # --- Availability Thresholds ---
    min_electric_bikes = django_filters.NumberFilter(
        field_name="available_electric_bikes",
        lookup_expr="gte",
        help_text="Minimum available electric bikes.",
    )
    min_mechanical_bikes = django_filters.NumberFilter(
        field_name="available_mechanical_bikes",
        lookup_expr="gte",
        help_text="Minimum available mechanical bikes.",
    )
    min_slots = django_filters.NumberFilter(
        field_name="available_slots",
        lookup_expr="gte",
        help_text="Minimum available empty docking slots.",
    )

    class Meta:
        model = BikeStation
        fields = [
            "system",
            "operational",
            "min_electric_bikes",
            "min_mechanical_bikes",
            "min_slots",
        ]
