import re
from pathlib import Path

from django.contrib.contenttypes.models import ContentType

from accounts.models import DemoSeedRecord

from .models import Document


DEMO_DOCUMENTS_DIR = Path(__file__).resolve().parent.parent / "accounts" / "management" / "data" / "demo_documents"


def demo_document_name(key):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", key):
        raise ValueError("Identificador de documento de demostración no válido.")
    return f"demo/{key}.docx"


def open_document(document):
    if document.file.name.startswith("demo/"):
        record = DemoSeedRecord.objects.filter(
            content_type=ContentType.objects.get_for_model(Document),
            object_id=document.pk,
            key__startswith="document:",
        ).first()
        if record:
            key = record.key.removeprefix("document:")
            if document.file.name == demo_document_name(key):
                return (DEMO_DOCUMENTS_DIR / f"{key}.docx").open("rb")
    return document.file.open("rb")
