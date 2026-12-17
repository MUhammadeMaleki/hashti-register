"""Synchronous Bale Bot API client matching Phase 0 empirical behavior."""

import html
import json
import re
from dataclasses import dataclass
from typing import Any

import httpx

from app.bot import Platform
from app.bot.clients.base import (
    MAX_BOT_FILE_BYTES,
    BotDeliveryError,
    BotFileTooLargeError,
    NormalizedUpdate,
    parse_bot_api_update,
)
from app.core.config import Settings

BALE_API_BASE = "https://tapi.bale.ai"
DEFAULT_API_TIMEOUT = httpx.Timeout(connect=5.0, read=15.0, write=15.0, pool=5.0)
DOWNLOAD_TIMEOUT = httpx.Timeout(connect=5.0, read=15.0, write=15.0, pool=5.0)


@dataclass(frozen=True)
class BaleCapabilities:
    """Empirical Phase 0 capabilities verified against https://tapi.bale.ai."""

    supports_deep_link: bool = False
    supports_share_contact_owner: bool = True
    supports_edit_reply_markup: bool = True
    supports_webhook_secret_header: bool = False
    file_download_returns_octet_stream: bool = True


BALE_CAPABILITIES = BaleCapabilities()


def format_bale_text(text: str, *, parse_mode: str | None = None) -> str:
    """Convert Telegram HTML emphasis tags into Bale's native markdown (*bold*, _italic_)."""
    if parse_mode != "HTML":
        return text
    outgoing = re.sub(r"</?(?:b|strong)>", "*", text, flags=re.IGNORECASE)
    outgoing = re.sub(r"</?(?:i|em)>", "_", outgoing, flags=re.IGNORECASE)
    return html.unescape(outgoing)


def build_bale_webhook_url(base_url: str, webhook_secret: str) -> str:
    clean_base = base_url.strip().rstrip("/")
    clean_secret = webhook_secret.strip()
    if not clean_base or not clean_secret:
        raise ValueError("Bale webhook base URL and secret are required")
    return f"{clean_base}/api/bot/webhooks/bale/{clean_secret}"


