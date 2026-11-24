from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import generics

from apps.users.permissions import IsRegisteredUser

from .models import Favorite
from .serializers import FavoriteListSerializer, FavoriteSerializer


@extend_schema_view(
    get=extend_schema(
        tags=["Favorites"],
        summary="Listar mis favoritos",
        description="Devuelve los favoritos del usuario autenticado, mas recientes primero, "
        "con los datos del punto (bici o cargador) ya incluidos.",
    ),
    post=extend_schema(
        tags=["Favorites"],
        summary="Guardar un punto como favorito",
        description="Guarda una estacion de bicis o un punto de carga como favorito del usuario autenticado.",
    ),
)
class FavoriteListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsRegisteredUser]

    def get_serializer_class(self):
        if self.request.method == "GET":
            return FavoriteListSerializer
        return FavoriteSerializer

    def get_queryset(self):
        return (
            Favorite.objects.filter(user=self.request.user)
            .select_related("point", "point__bikestation", "point__chargingpoint")
            .order_by("-added_at")
        )

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


@extend_schema_view(
    delete=extend_schema(
        tags=["Favorites"],
        summary="Quitar un favorito",
        description="Elimina uno de los favoritos del usuario autenticado. "
        "No se puede borrar un favorito de otro usuario.",
    ),
)
class FavoriteDestroyView(generics.DestroyAPIView):
    serializer_class = FavoriteSerializer
    permission_classes = [IsRegisteredUser]

    def get_queryset(self):
        return Favorite.objects.filter(user=self.request.user)
