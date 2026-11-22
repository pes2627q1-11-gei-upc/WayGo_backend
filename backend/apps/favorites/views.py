from rest_framework import generics

from apps.users.permissions import IsRegisteredUser

from .serializers import FavoriteSerializer


class FavoriteCreateView(generics.CreateAPIView):
    serializer_class = FavoriteSerializer
    permission_classes = [IsRegisteredUser]

    def perform_create(self, serializer):
        # aquí tienes que decirle al serializer qué usuario guardar
        user = self.request.user
        serializer.save(user=user)
