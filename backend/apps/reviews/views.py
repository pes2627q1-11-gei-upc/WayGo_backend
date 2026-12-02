from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import generics
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny

from apps.stations.models import BikeStation, ChargingPoint
from apps.users.permissions import IsRegisteredUser

from .models import Review
from .serializers import (
    ReviewCreateSerializer,
    ReviewReadSerializer,
    ReviewUpdateSerializer,
)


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


class ReviewListByPointView(generics.ListAPIView):
    serializer_class = ReviewReadSerializer
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Reviews"],
        summary="Consultar les ressenyes d'un punt",
        description=(
            "Retorna totes les ressenyes d'una estació de bicicletes o d'un punt "
            "de càrrega, amb el nom d'usuari, la data, la puntuació i el comentari."
        ),
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        point_id = self.kwargs["point_id"]
        point_exists = (
            BikeStation.objects.filter(point_id=point_id).exists()
            or ChargingPoint.objects.filter(point_id=point_id).exists()
        )
        if not point_exists:
            raise NotFound(
                "No existe una estación de bicicletas o punto de carga con ese ID."
            )

        return (
            Review.objects.filter(point_id=point_id)
            .select_related("user", "point")
            .order_by("-created_at")
        )


class ReviewUpdateView(generics.UpdateAPIView):
    serializer_class = ReviewUpdateSerializer
    permission_classes = [IsRegisteredUser]
    http_method_names = ["patch", "options"]

    def get_queryset(self):
        return Review.objects.filter(user=self.request.user).select_related(
            "user", "point"
        )

    @extend_schema(
        tags=["Reviews"],
        summary="Editar una ressenya pròpia",
        description=(
            "Modifica parcialment la puntuació o el comentari d'una ressenya "
            "de l'usuari autenticat."
        ),
        request=ReviewUpdateSerializer(partial=True),
        responses=ReviewReadSerializer,
    )
    def patch(self, request, *args, **kwargs):
        return super().patch(request, *args, **kwargs)


class ReviewDeleteView(generics.DestroyAPIView):
    serializer_class = ReviewReadSerializer
    permission_classes = [IsRegisteredUser]

    def get_queryset(self):
        return Review.objects.filter(user=self.request.user)

    @extend_schema(
        tags=["Reviews"],
        summary="Eliminar una ressenya pròpia",
        description="Elimina una ressenya de l'usuari autenticat.",
        responses={204: OpenApiResponse(description="Ressenya eliminada.")},
    )
    def delete(self, request, *args, **kwargs):
        return super().delete(request, *args, **kwargs)
