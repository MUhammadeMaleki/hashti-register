import json

import httpx
import pytest
from pydantic import SecretStr

from app.bot.clients.base import (
    BotDeliveryError,
    BotFileTooLargeError,
    parse_bot_api_update,
)
from app.bot.clients.telegram import TelegramBotClient, validate_http_proxy_url
from app.bot.dispatcher import build_enabled_clients, close_clients
from app.core.config import Settings

FAKE_TOKEN = "999999:SUPER_SECRET_TEST_TOKEN_VALUE"


def test_normalize_update_handles_messages_contacts_media_callbacks_and_unsupported():
    text_update = parse_bot_api_update(
        "telegram",
        {
            "update_id": 101,
            "message": {
                "message_id": 55,
                "from": {"id": 7001},
                "chat": {"id": 8001, "type": "private"},
                "text": "/start abc",
            },
        },
    )
    assert text_update.platform == "telegram"
    assert text_update.update_id == 101
    assert text_update.kind == "message"
    assert text_update.chat_type == "private"
    assert text_update.chat_id == 8001
    assert text_update.from_user_id == 7001
    assert text_update.message_id == 55
    assert text_update.text == "/start abc"

    contact_update = parse_bot_api_update(
        "bale",
        {
            "update_id": 102,
            "message": {
                "message_id": 56,
                "from": {"id": 7002},
                "chat": {"id": 8002, "type": "private"},
                "contact": {
                    "phone_number": "989121234567",
                    "user_id": 7002,
                    "first_name": "سارا",
                },
            },
        },
    )
    assert contact_update.contact is not None
    assert contact_update.contact.phone_number == "989121234567"
    assert contact_update.contact.user_id == 7002
    assert contact_update.contact.first_name == "سارا"

    photo_update = parse_bot_api_update(
        "telegram",
        {
            "update_id": 103,
            "message": {
                "message_id": 57,
                "from": {"id": 7003},
                "chat": {"id": 8003, "type": "private"},
                "caption": "رسید واریزی",
                "photo": [
                    {"file_id": "small_id", "file_size": 1024},
                    {"file_id": "large_id", "file_size": 90000},
                ],
            },
        },
    )
    assert photo_update.text == "رسید واریزی"
    assert photo_update.attachment is not None
    assert photo_update.attachment.kind == "photo"
    assert photo_update.attachment.file_id == "large_id"
    assert photo_update.attachment.file_size == 90000

    doc_update = parse_bot_api_update(
        "telegram",
        {
            "update_id": 104,
            "message": {
                "message_id": 58,
                "from": {"id": 7004},
                "chat": {"id": 8004, "type": "supergroup"},
                "document": {
                    "file_id": "doc_1",
                    "file_size": 2048,
                    "file_name": "receipt.heic",
                    "mime_type": "application/octet-stream",
                },
            },
        },
    )
    assert doc_update.chat_type == "supergroup"
    assert doc_update.attachment is not None
    assert doc_update.attachment.kind == "document"
    assert doc_update.attachment.file_name == "receipt.heic"
    assert doc_update.attachment.mime_type == "application/octet-stream"

    callback_update = parse_bot_api_update(
        "telegram",
        {
            "update_id": 105,
            "callback_query": {
                "id": "cbq-1",
                "from": {"id": 7005},
                "data": "pr:ok:42",
                "message": {
                    "message_id": 99,
                    "chat": {"id": 8005, "type": "private"},
                },
            },
        },
    )
    assert callback_update.kind == "callback_query"
    assert callback_update.callback_query_id == "cbq-1"
    assert callback_update.callback_data == "pr:ok:42"
    assert callback_update.chat_type == "private"
    assert callback_update.chat_id == 8005
    assert callback_update.message_id == 99

    channel_update = parse_bot_api_update(
        "telegram",
        {
            "update_id": 106,
            "channel_post": {"chat": {"id": -1001, "type": "channel"}, "text": "post"},
        },
    )
    assert channel_update.kind == "unsupported"
    assert channel_update.chat_type == "channel"

    with pytest.raises(ValueError):
        parse_bot_api_update("telegram", "not-a-dict")
    with pytest.raises(ValueError):
        parse_bot_api_update("telegram", {"message": {}})
    with pytest.raises(ValueError):
        parse_bot_api_update("telegram", {"update_id": True})


