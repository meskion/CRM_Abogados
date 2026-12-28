from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, router, transaction


class ActiveManager(models.Manager):
    def get_queryset(self):
        filters = {"deleted_at__isnull": True}
        filters.update({f"{parent}__deleted_at__isnull": True for parent in self.model.deleted_parents})
        return super().get_queryset().filter(**filters)


class SoftDeleteModel(models.Model):
    deleted_at = models.DateTimeField(null=True, blank=True, editable=False)
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, editable=False,
        on_delete=models.PROTECT, related_name="+",
    )
    deleted_parents = ()

    objects = ActiveManager()
    all_objects = models.Manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self._state.adding:
            return super().save(*args, **kwargs)
        database = kwargs.get("using") or router.db_for_write(type(self), instance=self)
        with transaction.atomic(using=database):
            current = (
                type(self).all_objects.using(database).select_for_update()
                .filter(pk=self.pk).values("deleted_at").first()
            )
            if current is not None and not type(self).objects.using(database).filter(pk=self.pk).exists():
                raise ValidationError("No se puede modificar un elemento eliminado.")
            return super().save(*args, **kwargs)
