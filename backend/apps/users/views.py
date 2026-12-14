from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from drf_spectacular.utils import (
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import generics, status
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.users.models import LoginMethod, User
from apps.users.permissions import IsRegisteredUser, AllowBlockedRegisteredUser
from apps.users.serializers import (
    CurrentUserSerializer,
    GoogleLoginSerializer,
    GuestSessionResponseSerializer,
    LoginResponseSerializer,
    LoginSerializer,
    LogoutSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    RegisterSerializer,
    ResendCodeSerializer,
    UserProfileSerializer,
    VerifyEmailSerializer,
)
from apps.users.services import (
    create_verification_code,
    get_or_create_google_user,
    start_resend_cooldown,
    store_password_reset_email_token,
)
from apps.users.tasks import (
    send_password_changed_email,
    send_password_reset_email,
    send_verification_email,
)
from apps.users.throttles import (
    PasswordResetConfirmEmailThrottle,
    PasswordResetConfirmIPThrottle,
    PasswordResetRequestEmailThrottle,
    PasswordResetRequestIPThrottle,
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

    def perform_create(self, serializer):
        user = serializer.save()
        code = create_verification_code(user.email)
        send_verification_email.delay(user.email, code)


class LoginView(generics.GenericAPIView):
    """Authenticate a registered user and issue a JWT token pair."""

    serializer_class = LoginSerializer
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
        serializer = self.get_serializer(data=request.data)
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
                    "is_blocked": user.is_blocked,
                },
            },
            status=200,
        )


@extend_schema_view(
    get=extend_schema(
        tags=["User profile"],
        summary="Get the authenticated user's profile",
        description=(
            "Returns the user's profile and gamification data: points, current "
            "level, and unlocked trophies. Points are calculated as 10 per review, "
            "+5 per like received, and −2 per dislike received (minimum 0). "
            "Levels: Iron 0–99, Bronze 100–399, Silver 400–999, Gold 1000–2499, "
            "Platinum 2500+."
        ),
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

    def get_permissions(self):
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            return [AllowBlockedRegisteredUser()]
        return [IsRegisteredUser()]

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
                "is_blocked": getattr(request.user, "is_blocked", False),
            }
        )


class VerifyEmailView(generics.GenericAPIView):
    serializer_class = VerifyEmailSerializer
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        ser = self.get_serializer(
            data=request.data
        )  # ③ crear el serializer con lo que envió la app
        ser.is_valid(
            raise_exception=True
        )  # ③ validar (si falla, DRF responde 400 y se corta aquí)

        email = ser.validated_data["email"]  # ④ el email ya limpio (en minúsculas)
        User.objects.filter(email=email).update(
            is_active=True
        )  # ④ activarlo en la base de datos

        return Response(  # ⑤ responder a la app
            {"detail": "Email verificado correctamente."},
            status=status.HTTP_200_OK,
        )


class ResendCodeView(generics.GenericAPIView):
    serializer_class = ResendCodeSerializer
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        email = ser.validated_data["email"]
        if User.objects.filter(
            email=email, is_active=False
        ).exists() and start_resend_cooldown(email):
            code = create_verification_code(email)
            send_verification_email.delay(email, code)

        return Response(
            {
                "detail": "Si el email está pendiente de verificar, "
                "recibirás un nuevo código."
            },
            status=status.HTTP_200_OK,
        )


class PasswordResetRequestView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [
        PasswordResetRequestIPThrottle,
        PasswordResetRequestEmailThrottle,
    ]

    @extend_schema(
        tags=["Authentication"],
        summary="Request a password reset link",
        request=PasswordResetRequestSerializer,
        responses={
            200: OpenApiResponse(
                description=(
                    "If an account exists for this email, a password reset link "
                    "will be sent."
                )
            ),
            429: OpenApiResponse(description="Too many requests."),
        },
    )
    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]
        user = User.objects.filter(email__iexact=email, is_active=True).first()

        if user and user.has_usable_password():
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)

            def queue_reset_email():
                token_reference = store_password_reset_email_token(token)
                send_password_reset_email.delay(email, uid, token_reference)

            transaction.on_commit(
                queue_reset_email,
                robust=True,
            )

        return Response(
            {
                "detail": (
                    "Si existe una cuenta asociada a ese correo, recibirás "
                    "un enlace para cambiar la contraseña."
                )
            },
            status=status.HTTP_200_OK,
        )


class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [
        PasswordResetConfirmIPThrottle,
        PasswordResetConfirmEmailThrottle,
    ]

    @extend_schema(
        tags=["Authentication"],
        summary="Set a new password using a reset link",
        request=PasswordResetConfirmSerializer,
        responses={
            200: OpenApiResponse(description="The password has been changed."),
            400: OpenApiResponse(description="The link or password is invalid."),
            429: OpenApiResponse(description="Too many requests."),
        },
    )
    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]

        with transaction.atomic():
            user.set_password(serializer.validated_data["new_password"])
            user.save(update_fields=["password"])
            transaction.on_commit(
                lambda: send_password_changed_email.delay(user.email),
                robust=True,
            )

        return Response(
            {"detail": "Contraseña actualizada correctamente."},
            status=status.HTTP_200_OK,
        )


class LogoutView(generics.GenericAPIView):
    serializer_class = LogoutSerializer
    permission_classes = [IsRegisteredUser]

    def post(self, request):
        ser = self.get_serializer(data=request.data)  # ②
        ser.is_valid(raise_exception=True)  # ②

        try:
            token = RefreshToken(ser.validated_data["refresh"])  # ③
            if str(token["user_id"]) != str(request.user.pk):
                raise TokenError("El token pertenece a otro usuario.")
            token.blacklist()
        except TokenError:
            return Response(
                {"refresh": ["Token inválido o caducado."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class GoogleLoginView(generics.GenericAPIView):
    """Authenticate with a Google id_token and issue a JWT token pair."""

    serializer_class = GoogleLoginSerializer
    permission_classes = [AllowBlockedRegisteredUser]
    authentication_classes = []

    @extend_schema(
        tags=["Authentication"],
        summary="Log in with a Google account",
        request=GoogleLoginSerializer,
        responses={
            200: LoginResponseSerializer,
            201: LoginResponseSerializer,
            400: OpenApiResponse(description="The submitted data is invalid."),
            401: OpenApiResponse(description="The Google id_token is not valid."),
        },
    )
    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except AuthenticationFailed as exc:
            return Response({"detail": exc.detail}, status=401)

        user, created = get_or_create_google_user(
            serializer.validated_data["google_data"]
        )
        refresh = RefreshToken.for_user(user)
        return Response(
            {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "user": {
                    "id": user.pk,
                    "is_guest": False,
                    "login_method": LoginMethod.GOOGLE,
                    "is_blocked": user.is_blocked,
                },
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )
