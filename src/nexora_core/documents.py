"""Local extraction helpers for supported user-provided documents."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

MAX_DOCUMENT_BYTES = 5 * 1024 * 1024
MAX_EXTRACTED_CHARS = 120_000
SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".docx"}


class DocumentError(ValueError):
    """A document is invalid, unsupported, or cannot be safely extracted."""


def extract_document_text(filename: str, content: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise DocumentError("Formato no compatible. Usa PDF, TXT o DOCX.")
    if not content:
        raise DocumentError("El archivo está vacío.")
    if len(content) > MAX_DOCUMENT_BYTES:
        raise DocumentError("El archivo supera el límite de 5 MB.")
    if suffix == ".txt":
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise DocumentError("El archivo TXT debe estar codificado en UTF-8.") from exc
    elif suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise DocumentError("La lectura de PDF no está instalada. Instala NEXORA con el extra documents.") from exc
        try:
            reader = PdfReader(io.BytesIO(content), strict=True)
            if reader.is_encrypted:
                raise DocumentError("No se admiten PDF protegidos con contraseña.")
            if len(reader.pages) > 100:
                raise DocumentError("El PDF supera el límite de 100 páginas.")
            text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
        except DocumentError:
            raise
        except Exception as exc:
            raise DocumentError("No se pudo leer el PDF. Comprueba que el archivo sea válido.") from exc
    else:
        try:
            from docx import Document
        except ImportError as exc:
            raise DocumentError("La lectura de DOCX no está instalada. Instala NEXORA con el extra documents.") from exc
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                entries = archive.infolist()
                if len(entries) > 1000 or sum(item.file_size for item in entries) > 20 * 1024 * 1024:
                    raise DocumentError("El DOCX contiene demasiados datos descomprimidos.")
            document = Document(io.BytesIO(content))
            parts = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
            for table in document.tables:
                for row in table.rows:
                    parts.append(" | ".join(cell.text.strip() for cell in row.cells))
            text = "\n".join(parts)
        except Exception as exc:
            raise DocumentError("No se pudo leer el DOCX. Comprueba que el archivo sea válido.") from exc
    text = text.replace("\x00", "").strip()
    if not text:
        raise DocumentError("No se encontró texto extraíble. Los PDF escaneados necesitan OCR, que aún no está incluido.")
    if len(text) > MAX_EXTRACTED_CHARS:
        text = text[:MAX_EXTRACTED_CHARS]
    return text
