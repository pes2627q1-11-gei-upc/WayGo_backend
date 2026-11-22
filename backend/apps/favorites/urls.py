from django.urls import path

from .views import FavoriteCreateView

urlpatterns = [
    path("", FavoriteCreateView.as_view(), name="favorite-create"),
]
