from django.urls import path

from .views import ReviewCreateView, ReviewListByPointView

urlpatterns = [
    path("", ReviewCreateView.as_view(), name="review-create"),
    path(
        "<str:point_id>/",
        ReviewListByPointView.as_view(),
        name="review-list-by-point",
    ),
]
