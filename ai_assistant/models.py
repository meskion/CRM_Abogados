from django.db import models


class DailyUsage(models.Model):
    date = models.DateField(primary_key=True)
    attempts = models.PositiveIntegerField(default=0)
