import email
import html
from email import policy
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from django.utils.html import strip_tags
from docx import Document as WordDocument
from docx.opc.exceptions import PackageNotFoundError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from documents.file_access import open_document


MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_TEXT_CHARS = 12000
MAX_ARCHIVE_BYTES = 25 * 1024 * 1024
MAX_PAGES = 20


def extract_document(document):
    extension = Path(document.original_filename).suffix.lower()
    if extension not in {".pdf", ".docx", ".txt", ".eml"}:
        return {"error": "Formato no compatible. El formato DOC antiguo no se puede leer."}
    try:
        with open_document(document) as source:
            data = source.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            return {"error": "El documento supera el límite de lectura."}
        truncated = False
        if extension == ".pdf":
            reader = PdfReader(BytesIO(data))
            if reader.is_encrypted:
                return {"error": "El PDF está protegido y no se puede leer."}
            truncated = len(reader.pages) > MAX_PAGES
            text = "\n".join(reader.pages[index].extract_text() or "" for index in range(min(len(reader.pages), MAX_PAGES)))
        elif extension == ".docx":
            with ZipFile(BytesIO(data)) as archive:
                if sum(item.file_size for item in archive.infolist()) > MAX_ARCHIVE_BYTES:
                    return {"error": "El documento descomprimido supera el límite de lectura."}
            word = WordDocument(BytesIO(data))
            text = "\n".join(paragraph.text for paragraph in word.paragraphs)
            for table in word.tables:
                text += "\n" + "\n".join("\t".join(cell.text for cell in row.cells) for row in table.rows)
        elif extension == ".txt":
            text = data.decode("utf-8-sig")
        else:
            message = email.message_from_bytes(data, policy=policy.default)
            part = message.get_body(preferencelist=("plain", "html")) if message.is_multipart() else message
            if part is None or part.get_content_type() not in {"text/plain", "text/html"}:
                return {"error": "El correo no contiene texto legible."}
            text = part.get_content()
            if part.get_content_type() == "text/html":
                text = html.unescape(strip_tags(text))
    except (OSError, UnicodeError, LookupError, ValueError, PdfReadError, BadZipFile, PackageNotFoundError):
        return {"error": "No se ha podido leer el documento; puede faltar o estar dañado."}
    if not text.strip():
        return {"error": "El documento no contiene texto legible. Los PDF escaneados requieren OCR."}
    truncated = truncated or len(text) > MAX_TEXT_CHARS
    return {"text": text[:MAX_TEXT_CHARS], "truncated": truncated}
