from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.db import models

# Create your models here.
class UserManager(BaseUserManager) :
    def create_user(self, username, password=None, **extra_fields):
        
        pass

    def set_password(self, raw_password):
        pass

    def create_superuser(self, username, password=None, **extra_fields):
        pass



class User(AbstractUser):
    username = None
    email = models.EmailField(unique=True)
    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []
    objects = UserManager()



