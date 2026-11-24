from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.models import FirebaseInstallation
from apps.users.permissions import IsRegisteredUser


class FirebaseInstallationSerializer(serializers.Serializer):
    fid = serializers.CharField(max_length=4096, trim_whitespace=True)


class FirebaseInstallationView(APIView):
    permission_classes = [IsAuthenticated, IsRegisteredUser]

    @extend_schema(
        tags=["Notifications"],
        summary="Register this app installation for push notifications",
        request=FirebaseInstallationSerializer,
        responses={201: OpenApiResponse(description="Installation registered.")},
    )
    def post(self, request):
        serializer = FirebaseInstallationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        fid = serializer.validated_data["fid"]
        FirebaseInstallation.objects.update_or_create(
            fid=fid, defaults={"user": request.user}
        )
        return Response(status=status.HTTP_201_CREATED)

    @extend_schema(
        tags=["Notifications"],
        summary="Remove this app installation from push notifications",
        request=FirebaseInstallationSerializer,
        responses={204: OpenApiResponse(description="Installation removed.")},
    )
    def delete(self, request):
        serializer = FirebaseInstallationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        FirebaseInstallation.objects.filter(
            user=request.user, fid=serializer.validated_data["fid"]
        ).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
