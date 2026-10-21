from rest_framework import generics
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import AccessToken

from apps.users.models import LoginMethod
from apps.users.permissions import IsRegisteredUser
from apps.users.serializers import RegisterSerializer, UserProfileSerializer


# Create your views here.
class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [AllowAny]
    authentication_classes = []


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
