"""Minimal Kavenegar REST client; never log API-key URLs or raw responses."""

import re
from dataclasses import dataclass
from urllib.parse import quote

import httpx

from app.core.config import Settings

API_ORIGIN = "https://api.kavenegar.com"
API_TIMEOUT = httpx.Timeout(12.0, connect=5.0)
PENDING_STATUSES = frozenset({1, 2, 4, 5})
FAILED_STATUSES = frozenset({6, 11, 13, 14})
DELIVERED_STATUS = 10


class KavenegarError(Exception):
    def __init__(self, code: str, *, uncertain: bool):
        super().__init__(code)
        self.code = code
        self.uncertain = uncertain


@dataclass(frozen=True)
class SmsResult:
    message_id: str | None
    provider_status: int


class KavenegarClient:
    def __init__(
        self,
        *,
        api_key: str,
        sender: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ):
        if not api_key:
            raise ValueError("kavenegar_api_key_required")
        self._api_root = f"{API_ORIGIN}/v1/{quote(api_key, safe='')}"
        self._sender = sender
        self._client = httpx.Client(
            transport=transport,
            timeout=API_TIMEOUT,
            follow_redirects=False,
            trust_env=False,
        )

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> "KavenegarClient":
        if not settings.kavenegar_enabled or settings.kavenegar_api_key is None:
            raise ValueError("kavenegar_not_configured")
        return cls(
            api_key=settings.kavenegar_api_key.get_secret_value(),
            sender=settings.kavenegar_sender,
            transport=transport,
        )

    @classmethod
    def from_otp_settings(
        cls,
        settings: Settings,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> "KavenegarClient":
        if not settings.otp_enabled or settings.kavenegar_api_key is None:
            raise ValueError("otp_not_configured")
        return cls(api_key=settings.kavenegar_api_key.get_secret_value(), transport=transport)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "KavenegarClient":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

    def _request(self, method: str, data: dict[str, str], *, action: str = "sms") -> list[dict]:
        try:
            response = self._client.post(f"{self._api_root}/{action}/{method}.json", data=data)
        except httpx.HTTPError:
            raise KavenegarError("sms_network_unknown", uncertain=True) from None
        try:
            payload = response.json()
        except ValueError:
            raise KavenegarError("sms_invalid_response", uncertain=True) from None
        if not isinstance(payload, dict) or not isinstance(payload.get("return"), dict):
            raise KavenegarError("sms_invalid_response", uncertain=True)
        provider_code = payload["return"].get("status")
        if not isinstance(provider_code, int) or isinstance(provider_code, bool):
            raise KavenegarError("sms_invalid_response", uncertain=True)
        if response.status_code != 200 or provider_code != 200:
            code = provider_code if provider_code != 200 else response.status_code
            raise KavenegarError(
                f"sms_api_{code}",
                uncertain=(code >= 500 or code in {408, 409, 429, 451}),
            )
        entries = payload.get("entries")
        if not isinstance(entries, list) or len(entries) != 1 or not isinstance(entries[0], dict):
            raise KavenegarError("sms_invalid_entries", uncertain=True)
        return entries

    @staticmethod
    def _message_id(value: object) -> str | None:
        if isinstance(value, bool):
            return None
        if isinstance(value, int) and value > 0:
            return str(value)
        if isinstance(value, str) and value.isascii() and value.isdecimal() and int(value) > 0:
            return value
        return None

    @staticmethod
    def _status(value: object) -> int:
        if not isinstance(value, int) or isinstance(value, bool):
            raise KavenegarError("sms_invalid_status", uncertain=True)
        return value

    def send_sms(self, *, local_id: int, receptor: str, message: str) -> SmsResult:
        if local_id <= 0 or not re.fullmatch(r"09[0-9]{9}", receptor) or not message:
            raise ValueError("invalid_sms_request")
        data = {"receptor": receptor, "message": message, "localid": str(local_id)}
        if self._sender:
            data["sender"] = self._sender
        entry = self._request("send", data)[0]
        message_id = self._message_id(entry.get("messageid"))
        if message_id is None:
            raise KavenegarError("sms_missing_message_id", uncertain=True)
        return SmsResult(message_id=message_id, provider_status=self._status(entry.get("status")))

    def send_otp(self, *, receptor: str, token: str, template: str) -> SmsResult:
        if (
            not re.fullmatch(r"09[0-9]{9}", receptor)
            or not re.fullmatch(r"[0-9]{6}", token)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", template)
        ):
            raise ValueError("invalid_otp_request")
        entry = self._request(
            "lookup",
            {
                "receptor": receptor,
                "template": template,
                "token": token,
                "type": "sms",
            },
            action="verify",
        )[0]
        message_id = self._message_id(entry.get("messageid"))
        if message_id is None:
            raise KavenegarError("otp_missing_message_id", uncertain=True)
        return SmsResult(message_id=message_id, provider_status=self._status(entry.get("status")))

    def get_status(
        self,
        *,
        message_id: str | None = None,
        local_id: int | None = None,
    ) -> SmsResult:
        if (message_id is None) == (local_id is None):
            raise ValueError("exactly_one_sms_identifier_required")
        if message_id is not None:
            if self._message_id(message_id) != message_id:
                raise ValueError("invalid_sms_message_id")
            entry = self._request("status", {"messageid": message_id})[0]
            if self._message_id(entry.get("messageid")) != message_id:
                raise KavenegarError("sms_status_mismatch", uncertain=True)
        else:
            if local_id is None or local_id <= 0:
                raise ValueError("invalid_sms_local_id")
            entry = self._request("statuslocalmessageid", {"localid": str(local_id)})[0]
            if str(entry.get("localid")) != str(local_id):
                raise KavenegarError("sms_local_id_mismatch", uncertain=True)
        return SmsResult(
            message_id=self._message_id(entry.get("messageid")),
            provider_status=self._status(entry.get("status")),
        )
