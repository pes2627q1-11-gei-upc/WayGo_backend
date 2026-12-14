from django.db import IntegrityError, transaction
from django.db.models import CharField, Count, OuterRef, Q, Subquery, Value
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.stations.models import BikeStation, ChargingPoint
from apps.users.permissions import IsRegisteredUser

from .models import Review, ReviewReaction, ReviewReport
from .serializers import (
    DuplicateReportException,
    ReviewCreateSerializer,
    ReviewReactionInputSerializer,
    ReviewReactionStateSerializer,
    ReviewReadSerializer,
    ReviewReportCreateSerializer,
    ReviewUpdateSerializer,
)
from .tasks import moderate_review_report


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
        queryset = Review.objects.filter(
            point_id=point_id, is_hidden=False
        ).select_related("user", "point")

        queryset = queryset.annotate(
            likes_count=Count(
                "reactions",
                filter=Q(reactions__kind=ReviewReaction.Kind.LIKE),
                distinct=True,
            ),
            dislikes_count=Count(
                "reactions",
                filter=Q(reactions__kind=ReviewReaction.Kind.DISLIKE),
                distinct=True,
            ),
        )
        if self.request.user.is_authenticated and not getattr(
            self.request.user, "is_guest", False
        ):
            queryset = queryset.annotate(
                my_reaction=Subquery(
                    ReviewReaction.objects.filter(
                        review_id=OuterRef("pk"), user=self.request.user
                    ).values("kind")[:1]
                )
            )
        else:
            queryset = queryset.annotate(
                my_reaction=Value(None, output_field=CharField())
            )
        return queryset.order_by("-created_at")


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


class ReviewReactionView(APIView):
    permission_classes = [IsRegisteredUser]

    def get_review(self):
        return get_object_or_404(Review, pk=self.kwargs["review_id"])

    def check_review_owner(self, review):
        if review.user_id == self.request.user.pk:
            raise PermissionDenied(
                "No pots reaccionar a una ressenya que has publicat tu mateix."
            )

    def reaction_state(self, review, reaction):
        counts = ReviewReaction.objects.filter(review=review).aggregate(
            likes_count=Count("id", filter=Q(kind=ReviewReaction.Kind.LIKE)),
            dislikes_count=Count("id", filter=Q(kind=ReviewReaction.Kind.DISLIKE)),
        )
        return {
            "review_id": review.pk,
            "reaction": reaction,
            **counts,
        }

    @extend_schema(
        tags=["Reviews"],
        summary="Reaccionar a una ressenya",
        description=(
            "Afegeix un like o dislike. Si ja hi havia una reacció, la substitueix; "
            "repetir la mateixa petició no duplica el recompte. No es pot reaccionar "
            "a una ressenya pròpia."
        ),
        request=ReviewReactionInputSerializer,
        responses={200: ReviewReactionStateSerializer},
    )
    def post(self, request, *args, **kwargs):
        review = self.get_review()
        self.check_review_owner(review)

        serializer = ReviewReactionInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reaction = serializer.validated_data["kind"]
        ReviewReaction.objects.update_or_create(
            user=request.user,
            review=review,
            defaults={"kind": reaction},
        )
        return Response(
            self.reaction_state(review, reaction), status=status.HTTP_200_OK
        )

    @extend_schema(
        tags=["Reviews"],
        summary="Retirar la meva reacció d'una ressenya",
        description=(
            "Elimina el like o dislike de l'usuari autenticat. Si no tenia cap "
            "reacció, el recompte queda sense canvis."
        ),
        responses={200: ReviewReactionStateSerializer},
    )
    def delete(self, request, *args, **kwargs):
        review = self.get_review()
        self.check_review_owner(review)
        ReviewReaction.objects.filter(user=request.user, review=review).delete()
        return Response(self.reaction_state(review, None), status=status.HTTP_200_OK)


class ReviewReportCreateView(generics.CreateAPIView):
    serializer_class = ReviewReportCreateSerializer
    permission_classes = [IsRegisteredUser]
    queryset = ReviewReport.objects.all()

    @extend_schema(
        tags=["Reviews"],
        summary="Denunciar una ressenya",
        description=(
            "Envia una denúncia sobre una ressenya per a revisió. "
            "Un usuari no pot denunciar dues vegades la mateixa ressenya ni la seva pròpia."
        ),
        responses={
            201: ReviewReportCreateSerializer,
            400: OpenApiResponse(description="Dades invàlides o ressenya pròpia."),
            401: OpenApiResponse(description="Usuari no autenticat."),
            403: OpenApiResponse(description="Compte bloquejat o usuari convidat."),
            404: OpenApiResponse(description="Ressenya inexistent."),
            409: OpenApiResponse(description="Ja has denunciat aquesta ressenya."),
        },
    )
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)

    def perform_create(self, serializer):
        try:
            with transaction.atomic():
                report = serializer.save(reporter=self.request.user)
                transaction.on_commit(
                    lambda: moderate_review_report.delay(report.pk),
                    robust=True,
                )
        except IntegrityError as exc:
            raise DuplicateReportException() from exc
