import json

import httpx
import pytest
from pydantic import SecretStr

from app.bot.clients.bale import (
    BALE_CAPABILITIES,
    BaleBotClient,
    build_bale_webhook_url,
)
from app.bot.clients.base import BotDeliveryError, BotFileTooLargeError
from app.bot.dispatcher import build_enabled_clients, close_clients
from app.core.config import Settings
from app.schemas.bot_links import BotLinkTokenRequest

FAKE_BALE_TOKEN = "123456:FAKE_BALE_SECRET_TOKEN_FOR_TESTS"


def test_bale_capabilities_and_default_short_code_mode():
    assert BALE_CAPABILITIES.supports_deep_link is False
    assert BALE_CAPABILITIES.supports_share_contact_owner is True
    assert BALE_CAPABILITIES.supports_edit_reply_markup is True
    assert BALE_CAPABILITIES.supports_webhook_secret_header is False
    assert BALE_CAPABILITIES.file_download_returns_octet_stream is True

    assert BotLinkTokenRequest(platform="bale").short_code is True
    assert BotLinkTokenRequest(platform="telegram").short_code is False
    assert BotLinkTokenRequest(platform="bale", short_code=False).short_code is False

    webhook_url = build_bale_webhook_url("https://hashti.example/", "a" * 32)
    assert webhook_url == f"https://hashti.example/api/bot/webhooks/bale/{'a' * 32}"


def test_bale_client_get_updates_for_local_polling():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"ok": True, "result": [{"update_id": 12}]})

    with BaleBotClient(token=FAKE_BALE_TOKEN, transport=httpx.MockTransport(handler)) as client:
        assert client.get_updates(offset=12, timeout=1) == [{"update_id": 12}]

    assert requests == [{
        "offset": 12, "timeout": 1,
        "allowed_updates": ["message", "callback_query"],
    }]


def test_bale_client_api_methods_and_phase0_update_shapes():
    recorded: list[tuple[str, str, dict | None, bytes]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body_json = None
        if request.headers.get("content-type", "").startswith("application/json"):
            body_json = json.loads(request.content.decode("utf-8"))
        recorded.append((request.method, str(request.url), body_json, request.content))
        if request.url.path.endswith("/sendMessage"):
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 14}})
        if request.url.path.endswith("/sendPhoto"):
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 15}})
        if request.url.path.endswith("/getWebhookInfo"):
            return httpx.Response(
                200, json={"ok": True, "result": {"url": "https://hashti.example/w"}}
            )
        return httpx.Response(200, json={"ok": True, "result": True})

    with BaleBotClient(token=FAKE_BALE_TOKEN, transport=httpx.MockTransport(handler)) as client:
        markup = {"inline_keyboard": [[{"text": "تأیید", "callback_data": "pr:ok:1"}]]}
        assert client.send_message(2103, "سلام بله", reply_markup=markup) == 14
        assert (
            client.send_photo(2103, b"\xff\xd8\xffbale", caption="رسید", reply_markup=markup) == 15
        )
        client.edit_message_text(2103, 14, "ویرایش")
        client.clear_reply_markup(2103, 15)
        client.answer_callback_query("cb-bale", text="ثبت شد")
        assert client.set_webhook("https://hashti.example/api/bot/webhooks/bale/secret") is True
        assert client.get_webhook_info()["url"] == "https://hashti.example/w"
        assert client.delete_webhook() is True

        # Exact Phase 0 Bale shapes: own contact vs forwarded contact vs channel media.
        own_contact = client.normalize_update(
            {
                "update_id": 6,
                "message": {
                    "message_id": 17,
                    "from": {"id": 2103, "is_bot": False, "first_name": "کاربر"},
                    "chat": {"id": 2103, "type": "private"},
                    "contact": {
                        "phone_number": "989120001111",
                        "first_name": "کاربر",
                        "user_id": 2103,
                    },
                },
            }
        )
        assert own_contact.platform == "bale"
        assert own_contact.contact is not None
        assert own_contact.contact.user_id == own_contact.from_user_id == 2103

        forwarded_contact = client.normalize_update(
            {
                "update_id": 7,
                "message": {
                    "message_id": 18,
                    "from": {"id": 2103, "is_bot": False, "first_name": "کاربر"},
                    "chat": {"id": 2103, "type": "private"},
                    "contact": {
                        "phone_number": "+98 910 000 2222",
                        "first_name": "دیگری",
                        "user_id": 6559,
                    },
                },
            }
        )
        assert forwarded_contact.contact is not None
        assert forwarded_contact.contact.user_id == 6559
        assert forwarded_contact.contact.user_id != forwarded_contact.from_user_id

        channel_photo = client.normalize_update(
            {
                "update_id": 4,
                "message": {
                    "message_id": 8,
                    "from": {"id": 0, "is_bot": False},
                    "chat": {"id": 6142, "type": "channel"},
                    "document": {"file_id": "fid-1", "mime_type": "image/png", "file_size": 100},
                    "photo": [{"file_id": "fid-1", "file_size": 100}],
                },
            }
        )
        assert channel_photo.chat_type == "channel"
        assert channel_photo.attachment is not None and channel_photo.attachment.file_id == "fid-1"

    assert all(url.startswith("https://tapi.bale.ai/bot") for _, url, _, _ in recorded)
    assert recorded[3][2] == {
        "chat_id": 2103,
        "message_id": 15,
        "reply_markup": {"inline_keyboard": []},
    }
    assert recorded[5][2] == {"url": "https://hashti.example/api/bot/webhooks/bale/secret"}


