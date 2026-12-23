from pathlib import Path

from django.core.exceptions import ValidationError


MAX_DOCUMENT_SIZE = 10 * 1024 * 1024
ALLOWED_EXTENSIONS = (".doc", ".docx", ".eml", ".pdf", ".txt")


def validate_document_file(uploaded_file):
    extension = Path(uploaded_file.name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise ValidationError(
            "Formato no admitido. Sube un PDF, Word, texto o correo .eml."
        )
    if uploaded_file.size > MAX_DOCUMENT_SIZE:
        raise ValidationError("El archivo supera el límite de 10 MB.")
