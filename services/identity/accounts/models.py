import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Custom user foundation; authentication features are implemented separately."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
