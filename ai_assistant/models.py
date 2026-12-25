from django.conf import settings
from django.db import models


class DailyUsage(models.Model):
    date = models.DateField(primary_key=True)
    attempts = models.PositiveIntegerField(default=0)


class ToolAction(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    request_id = models.UUIDField()
    fingerprint = models.CharField(max_length=64)
    action = models.CharField(max_length=32)
    object_id = models.PositiveBigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "request_id", "fingerprint"], name="assistant_unique_tool_action"),
        ]
