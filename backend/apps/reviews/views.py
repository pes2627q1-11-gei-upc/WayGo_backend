from drf_spectacular.utils import extend_schema
from rest_framework import generics

from apps.users.permissions import IsRegisteredUser

from .models import Review
from .serializers import ReviewCreateSerializer


class ReviewCreateView(generics.CreateAPIView):
    serializer_class = ReviewCreateSerializer
    permission_classes = [IsRegisteredUser]
    queryset = Review.objects.all()

    @extend_schema(
        tags=["Reviews"],
        summary="Publicar una ressenya",
        description=(
            "Crea una ressenya d'una estació de bicicletes o d'un punt de càrrega. "
            "El nom d'usuari i la data es generen al servidor. El comentari és opcional."
        ),
    )
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)
