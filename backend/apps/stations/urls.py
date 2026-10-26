from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import BikeStationViewSet, ChargingPointViewSet

router = DefaultRouter()
router.register(r'charging-points', ChargingPointViewSet, basename='charging-point')
router.register(r'bike-stations', BikeStationViewSet, basename='bike-station')

urlpatterns = [
    path('', include(router.urls)),
]
