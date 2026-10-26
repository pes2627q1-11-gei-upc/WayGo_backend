from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import ChargingPointViewSet, BikeStationViewSet

router = DefaultRouter()
router.register(r'charging-points', ChargingPointViewSet, basename='charging-point')
router.register(r'bike-stations', BikeStationViewSet, basename='bike-station')

urlpatterns = [
    path('', include(router.urls)),
]