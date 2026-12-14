from django.urls import path

from .views import (
    ReviewCreateView,
    ReviewDeleteView,
    ReviewListByPointView,
    ReviewReactionView,
    ReviewReportCreateView,
    ReviewUpdateView,
)

urlpatterns = [
    path("", ReviewCreateView.as_view(), name="review-create"),
    path("reports/", ReviewReportCreateView.as_view(), name="review-report-create"),
    path("<int:pk>/edit/", ReviewUpdateView.as_view(), name="review-update"),
    path("<int:pk>/delete/", ReviewDeleteView.as_view(), name="review-delete"),
    path(
        "<int:review_id>/reaction/",
        ReviewReactionView.as_view(),
        name="review-reaction",
    ),
    path(
        "<str:point_id>/",
        ReviewListByPointView.as_view(),
        name="review-list-by-point",
    ),
]
