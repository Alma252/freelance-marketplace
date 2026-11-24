from django.conf import settings
from django.db import models

from projects.models import Skill


class Profile(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        db_column="user_id",
        related_name="profile",
    )
    professional_title = models.CharField(max_length=150, null=True, blank=True)
    bio = models.TextField(null=True, blank=True)
    location = models.CharField(max_length=150, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    skills = models.ManyToManyField(
        Skill,
        db_table="user_skills",
        related_name="profiles",
    )

    class Meta:
        managed = False
        db_table = "profiles_user"