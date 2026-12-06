from django.urls import path

from .views import BikeSuitabilityView

urlpatterns = [
    path("suitability/", BikeSuitabilityView.as_view(), name="bike-suitability"),
]
