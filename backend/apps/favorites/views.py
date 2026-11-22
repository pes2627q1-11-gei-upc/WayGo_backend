from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import generics

from apps.users.permissions import IsRegisteredUser

from .serializers import FavoriteSerializer


@extend_schema_view(
    post=extend_schema(
        tags=["Favorites"],
        summary="Guardar un punto como favorito",
        description="Guarda una estacion de bicis o un punto de carga como favorito del usuario autenticado.",
    ),
)
class FavoriteCreateView(generics.CreateAPIView):
    serializer_class = FavoriteSerializer
    permission_classes = [IsRegisteredUser]

    def perform_create(self, serializer):
        # aquí tienes que decirle al serializer qué usuario guardar
        user = self.request.user
        serializer.save(user=user)
