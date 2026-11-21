from django.urls import path

from .views import (
    VehicleChargerTypesView,
    VehicleDetailView,
    VehicleListCreateView,
    VehicleMakesView,
    VehicleSelectView,
)

urlpatterns = [
    path("", VehicleListCreateView.as_view(), name="vehicle-list-create"),
    path("makes/", VehicleMakesView.as_view(), name="vehicle-makes"),
    path("select/", VehicleSelectView.as_view(), name="vehicle-select"),
    path(
        "charger-types/",
        VehicleChargerTypesView.as_view(),
        name="vehicle-charger-types",
    ),
    path("<str:license_plate>/", VehicleDetailView.as_view(), name="vehicle-detail"),
]
