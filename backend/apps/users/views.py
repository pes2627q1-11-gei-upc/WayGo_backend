from drf_spectacular.utils import (
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import generics
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.users.models import LoginMethod
from apps.users.permissions import IsRegisteredUser
from apps.users.serializers import (
    CurrentUserSerializer,
    GuestSessionResponseSerializer,
    LoginResponseSerializer,
    LoginSerializer,
    RegisterSerializer,
    UserProfileSerializer,
)


# Create your views here.
@extend_schema_view(
    post=extend_schema(
        tags=["Authentication"],
        summary="Register a user account",
        responses={
            201: RegisterSerializer,
            400: OpenApiResponse(
                description="The submitted registration data is invalid."
            ),
        },
    )
)
class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [AllowAny]
    authentication_classes = []


class LoginView(APIView):
    """Authenticate a registered user and issue a JWT token pair."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=["Authentication"],
        summary="Log in with email or username and password",
        request=LoginSerializer,
        responses={
            200: LoginResponseSerializer,
            400: OpenApiResponse(description="The submitted data is invalid."),
            401: OpenApiResponse(description="Email or password is incorrect."),
        },
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data, context={"request": request})
        try:
            serializer.is_valid(raise_exception=True)
        except AuthenticationFailed as exc:
            return Response({"detail": exc.detail}, status=401)
        user = serializer.validated_data["user"]

        refresh = RefreshToken.for_user(user)
        return Response(
            {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "user": {
                    "id": user.pk,
                    "is_guest": False,
                    "login_method": LoginMethod.PASSWORD,
                },
            },
            status=200,
        )


@extend_schema_view(
    get=extend_schema(
        tags=["User profile"],
        summary="Get the authenticated user's profile",
        responses={
            200: UserProfileSerializer,
            401: OpenApiResponse(
                description="Authentication credentials are missing or invalid."
            ),
            403: OpenApiResponse(description="Guest sessions cannot access a profile."),
        },
    ),
    put=extend_schema(
        tags=["User profile"],
        summary="Replace the authenticated user's profile",
        description=(
            "Replaces the editable profile data. Change the password through the "
            "separate password flow."
        ),
        request=UserProfileSerializer,
        responses={
            200: UserProfileSerializer,
            400: OpenApiResponse(description="The submitted profile data is invalid."),
            401: OpenApiResponse(
                description="Authentication credentials are missing or invalid."
            ),
            403: OpenApiResponse(description="Guest sessions cannot edit a profile."),
        },
    ),
    patch=extend_schema(
        tags=["User profile"],
        summary="Partially update the authenticated user's profile",
        description=(
            "Accepts any subset of email, username, name, and language. "
            "Password and other fields cannot be changed here."
        ),
        request=UserProfileSerializer(partial=True),
        responses={
            200: UserProfileSerializer,
            400: OpenApiResponse(description="The submitted profile data is invalid."),
            401: OpenApiResponse(
                description="Authentication credentials are missing or invalid."
            ),
            403: OpenApiResponse(description="Guest sessions cannot edit a profile."),
        },
    ),
)
class UserProfileView(generics.RetrieveUpdateAPIView):
    """Retrieve or update the authenticated registered user's own profile."""

    serializer_class = UserProfileSerializer
    permission_classes = [IsRegisteredUser]

    def get_object(self):
        return self.request.user


class GuestSessionView(APIView):
    """Issue a temporary guest token without creating or storing a User."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=["Authentication"],
        summary="Start a guest session",
        description="Returns a short-lived access token. No user account is created.",
        request=None,
        responses={201: GuestSessionResponseSerializer},
    )
    def post(self, request):
        token = AccessToken()
        session_id = str(token["jti"])
        token["user_type"] = "guest"
        token["session_id"] = session_id
        token["login_method"] = LoginMethod.GUEST
        return Response(
            {
                "access": str(token),
                "user": {
                    "id": session_id,
                    "is_guest": True,
                    "login_method": LoginMethod.GUEST,
                },
            },
            status=201,
        )


class CurrentUserView(APIView):
    @extend_schema(
        tags=["Authentication"],
        summary="Get the current authenticated identity",
        responses={
            200: CurrentUserSerializer,
            401: OpenApiResponse(
                description="Authentication credentials are missing or invalid."
            ),
        },
    )
    def get(self, request):
        return Response(
            {
                "id": request.user.pk,
                "is_guest": getattr(request.user, "is_guest", False),
                "login_method": getattr(
                    request.user, "login_method", LoginMethod.PASSWORD
                ),
            }
        )
