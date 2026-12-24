from django.conf import settings
from django.db import models


PORTAL_GROUP = "portal_clients"


def is_portal_user(user):
    return hasattr(user, "portal_account") or user.groups.filter(name=PORTAL_GROUP).exists()


class PortalAccount(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="portal_account")
    client = models.OneToOneField("clients.Client", on_delete=models.PROTECT, related_name="portal_account")
    email = models.EmailField(unique=True)
