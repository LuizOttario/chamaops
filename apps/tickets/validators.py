from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.files.base import File
from django.utils.translation import gettext_lazy as _

MAX_SIZE = 5 * 1024 * 1024
# Extensão -> bytes com que o arquivo precisa começar.
SIGNATURES = {
    ".png": b"\x89PNG\r\n\x1a\n",
    ".jpg": b"\xff\xd8\xff",
    ".jpeg": b"\xff\xd8\xff",
    ".pdf": b"%PDF-",
    ".txt": b"",
    ".log": b"",
}


def validate_attachment(file: File) -> None:
    if file.size > MAX_SIZE:
        raise ValidationError(_("O arquivo passa de 5 MB."))
    signature = SIGNATURES.get(Path(file.name).suffix.lower())
    if signature is None:
        raise ValidationError(_("Envie imagem PNG ou JPG, PDF, TXT ou LOG."))
    file.seek(0)
    start = file.read(1024)
    file.seek(0)
    is_text_with_binary = not signature and b"\x00" in start
    if not start.startswith(signature) or is_text_with_binary:
        raise ValidationError(_("O conteúdo não corresponde à extensão do arquivo."))