def test_bale_client_download_octet_stream_size_limits_errors_and_settings_factory():
    download_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal download_calls
        if request.url.path.endswith("/getFile"):
            fid = json.loads(request.content.decode())["file_id"]
            if fid == "ok-bale":
                return httpx.Response(
                    200,
                    json={"ok": True, "result": {"file_path": "1711:abc:1:hash", "file_size": 8}},
                )
            if fid == "huge-bale":
                return httpx.Response(
                    200,
                    json={
                        "ok": True,
                        "result": {"file_path": "1711:huge:1:hash", "file_size": 6_000_000},
                    },
                )
            return httpx.Response(
                200, json={"ok": True, "result": {"file_path": "1711:stream:1:hash"}}
            )
        if "/file/bot" in request.url.path:
            download_calls += 1
            if request.url.path.endswith("1711:abc:1:hash"):
                return httpx.Response(
                    200,
                    content=b"\xff\xd8\xff\xe01234",
                    headers={"content-type": "application/octet-stream"},
                )
            return httpx.Response(
                200,
                content=b"X" * 2048,
                headers={"content-type": "application/octet-stream"},
            )
        text = json.loads(request.content.decode()).get("text")
        if text == "403":
            return httpx.Response(
                403, json={"ok": False, "error_code": 403, "description": "Forbidden"}
            )
        if text == "502":
            return httpx.Response(502, text="Bad Gateway")
        raise httpx.ReadTimeout(f"timeout on {request.url}", request=request)

    with BaleBotClient(token=FAKE_BALE_TOKEN, transport=httpx.MockTransport(handler)) as client:
        data, path = client.download_file("ok-bale", max_bytes=1024)
        assert data == b"\xff\xd8\xff\xe01234"
        assert path == "1711:abc:1:hash"
        assert download_calls == 1

        with pytest.raises(BotFileTooLargeError):
            client.download_file("huge-bale", max_bytes=5 * 1024 * 1024)
        assert download_calls == 1

        with pytest.raises(BotFileTooLargeError):
            client.download_file("stream-bale", max_bytes=1024)
        assert download_calls == 2

        with pytest.raises(BotDeliveryError) as e403:
            client.send_message(1, "403")
        assert e403.value.permanent is True and e403.value.status_code == 403

        with pytest.raises(BotDeliveryError) as e502:
            client.send_message(1, "502")
        assert e502.value.permanent is False and e502.value.status_code == 502

        with pytest.raises(BotDeliveryError) as timeout_err:
            client.send_message(1, "timeout")
        assert timeout_err.value.permanent is False
        assert FAKE_BALE_TOKEN not in timeout_err.value.message
        assert "[REDACTED]" in timeout_err.value.message

    settings = Settings(
        _env_file=None,
        database_url=SecretStr("postgresql+psycopg://u:p@127.0.0.1:55432/hashti_dev"),
        telegram_bot_enabled=False,
        bale_bot_enabled=True,
        bale_bot_token=SecretStr(FAKE_BALE_TOKEN),
        bale_bot_username="hashti_bale",
        bale_webhook_secret=SecretStr("s" * 32),
    )
    clients = build_enabled_clients(settings)
    try:
        assert list(clients.keys()) == ["bale"]
        assert isinstance(clients["bale"], BaleBotClient)
    finally:
        close_clients(clients)


def test_bale_client_converts_html_bold_and_italic_to_native_markdown():
    captured_payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_payloads.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 42}})

    with BaleBotClient(token=FAKE_BALE_TOKEN, transport=httpx.MockTransport(handler)) as client:
        msg_id = client.send_message(
            2103,
            "اسمت چیه؟ <b>فقط نام کوچک</b> رو بنویس &amp; <i>بفرست</i> 👇",
            parse_mode="HTML",
        )
        assert msg_id == 42

    assert len(captured_payloads) == 1
    payload = captured_payloads[0]
    assert payload["text"] == "اسمت چیه؟ *فقط نام کوچک* رو بنویس & _بفرست_ 👇"
    assert "parse_mode" not in payload
