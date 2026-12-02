from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .alert_views import AvailabilityAlertCreateView, AvailabilityAlertDeleteView
from .views import (
    BikeStationViewSet,
    ChargerTypeViewSet,
    ChargingPointViewSet,
    MobilityPointSuggestionView,
)

router = DefaultRouter()
router.register(r"charging-points", ChargingPointViewSet, basename="charging-point")
router.register(r"bike-stations", BikeStationViewSet, basename="bike-station")
router.register(r"charger-types", ChargerTypeViewSet)

urlpatterns = [
    path(
        "availability-alerts/",
        AvailabilityAlertCreateView.as_view(),
        name="availability-alert-create",
    ),
    path(
        "availability-alerts/<int:alert_id>/",
        AvailabilityAlertDeleteView.as_view(),
        name="availability-alert-delete",
    ),
    path("search/", MobilityPointSuggestionView.as_view(), name="mobilitypoint-search"),
    path("", include(router.urls)),
]
