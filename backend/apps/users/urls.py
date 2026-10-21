from django.urls import path

from apps.users.views import (
    CurrentUserView,
    GuestSessionView,
    RegisterView,
    UserProfileView,
)

urlpatterns = [
    path("register/", RegisterView.as_view(), name="register"),
    path("profile/", UserProfileView.as_view(), name="profile"),
    path("guest-session/", GuestSessionView.as_view(), name="guest-session"),
    path("me/", CurrentUserView.as_view(), name="me"),
]
