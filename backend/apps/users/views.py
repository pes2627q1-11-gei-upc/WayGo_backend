from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.users.models import User
from apps.users.serializers import RegisterSerializer, VerifyEmailSerializer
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
