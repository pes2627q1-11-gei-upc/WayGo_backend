from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.db import models


class Language(models.TextChoices):
    SPANISH = "es", "Español"
    CATALAN = "ca", "Català"
    ENGLISH = "en", "English"


class LoginMethod(models.TextChoices):
    PASSWORD = "password", "Email and password"
    GOOGLE = "google", "Google"
    GUEST = "guest", "Guest session"


# Create your models here.
class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("An email address is required")
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("A superuser must have is_staff=True")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("A superuser must have is_superuser=True")
        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    username = models.CharField(max_length=50, unique=True)
    first_name = None
    last_name = None
    name = models.CharField(max_length=50)
    email = models.EmailField(unique=True)
    language = models.CharField(
        max_length=2,
        choices=Language.choices,
        default=Language.CATALAN,
    )
    is_blocked = models.BooleanField(default=False)
    blocked_at = models.DateTimeField(null=True, blank=True)
    blocked_reason = models.TextField(blank=True, default="")
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username", "name"]
    objects = UserManager()


class FirebaseInstallation(models.Model):
    user = models.ForeignKey(
        User, related_name="firebase_installations", on_delete=models.CASCADE
    )
    fid = models.CharField(max_length=4096, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"FCM installation for {self.user_id}"
