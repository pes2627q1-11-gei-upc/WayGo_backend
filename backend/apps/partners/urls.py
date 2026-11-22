from django.urls import path

from .views import NearbyMobilityView

urlpatterns = [
    path("nearby-mobility/", NearbyMobilityView.as_view(), name="nearby-mobility"),
]
