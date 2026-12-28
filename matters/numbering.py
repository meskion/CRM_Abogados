import re

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from .models import Matter, MatterNumberSequence


MAX_NUMBER = 9223372036854775807


def create_numbered_matter(matter):
    year = timezone.localdate().year
    prefix = f"{year}-"
    for _ in range(3):
        matter.reference = ""
        try:
            with transaction.atomic():
                # El UPDATE adquiere el bloqueo también en SQLite.
                locked = MatterNumberSequence.objects.filter(year=year).update(last_number=F("last_number"))
                if not locked:
                    MatterNumberSequence.objects.get_or_create(year=year)
                    MatterNumberSequence.objects.filter(year=year).update(last_number=F("last_number"))
                sequence = MatterNumberSequence.objects.get(year=year)
                highest = sequence.last_number
                references = Matter.all_objects.filter(reference__startswith=prefix).values_list("reference", flat=True)
                for reference in references.iterator():
                    suffix = reference[len(prefix):]
                    if re.fullmatch(r"[0-9]+", suffix):
                        highest = max(highest, int(suffix))
                if highest >= MAX_NUMBER:
                    raise ValidationError("No quedan números de expediente disponibles para este año.")
                sequence.last_number = highest + 1
                sequence.save(update_fields=["last_number"])
                matter.reference = f"{prefix}{sequence.last_number:03d}"
                matter.save()
                return matter
        except IntegrityError:
            if not matter.reference or not Matter.all_objects.filter(reference=matter.reference).exists():
                raise
    raise ValidationError("No se pudo asignar un número de expediente. Inténtalo de nuevo.")
