from django.conf import settings
from django.db import models

from projects.models import Project


class AIConversation(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_conversations"
    )
    title = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = False
        db_table = "ai_conversations"
        ordering = ["-updated_at", "-id"]

    def __str__(self):
        return self.title


class AIMessage(models.Model):
    class Role(models.TextChoices):
        USER = "user", "کاربر"
        ASSISTANT = "assistant", "دستیار"

    class Task(models.TextChoices):
        CHAT = "chat", "گفتگوی آزاد"
        DRAFT = "draft", "ساخت پیش‌نویس پروژه"
        SUGGEST = "suggest", "پیشنهاد پروژه‌ی مناسب"
        ANALYZE = "analyze", "تحلیل پروژه"
        PROPOSAL = "proposal", "نوشتن یا بهبود پیشنهاد"

    id = models.BigAutoField(primary_key=True)
    conversation = models.ForeignKey(
        AIConversation, on_delete=models.CASCADE, related_name="messages"
    )
    role = models.CharField(max_length=10, choices=Role.choices)
    task = models.CharField(max_length=10, choices=Task.choices, default=Task.CHAT)
    content = models.TextField()
    project = models.ForeignKey(
        Project, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    data = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "ai_messages"
        ordering = ["id"]
