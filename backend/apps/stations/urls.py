from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .alert_views import AvailabilityAlertCreateView
from .views import BikeStationViewSet, ChargingPointViewSet

router = DefaultRouter()
router.register(r"charging-points", ChargingPointViewSet, basename="charging-point")
router.register(r"bike-stations", BikeStationViewSet, basename="bike-station")

urlpatterns = [
    path(
        "availability-alerts/",
        AvailabilityAlertCreateView.as_view(),
        name="availability-alert-create",
    ),
    path("", include(router.urls)),
]
