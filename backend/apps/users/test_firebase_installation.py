import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.users.models import FirebaseInstallation, User


@pytest.fixture
def first_user(db):
    return User.objects.create_user(
        email="first@example.com",
        username="first",
        name="First",
        password="ClaveSegura2026!",
    )


@pytest.fixture
def second_user(db):
    return User.objects.create_user(
        email="second@example.com",
        username="second",
        name="Second",
        password="ClaveSegura2026!",
    )


@pytest.fixture
def authenticated_client(first_user):
    client = APIClient()
    client.force_authenticate(user=first_user)
    return client


@pytest.mark.django_db
def test_post_registers_fid_for_authenticated_user(authenticated_client, first_user):
    response = authenticated_client.post(
        reverse("fcm-installation"), {"fid": "firebase-installation-1"}, format="json"
    )

    assert response.status_code == 201
    assert FirebaseInstallation.objects.get().user == first_user
    assert FirebaseInstallation.objects.get().fid == "firebase-installation-1"


@pytest.mark.django_db
def test_post_same_fid_is_idempotent(authenticated_client, first_user):
    url = reverse("fcm-installation")

    first_response = authenticated_client.post(
        url, {"fid": "firebase-installation-1"}, format="json"
    )
    second_response = authenticated_client.post(
        url, {"fid": "firebase-installation-1"}, format="json"
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 201
    assert FirebaseInstallation.objects.filter(user=first_user).count() == 1


@pytest.mark.django_db
def test_delete_removes_only_the_authenticated_users_fid(
    authenticated_client, second_user
):
    installation = FirebaseInstallation.objects.create(
        user=second_user, fid="owned-by-second-user"
    )

    response = authenticated_client.delete(
        reverse("fcm-installation"),
        {"fid": "owned-by-second-user"},
        format="json",
    )

    assert response.status_code == 204
    assert FirebaseInstallation.objects.filter(pk=installation.pk).exists()


@pytest.mark.django_db
def test_delete_removes_the_authenticated_users_fid(authenticated_client, first_user):
    installation = FirebaseInstallation.objects.create(
        user=first_user, fid="firebase-installation-1"
    )

    response = authenticated_client.delete(
        reverse("fcm-installation"),
        {"fid": installation.fid},
        format="json",
    )

    assert response.status_code == 204
    assert not FirebaseInstallation.objects.filter(pk=installation.pk).exists()


@pytest.mark.django_db
def test_fid_endpoints_require_authentication():
    client = APIClient()
    url = reverse("fcm-installation")

    post_response = client.post(url, {"fid": "firebase-installation-1"}, format="json")
    delete_response = client.delete(
        url, {"fid": "firebase-installation-1"}, format="json"
    )

    assert post_response.status_code == 401
    assert delete_response.status_code == 401


@pytest.mark.django_db
def test_post_rejects_missing_fid(authenticated_client):
    response = authenticated_client.post(reverse("fcm-installation"), {}, format="json")

    assert response.status_code == 400
    assert "fid" in response.data
