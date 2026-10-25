from rest_framework import generics
from rest_framework.permissions import AllowAny

from apps.users.serializers import RegisterSerializer
from apps.users.services import create_verification_code
from apps.users.tasks import send_verification_email


# Create your views here.
class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [AllowAny]
    authentication_classes = []

    def perform_create(self, serializer):
        user = serializer.save()
        code = create_verification_code(user.email)
        send_verification_email.delay(user.email, code)
