"""
Private document files (task F.1, D-186).

- Only PDF, JPEG and PNG, at most 5 MB; the first bytes must match the type
  (a renamed .exe is refused), whatever the browser says.
- Each file is encrypted with its own key (AES-256-GCM, apps.vault.crypto),
  bound to the business and the document id, and written under
  MEDIA_ROOT/<business>/farmconnect/<id>.bin. Media files are never served
  as web pages; staff and the owner download them through the API, which
  audits every look.
- The original file name is kept only as a label (cleaned), never used as a
  path.
"""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection

from apps.vault import crypto

MAX_BYTES = 5 * 1024 * 1024
TYPES = {  # extension: (content type, first bytes)
    "pdf": ("application/pdf", (b"%PDF-",)),
    "jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    "jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    "png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
}


def clean_name(name: str) -> str:
    """A safe label: the last path part, plain characters only, at most 100 characters."""
    base = re.split(r"[\\/]", name or "")[-1]
    base = re.sub(r"[^A-Za-z0-9._ -]", "_", base).strip(" .") or "document"
    return base[-100:]


def check(upload) -> tuple[bytes, str, str]:
    """Read and check an uploaded file. Returns (data, content type, clean name)."""
    if upload is None:
        raise ValidationError({"file": "Choose a file."})
    if upload.size > MAX_BYTES:
        raise ValidationError({"file": "The file is bigger than 5 MB. Take a smaller photo or scan."})
    name = clean_name(upload.name)
    extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if extension not in TYPES:
        raise ValidationError({"file": "Upload a PDF, JPG or PNG file."})
    data = upload.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValidationError({"file": "The file is bigger than 5 MB. Take a smaller photo or scan."})
    if not data:
        raise ValidationError({"file": "The file is empty."})
    content_type, magic = TYPES[extension]
    if not data.startswith(magic):
        raise ValidationError({"file": "The file does not look like a real PDF, JPG or PNG. Save it again and upload it."})
    return data, content_type, name


def folder() -> Path:
    return Path(settings.MEDIA_ROOT) / connection.schema_name / "farmconnect"


def path_for(document) -> Path:
    return folder() / f"{document.pk}.bin"


def _aad(document) -> bytes:
    return f"farmconnect|{connection.schema_name}|{document.pk}".encode()


def store(document, data: bytes) -> None:
    """Encrypt and write the file, and put the keys on the document (not saved here)."""
    sealed = crypto.seal(data, _aad(document))
    target = path_for(document)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(".tmp")
    temp.write_bytes(sealed.ciphertext)
    os.replace(temp, target)
    document.key_id, document.wrapped_key, document.key_nonce, document.nonce = sealed.kid, sealed.wrapped_key, sealed.key_nonce, sealed.nonce
    document.sha256 = hashlib.sha256(data).hexdigest()
    document.size = len(data)


def read(document) -> bytes:
    if document.file_deleted_at is not None:
        raise FileNotFoundError("The file was deleted.")
    ciphertext = path_for(document).read_bytes()
    sealed = crypto.Sealed(document.key_id, bytes(document.wrapped_key), bytes(document.key_nonce), bytes(document.nonce), ciphertext)
    return crypto.open_sealed(sealed, _aad(document))


def delete(document) -> None:
    try:
        path_for(document).unlink()
    except FileNotFoundError:
        pass
