"""Platform-agnostic bot contracts, normalized updates, and error types."""

from dataclasses import dataclass
from typing import Literal, Protocol

from app.bot import Platform

MAX_BOT_FILE_BYTES = 5 * 1024 * 1024


class BotDeliveryError(Exception):
    def __init__(
        self,
        message: str,
        *,
        permanent: bool = False,
        status_code: int | None = None,
        retry_after_seconds: int | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.permanent = permanent
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds


class BotFileTooLargeError(BotDeliveryError):
    def __init__(self, message: str = "file_too_large"):
        super().__init__(message, permanent=True, status_code=413)


@dataclass(frozen=True)
class ContactPayload:
    phone_number: str
    user_id: int | None
    first_name: str | None = None
    last_name: str | None = None


@dataclass(frozen=True)
class FileAttachment:
    file_id: str
    kind: Literal["photo", "document"]
    file_size: int | None = None
    file_name: str | None = None
    mime_type: str | None = None


@dataclass(frozen=True)
class NormalizedUpdate:
    platform: Platform
    update_id: int
    kind: Literal["message", "callback_query", "unsupported"]
    chat_type: str | None
    chat_id: int | None
    from_user_id: int | None
    message_id: int | None = None
    text: str | None = None
    callback_query_id: str | None = None
    callback_data: str | None = None
    contact: ContactPayload | None = None
    attachment: FileAttachment | None = None


def _as_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    return None


def _as_str(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _parse_contact(raw_contact: object) -> ContactPayload | None:
    if not isinstance(raw_contact, dict):
        return None
    phone = _as_str(raw_contact.get("phone_number"))
    if not phone:
        return None
    return ContactPayload(
        phone_number=phone,
        user_id=_as_int(raw_contact.get("user_id")),
        first_name=_as_str(raw_contact.get("first_name")),
        last_name=_as_str(raw_contact.get("last_name")),
    )


def _parse_attachment(message: dict) -> FileAttachment | None:
    photos = message.get("photo")
    if isinstance(photos, list) and photos:
        valid_photos = [
            item
            for item in photos
            if isinstance(item, dict) and isinstance(item.get("file_id"), str)
        ]
        if valid_photos:
            chosen = max(
                valid_photos,
                key=lambda item: (_as_int(item.get("file_size")) or -1, valid_photos.index(item)),
            )
            return FileAttachment(
                file_id=chosen["file_id"],
                kind="photo",
                file_size=_as_int(chosen.get("file_size")),
            )

    document = message.get("document")
    if isinstance(document, dict) and isinstance(document.get("file_id"), str):
        return FileAttachment(
            file_id=document["file_id"],
            kind="document",
            file_size=_as_int(document.get("file_size")),
            file_name=_as_str(document.get("file_name")),
            mime_type=_as_str(document.get("mime_type")),
        )
    return None


def parse_bot_api_update(platform: Platform, raw: object) -> NormalizedUpdate:
    """Normalize a Telegram/Bale Bot API update dict into a strict NormalizedUpdate."""
    if not isinstance(raw, dict):
        raise ValueError("update_must_be_object")
    update_id = _as_int(raw.get("update_id"))
    if update_id is None:
        raise ValueError("missing_update_id")

    message = raw.get("message")
    if isinstance(message, dict):
        chat = message.get("chat") if isinstance(message.get("chat"), dict) else {}
        sender = message.get("from") if isinstance(message.get("from"), dict) else {}
        text = _as_str(message.get("text"))
        if text is None:
            text = _as_str(message.get("caption"))
        return NormalizedUpdate(
            platform=platform,
            update_id=update_id,
            kind="message",
            chat_type=_as_str(chat.get("type")),
            chat_id=_as_int(chat.get("id")),
            from_user_id=_as_int(sender.get("id")),
            message_id=_as_int(message.get("message_id")),
            text=text,
            contact=_parse_contact(message.get("contact")),
            attachment=_parse_attachment(message),
        )

    callback = raw.get("callback_query")
    if isinstance(callback, dict):
        sender = callback.get("from") if isinstance(callback.get("from"), dict) else {}
        cb_message = callback.get("message") if isinstance(callback.get("message"), dict) else {}
        chat = cb_message.get("chat") if isinstance(cb_message.get("chat"), dict) else {}
        return NormalizedUpdate(
            platform=platform,
            update_id=update_id,
            kind="callback_query",
            chat_type=_as_str(chat.get("type")),
            chat_id=_as_int(chat.get("id")),
            from_user_id=_as_int(sender.get("id")),
            message_id=_as_int(cb_message.get("message_id")),
            callback_query_id=_as_str(callback.get("id")),
            callback_data=_as_str(callback.get("data")),
        )

    # Unsupported update types (edited_message, channel_post, my_chat_member, etc.)
    chat_type = None
    chat_id = None
    for key in ("edited_message", "channel_post", "edited_channel_post", "my_chat_member"):
        payload = raw.get(key)
        if isinstance(payload, dict) and isinstance(payload.get("chat"), dict):
            chat_type = _as_str(payload["chat"].get("type"))
            chat_id = _as_int(payload["chat"].get("id"))
            break
    return NormalizedUpdate(
        platform=platform,
        update_id=update_id,
        kind="unsupported",
        chat_type=chat_type,
        chat_id=chat_id,
        from_user_id=None,
    )


class BotDeliveryClient(Protocol):
    def send_message(
        self,
        chat_id: int,
        text: str,
        *,
        reply_markup: dict | None = None,
        parse_mode: str | None = None,
    ) -> int: ...

    def send_photo(
        self,
        chat_id: int,
        photo: bytes,
        *,
        filename: str = "receipt.jpg",
        caption: str | None = None,
        reply_markup: dict | None = None,
        parse_mode: str | None = None,
    ) -> int: ...

    def clear_reply_markup(self, chat_id: int, message_id: int) -> None: ...


class BotPlatformClient(BotDeliveryClient, Protocol):
    platform: Platform

    def edit_message_text(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        *,
        reply_markup: dict | None = None,
    ) -> None: ...

    def answer_callback_query(
        self,
        callback_query_id: str,
        *,
        text: str | None = None,
        show_alert: bool = False,
    ) -> None: ...

    def download_file(
        self,
        file_id: str,
        *,
        max_bytes: int = MAX_BOT_FILE_BYTES,
    ) -> tuple[bytes, str | None]: ...

    def normalize_update(self, raw: object) -> NormalizedUpdate: ...

    def close(self) -> None: ...
