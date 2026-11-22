from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.geos import Point

from apps.stations.models import BikeStation, ChargingPoint


def nearby_mobility_points(lat: float, lon: float, radius_m: int):
    punto = Point(lon, lat, srid=4326)

    bikeStations = BikeStation.objects.annotate(
        distance=Distance("location", punto)
    ).filter(distance__lte=radius_m)
    chargingPoints = ChargingPoint.objects.annotate(
        distance=Distance("location", punto)
    ).filter(distance__lte=radius_m)

    union = list(bikeStations) + list(chargingPoints)
    stations_sorted = sorted(union, key=lambda x: x.distance)
    return stations_sorted