class BaleBotClient:
    platform: Platform = "bale"
    capabilities: BaleCapabilities = BALE_CAPABILITIES

    def __init__(
        self,
        *,
        token: str,
        api_base: str = BALE_API_BASE,
        transport: httpx.BaseTransport | None = None,
        http_client: httpx.Client | None = None,
    ):
        if not token or not token.strip():
            raise ValueError("Bale bot token is required")
        self._token = token.strip()
        self._api_base = api_base.rstrip("/")
        self._owns_client = http_client is None
        if http_client is not None:
            self._client = http_client
        else:
            client_kwargs: dict[str, Any] = {
                "timeout": DEFAULT_API_TIMEOUT,
                "follow_redirects": False,
                "trust_env": False,
            }
            if transport is not None:
                client_kwargs["transport"] = transport
            self._client = httpx.Client(**client_kwargs)

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> "BaleBotClient":
        if settings.bale_bot_token is None:
            raise ValueError("HASHTI_BALE_BOT_TOKEN is not configured")
        return cls(
            token=settings.bale_bot_token.get_secret_value(),
            transport=transport,
        )

    def __enter__(self) -> "BaleBotClient":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def _scrub(self, text: str) -> str:
        return text.replace(self._token, "[REDACTED]")

    def _method_url(self, method: str) -> str:
        return f"{self._api_base}/bot{self._token}/{method}"

    def _file_url(self, file_path: str) -> str:
        clean_path = file_path.lstrip("/")
        return f"{self._api_base}/file/bot{self._token}/{clean_path}"

    def _raise_api_error(self, status_code: int, body: dict | None, fallback_text: str) -> None:
        error_code = status_code
        description = fallback_text
        retry_after: int | None = None
        if isinstance(body, dict):
            if isinstance(body.get("error_code"), int):
                error_code = body["error_code"]
            if isinstance(body.get("description"), str) and body["description"]:
                description = body["description"]
            params = body.get("parameters")
            if isinstance(params, dict) and isinstance(params.get("retry_after"), int):
                retry_after = params["retry_after"]

        is_transient = error_code == 429 or error_code == 408 or error_code >= 500
        raise BotDeliveryError(
            self._scrub(f"bale_api_error:{error_code}:{description}"),
            permanent=not is_transient,
            status_code=error_code,
            retry_after_seconds=retry_after,
        )

    def _call_api(
        self,
        method: str,
        *,
        json_body: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        files: dict[str, Any] | None = None,
        timeout: httpx.Timeout = DEFAULT_API_TIMEOUT,
    ) -> Any:
        try:
            response = self._client.post(
                self._method_url(method),
                json=json_body,
                data=data,
                files=files,
                timeout=timeout,
            )
        except httpx.TimeoutException as error:
            raise BotDeliveryError(
                self._scrub(f"bale_timeout:{error}"),
                permanent=False,
            ) from None
        except httpx.HTTPError as error:
            raise BotDeliveryError(
                self._scrub(f"bale_network_error:{error}"),
                permanent=False,
            ) from None

        parsed: dict | None = None
        try:
            candidate = response.json()
            if isinstance(candidate, dict):
                parsed = candidate
        except ValueError:
            parsed = None

        if response.status_code >= 400:
            self._raise_api_error(response.status_code, parsed, response.text[:200])
        if parsed is None or parsed.get("ok") is not True:
            self._raise_api_error(
                response.status_code if response.status_code >= 400 else 502,
                parsed,
                "invalid_bale_response",
            )
        return parsed.get("result")

    def send_message(
        self,
        chat_id: int,
        text: str,
        *,
        reply_markup: dict | None = None,
        parse_mode: str | None = None,
    ) -> int:
        outgoing = format_bale_text(text, parse_mode=parse_mode)
        payload: dict[str, Any] = {"chat_id": chat_id, "text": outgoing}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        result = self._call_api("sendMessage", json_body=payload)
        if not isinstance(result, dict) or not isinstance(result.get("message_id"), int):
            raise BotDeliveryError("bale_missing_message_id", permanent=False)
        return result["message_id"]

    def send_photo_with_file_id(
        self,
        chat_id: int,
        *,
        photo: bytes | None = None,
        photo_file_id: str | None = None,
        filename: str = "poster.jpg",
        caption: str | None = None,
        reply_markup: dict | None = None,
        parse_mode: str | None = None,
    ) -> tuple[int, str | None]:
        formatted_caption = (
            format_bale_text(caption, parse_mode=parse_mode) if caption is not None else None
        )
        if photo_file_id:
            payload: dict[str, Any] = {"chat_id": chat_id, "photo": photo_file_id}
            if formatted_caption is not None:
                payload["caption"] = formatted_caption
            if reply_markup is not None:
                payload["reply_markup"] = reply_markup
            result = self._call_api("sendPhoto", json_body=payload)
        else:
            if photo is None:
                raise ValueError("photo_or_file_id_required")
            data: dict[str, Any] = {"chat_id": str(chat_id)}
            if formatted_caption is not None:
                data["caption"] = formatted_caption
            if reply_markup is not None:
                data["reply_markup"] = json.dumps(reply_markup, ensure_ascii=False)
            files = {"photo": (filename, photo, "image/jpeg")}
            result = self._call_api("sendPhoto", data=data, files=files)
        if not isinstance(result, dict) or not isinstance(result.get("message_id"), int):
            raise BotDeliveryError("bale_missing_message_id", permanent=False)
        returned_file_id: str | None = photo_file_id
        photos = result.get("photo")
        if isinstance(photos, list) and photos:
            last = photos[-1]
            if isinstance(last, dict) and isinstance(last.get("file_id"), str):
                returned_file_id = last["file_id"]
        return result["message_id"], returned_file_id

    def send_photo(
        self,
        chat_id: int,
        photo: bytes,
        *,
        filename: str = "receipt.jpg",
        caption: str | None = None,
        reply_markup: dict | None = None,
        parse_mode: str | None = None,
    ) -> int:
        message_id, _ = self.send_photo_with_file_id(
            chat_id,
            photo=photo,
            filename=filename,
            caption=caption,
            reply_markup=reply_markup,
            parse_mode=parse_mode,
        )
        return message_id

    def edit_message_text(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        *,
        reply_markup: dict | None = None,
    ) -> None:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        self._call_api("editMessageText", json_body=payload)

    def clear_reply_markup(self, chat_id: int, message_id: int) -> None:
        self._call_api(
            "editMessageReplyMarkup",
            json_body={
                "chat_id": chat_id,
                "message_id": message_id,
                "reply_markup": {"inline_keyboard": []},
            },
        )

    def answer_callback_query(
        self,
        callback_query_id: str,
        *,
        text: str | None = None,
        show_alert: bool = False,
    ) -> None:
        payload: dict[str, Any] = {
            "callback_query_id": callback_query_id,
            "show_alert": show_alert,
        }
        if text is not None:
            payload["text"] = text
        self._call_api("answerCallbackQuery", json_body=payload)

    def set_webhook(self, webhook_url: str) -> bool:
        """Register Bale webhook URL using path-based secret (Phase 0 safe mode)."""
        result = self._call_api("setWebhook", json_body={"url": webhook_url})
        return bool(result)

    def delete_webhook(self) -> bool:
        result = self._call_api("deleteWebhook", json_body={})
        return bool(result)

    def get_webhook_info(self) -> dict:
        result = self._call_api("getWebhookInfo", json_body={})
        return result if isinstance(result, dict) else {}

    def get_updates(
        self,
        *,
        offset: int | None = None,
        timeout: int = 30,
        allowed_updates: tuple[str, ...] = ("message", "callback_query"),
    ) -> list[dict]:
        payload: dict[str, Any] = {
            "timeout": timeout,
            "allowed_updates": list(allowed_updates),
        }
        if offset is not None:
            payload["offset"] = offset
        poll_timeout = httpx.Timeout(
            connect=5.0, read=float(timeout) + 10.0, write=15.0, pool=5.0
        )
        result = self._call_api("getUpdates", json_body=payload, timeout=poll_timeout)
        if not isinstance(result, list):
            raise BotDeliveryError("bale_invalid_updates_list", permanent=False)
        return [item for item in result if isinstance(item, dict)]

    def download_file(
        self,
        file_id: str,
        *,
        max_bytes: int = MAX_BOT_FILE_BYTES,
    ) -> tuple[bytes, str | None]:
        file_info = self._call_api("getFile", json_body={"file_id": file_id})
        if not isinstance(file_info, dict) or not isinstance(file_info.get("file_path"), str):
            raise BotDeliveryError("bale_missing_file_path", permanent=True)
        reported_size = file_info.get("file_size")
        if isinstance(reported_size, int) and reported_size > max_bytes:
            raise BotFileTooLargeError(f"bale_file_too_large:{reported_size}")

        file_path = file_info["file_path"]
        buffer = bytearray()
        try:
            with self._client.stream(
                "GET", self._file_url(file_path), timeout=DOWNLOAD_TIMEOUT
            ) as response:
                if response.status_code >= 400:
                    is_transient = response.status_code in {408, 429} or response.status_code >= 500
                    raise BotDeliveryError(
                        f"bale_file_download_error:{response.status_code}",
                        permanent=not is_transient,
                        status_code=response.status_code,
                    )
                content_length = response.headers.get("content-length")
                if content_length and content_length.isdigit() and int(content_length) > max_bytes:
                    raise BotFileTooLargeError(f"bale_file_too_large:{content_length}")
                for chunk in response.iter_bytes():
                    if not chunk:
                        continue
                    buffer.extend(chunk)
                    if len(buffer) > max_bytes:
                        raise BotFileTooLargeError("bale_file_stream_exceeded_limit")
        except BotDeliveryError:
            raise
        except httpx.TimeoutException as error:
            raise BotDeliveryError(
                self._scrub(f"bale_download_timeout:{error}"),
                permanent=False,
            ) from None
        except httpx.HTTPError as error:
            raise BotDeliveryError(
                self._scrub(f"bale_download_network_error:{error}"),
                permanent=False,
            ) from None

        return bytes(buffer), file_path

    def normalize_update(self, raw: object) -> NormalizedUpdate:
        return parse_bot_api_update("bale", raw)