def test_telegram_client_send_edit_clear_answer_poll_and_delete_webhook_over_fake_http():
    recorded: list[tuple[str, str, dict | None, bytes, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body_json = None
        if request.headers.get("content-type", "").startswith("application/json"):
            body_json = json.loads(request.content.decode("utf-8"))
        recorded.append(
            (
                request.method,
                request.url.path,
                body_json,
                request.content,
                dict(request.extensions.get("timeout", {})),
            )
        )
        if request.url.path.endswith("/sendMessage"):
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 701}})
        if request.url.path.endswith("/sendPhoto"):
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 702}})
        if request.url.path.endswith("/getUpdates"):
            return httpx.Response(
                200,
                json={"ok": True, "result": [{"update_id": 201, "message": {"text": "hi"}}]},
            )
        return httpx.Response(200, json={"ok": True, "result": True})

    with TelegramBotClient(token=FAKE_TOKEN, transport=httpx.MockTransport(handler)) as client:
        markup = {"inline_keyboard": [[{"text": "OK", "callback_data": "ok:1"}]]}
        assert client.send_message(1001, "سلام", reply_markup=markup) == 701
        assert (
            client.send_photo(1001, b"\xff\xd8\xffdemo", caption="رسید", reply_markup=markup)
            == 702
        )
        client.edit_message_text(1001, 701, "ویرایش شد", reply_markup=markup)
        client.clear_reply_markup(1001, 702)
        client.answer_callback_query("cb-1", text="انجام شد", show_alert=True)
        assert client.delete_webhook(drop_pending_updates=False) is True
        updates = client.get_updates(offset=200, timeout=30)
        assert len(updates) == 1 and updates[0]["update_id"] == 201

    methods_called = [item[1].rsplit("/", 1)[-1] for item in recorded]
    assert methods_called == [
        "sendMessage",
        "sendPhoto",
        "editMessageText",
        "editMessageReplyMarkup",
        "answerCallbackQuery",
        "deleteWebhook",
        "getUpdates",
    ]
    # sendMessage JSON payload
    assert recorded[0][2] == {"chat_id": 1001, "text": "سلام", "reply_markup": markup}
    # sendPhoto multipart body contains filename, bytes, and caption
    assert b"receipt.jpg" in recorded[1][3] and b"\xff\xd8\xffdemo" in recorded[1][3]
    # clear_reply_markup sends empty inline_keyboard
    assert recorded[3][2] == {
        "chat_id": 1001,
        "message_id": 702,
        "reply_markup": {"inline_keyboard": []},
    }
    # getUpdates carries offset, timeout=30, allowed_updates, and read timeout = 40s
    assert recorded[6][2] == {
        "offset": 200,
        "timeout": 30,
        "allowed_updates": ["message", "callback_query"],
    }
    assert recorded[6][4]["read"] == 40.0


def test_telegram_client_download_file_streaming_and_size_limits():
    download_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal download_calls
        if request.url.path.endswith("/getFile"):
            file_id = json.loads(request.content.decode())["file_id"]
            if file_id == "ok-file":
                return httpx.Response(
                    200,
                    json={"ok": True, "result": {"file_path": "photos/r.jpg", "file_size": 10}},
                )
            if file_id == "meta-huge":
                return httpx.Response(
                    200,
                    json={
                        "ok": True,
                        "result": {"file_path": "photos/big.jpg", "file_size": 6_000_000},
                    },
                )
            if file_id == "stream-huge":
                return httpx.Response(
                    200,
                    json={"ok": True, "result": {"file_path": "photos/stream.bin"}},
                )
        download_calls += 1
        if request.url.path.endswith("/photos/r.jpg"):
            return httpx.Response(200, content=b"0123456789")
        if request.url.path.endswith("/photos/stream.bin"):
            return httpx.Response(200, content=b"A" * 2048)
        return httpx.Response(404)

    with TelegramBotClient(token=FAKE_TOKEN, transport=httpx.MockTransport(handler)) as client:
        data, path = client.download_file("ok-file", max_bytes=1024)
        assert data == b"0123456789"
        assert path == "photos/r.jpg"
        assert download_calls == 1

        # Pre-check rejects without making a download HTTP request.
        with pytest.raises(BotFileTooLargeError):
            client.download_file("meta-huge", max_bytes=5 * 1024 * 1024)
        assert download_calls == 1

        # Streaming hard cap aborts when body exceeds max_bytes.
        with pytest.raises(BotFileTooLargeError):
            client.download_file("stream-huge", max_bytes=1024)
        assert download_calls == 2


