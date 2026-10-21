from django.urls import path

from apps.users.views import CurrentUserView, GuestSessionView, RegisterView

urlpatterns = [
    path("register/", RegisterView.as_view(), name="register"),
    path("guest-session/", GuestSessionView.as_view(), name="guest-session"),
    path("me/", CurrentUserView.as_view(), name="me"),
]
