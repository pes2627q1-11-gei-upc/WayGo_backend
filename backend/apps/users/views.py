from rest_framework import generics
from rest_framework.permissions import AllowAny

from apps.users.permissions import IsRegisteredUser
from apps.users.serializers import RegisterSerializer, UserProfileSerializer


# Create your views here.
class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [AllowAny]
    authentication_classes = []


class UserProfileView(generics.RetrieveAPIView):
    """Return the profile belonging to the authenticated registered user."""

    serializer_class = UserProfileSerializer
    permission_classes = [IsRegisteredUser]

    def get_object(self):
        return self.request.user
