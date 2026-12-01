"""Secure bot receipt download and Magic Bytes MIME detection adapter."""

from fastapi import HTTPException

from app.bot.clients.base import (
    MAX_BOT_FILE_BYTES,
    BotDeliveryError,
    BotFileTooLargeError,
    BotPlatformClient,
    FileAttachment,
)
from app.services.payments import MAX_RECEIPT_BYTES, validate_and_prepare_image

HEIF_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1"}


class BotMediaError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def detect_receipt_mime(data: bytes) -> str:
    """Detect real image MIME strictly from Magic Bytes, ignoring untrusted HTTP headers."""
    if not data:
        raise BotMediaError("invalid_receipt_image")
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    if len(data) >= 12 and data[4:8] == b"ftyp" and data[8:12] in HEIF_BRANDS:
        return "image/heic"
    raise BotMediaError("invalid_receipt_image")


def download_and_validate_receipt(
    client: BotPlatformClient,
    attachment: FileAttachment,
    *,
    max_bytes: int = min(MAX_BOT_FILE_BYTES, MAX_RECEIPT_BYTES),
) -> tuple[bytes, str]:
    """Download a receipt file within strict size limits and verify Magic Bytes + Pillow decode."""
    if attachment.file_size is not None and attachment.file_size > max_bytes:
        raise BotMediaError("invalid_receipt_size")

    try:
        raw_bytes, _ = client.download_file(attachment.file_id, max_bytes=max_bytes)
    except BotFileTooLargeError:
        raise BotMediaError("invalid_receipt_size") from None
    except BotDeliveryError as error:
        if error.permanent:
            raise BotMediaError("invalid_receipt_image") from None
        raise

    if not raw_bytes:
        raise BotMediaError("invalid_receipt_image")
    if len(raw_bytes) > max_bytes:
        raise BotMediaError("invalid_receipt_size")

    detected_mime = detect_receipt_mime(raw_bytes)
    try:
        validate_and_prepare_image(raw_bytes, detected_mime)
    except HTTPException as error:
        detail = error.detail if isinstance(error.detail, str) else "invalid_receipt_image"
        if detail == "invalid_receipt_size":
            raise BotMediaError("invalid_receipt_size") from None
        raise BotMediaError("invalid_receipt_image") from None
    return raw_bytes, detected_mime