def test_telegram_client_error_classification_secret_scrubbing_and_http_proxy():
    def error_handler(request: httpx.Request) -> httpx.Response:
        text = json.loads(request.content.decode())["text"]
        if text == "403":
            return httpx.Response(
                403, json={"ok": False, "error_code": 403, "description": "Forbidden: blocked"}
            )
        if text == "400":
            return httpx.Response(
                400, json={"ok": False, "error_code": 400, "description": "Bad Request: chat"}
            )
        if text == "429":
            return httpx.Response(
                429,
                json={
                    "ok": False,
                    "error_code": 429,
                    "description": "Too Many Requests",
                    "parameters": {"retry_after": 12},
                },
            )
        if text == "502":
            return httpx.Response(502, text="Bad Gateway")
        raise httpx.ReadTimeout(f"timed out requesting {request.url}", request=request)

    with TelegramBotClient(
        token=FAKE_TOKEN, transport=httpx.MockTransport(error_handler)
    ) as client:
        with pytest.raises(BotDeliveryError) as e403:
            client.send_message(1, "403")
        assert e403.value.permanent is True and e403.value.status_code == 403

        with pytest.raises(BotDeliveryError) as e400:
            client.send_message(1, "400")
        assert e400.value.permanent is True and e400.value.status_code == 400

        with pytest.raises(BotDeliveryError) as e429:
            client.send_message(1, "429")
        assert (
            e429.value.permanent is False
            and e429.value.status_code == 429
            and e429.value.retry_after_seconds == 12
        )

        with pytest.raises(BotDeliveryError) as e502:
            client.send_message(1, "502")
        assert e502.value.permanent is False and e502.value.status_code == 502

        with pytest.raises(BotDeliveryError) as timeout_err:
            client.send_message(1, "timeout")
        assert timeout_err.value.permanent is False
        assert FAKE_TOKEN not in timeout_err.value.message
        assert "[REDACTED]" in timeout_err.value.message

    # Proxy validation: HTTP(S) allowed, SOCKS rejected.
    assert validate_http_proxy_url("http://127.0.0.1:8080") == "http://127.0.0.1:8080"
    assert validate_http_proxy_url("https://proxy.example:8443") == "https://proxy.example:8443"
    assert validate_http_proxy_url("  ") is None
    with pytest.raises(ValueError, match="http:// or https://"):
        validate_http_proxy_url("socks5://127.0.0.1:1080")
    with pytest.raises(ValueError, match="http:// or https://"):
        TelegramBotClient(token=FAKE_TOKEN, proxy_url="socks5h://127.0.0.1:1080")

    # Settings factory builds and closes Telegram client cleanly with HTTP proxy.
    base_settings = Settings(
        _env_file=None,
        database_url=SecretStr("postgresql+psycopg://u:p@127.0.0.1:55432/hashti_dev"),
        telegram_bot_enabled=False,
        bale_bot_enabled=False,
    )
    assert build_enabled_clients(base_settings) == {}

    enabled_settings = Settings(
        _env_file=None,
        database_url=SecretStr("postgresql+psycopg://u:p@127.0.0.1:55432/hashti_dev"),
        telegram_bot_enabled=True,
        bale_bot_enabled=False,
        telegram_bot_token=SecretStr(FAKE_TOKEN),
        telegram_bot_username="hashti_bot",
        telegram_proxy_url=SecretStr("http://127.0.0.1:8080"),
    )
    clients = build_enabled_clients(enabled_settings)
    try:
        assert list(clients.keys()) == ["telegram"]
        tg = clients["telegram"]
        assert isinstance(tg, TelegramBotClient)
        assert tg.proxy_url == "http://127.0.0.1:8080"
    finally:
        close_clients(clients)
