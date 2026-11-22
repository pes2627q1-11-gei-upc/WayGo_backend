from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from apps.users.device_views import FirebaseInstallationView
from apps.users.views import (
    CurrentUserView,
    GoogleLoginView,
    GuestSessionView,
    LoginView,
    LogoutView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    RegisterView,
    ResendCodeView,
    UserProfileView,
    VerifyEmailView,
)

urlpatterns = [
    path("register/", RegisterView.as_view(), name="register"),
    path("login/", LoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("google/", GoogleLoginView.as_view(), name="google-login"),
    path("profile/", UserProfileView.as_view(), name="profile"),
    path("guest-session/", GuestSessionView.as_view(), name="guest-session"),
    path("me/", CurrentUserView.as_view(), name="me"),
    path("verify-email/", VerifyEmailView.as_view(), name="verify-email"),
    path("resend-code/", ResendCodeView.as_view(), name="resend-code"),
    path(
        "password-reset/request/",
        PasswordResetRequestView.as_view(),
        name="password-reset-request",
    ),
    path(
        "password-reset/confirm/",
        PasswordResetConfirmView.as_view(),
        name="password-reset-confirm",
    ),
    path("token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path(
        "fcm-installation/",
        FirebaseInstallationView.as_view(),
        name="fcm-installation",
    ),
]
