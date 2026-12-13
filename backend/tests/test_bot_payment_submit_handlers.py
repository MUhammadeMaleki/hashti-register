from io import BytesIO

import pytest
from PIL import Image
from pillow_heif import register_heif_opener
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from test_bot_registration_handlers import FlowRunner, RecordingPlatformClient, _find_cb
from test_bot_start_link_handlers import cb_update, inline_callbacks
from test_management import management_environment  # noqa: F401

from app.bot import Platform
from app.bot.clients.base import (
    BotDeliveryError,
    BotFileTooLargeError,
    FileAttachment,
)
from app.bot.fsm import BotState
from app.bot.media import BotMediaError, detect_receipt_mime, download_and_validate_receipt
from app.bot.messages import ERROR_MESSAGES
from app.bot.router import UpdateResult, process_update
from app.core.database import build_session_factory
from app.models import (
    AuditLog,
    BotConversation,
    BotLink,
    BotOutbox,
    Event,
    Guest,
    GuestAccount,
    PaymentSubmission,
    Registration,
    Setting,
    User,
    Wallet,
)
from app.services import payments as payments_service

register_heif_opener()


def _make_image_bytes(fmt: str, size: tuple[int, int] = (24, 24)) -> bytes:
    buf = BytesIO()
    img = Image.new("RGB", size, color=(30, 120, 200))
    img.save(buf, format=fmt)
    return buf.getvalue()


class MediaPlatformClient(RecordingPlatformClient):
    def __init__(self, platform: Platform):
        super().__init__(platform)
        self.files: dict[str, bytes | Exception] = {}
        self.download_calls: list[str] = []

    def download_file(self, file_id: str, *, max_bytes: int = 5 * 1024 * 1024):
        self.download_calls.append(file_id)
        entry = self.files.get(file_id)
        if isinstance(entry, Exception):
            raise entry
        if entry is None:
            raise BotDeliveryError("file_not_found", permanent=True, status_code=404)
        if len(entry) > max_bytes:
            raise BotFileTooLargeError("file_too_large")
        # Intentionally return application/octet-stream like Bale/Telegram file endpoints!
        return entry, "application/octet-stream"


def doc_update(
    uid: int,
    user_id: int,
    file_id: str,
    *,
    file_size: int | None = None,
    caption: str | None = None,
    mime_type: str = "application/octet-stream",
) -> dict:
    doc: dict = {"file_id": file_id, "file_name": "receipt.bin", "mime_type": mime_type}
    if file_size is not None:
        doc["file_size"] = file_size
    message: dict = {
        "message_id": uid,
        "from": {"id": user_id},
        "chat": {"id": user_id, "type": "private"},
        "document": doc,
    }
    if caption is not None:
        message["caption"] = caption
    return {"update_id": uid, "message": message}


def test_media_magic_bytes_size_formats_and_bomb_rejection(monkeypatch):
    client = MediaPlatformClient("bale")

    jpeg_bytes = _make_image_bytes("JPEG")
    png_bytes = _make_image_bytes("PNG")
    webp_bytes = _make_image_bytes("WEBP")
    heif_bytes = _make_image_bytes("HEIF")

    assert detect_receipt_mime(jpeg_bytes) == "image/jpeg"
    assert detect_receipt_mime(png_bytes) == "image/png"
    assert detect_receipt_mime(webp_bytes) == "image/webp"
    assert detect_receipt_mime(heif_bytes) == "image/heic"

    for key, payload, expected_mime in (
        ("f_jpg", jpeg_bytes, "image/jpeg"),
        ("f_png", png_bytes, "image/png"),
        ("f_webp", webp_bytes, "image/webp"),
        ("f_heic", heif_bytes, "image/heic"),
    ):
        client.files[key] = payload
        raw, mime = download_and_validate_receipt(
            client, FileAttachment(file_id=key, kind="document", file_size=len(payload))
        )
        assert raw == payload
        assert mime == expected_mime

    # 1) Pre-download file_size > 5MB rejected WITHOUT calling download_file.
    before_calls = len(client.download_calls)
    with pytest.raises(BotMediaError) as exc_size:
        download_and_validate_receipt(
            client,
            FileAttachment(file_id="too_big", kind="document", file_size=5 * 1024 * 1024 + 1),
        )
    assert exc_size.value.code == "invalid_receipt_size"
    assert len(client.download_calls) == before_calls

    # 2) Streaming BotFileTooLargeError mapped to invalid_receipt_size.
    client.files["stream_big"] = BotFileTooLargeError("exceeded")
    with pytest.raises(BotMediaError) as exc_stream:
        download_and_validate_receipt(
            client, FileAttachment(file_id="stream_big", kind="document", file_size=None)
        )
    assert exc_stream.value.code == "invalid_receipt_size"

    # 3) PDF / spoofed bytes and corrupt JPEG rejected with invalid_receipt_image.
    client.files["pdf"] = b"%PDF-1.7 fake document"
    with pytest.raises(BotMediaError) as exc_pdf:
        download_and_validate_receipt(client, FileAttachment(file_id="pdf", kind="document"))
    assert exc_pdf.value.code == "invalid_receipt_image"

    client.files["corrupt_jpg"] = b"\xff\xd8\xff\xe0not-a-valid-jpeg"
    with pytest.raises(BotMediaError) as exc_corrupt:
        download_and_validate_receipt(
            client, FileAttachment(file_id="corrupt_jpg", kind="photo")
        )
    assert exc_corrupt.value.code == "invalid_receipt_image"

    # 4) Pixel bomb rejected via MAX_RECEIPT_PIXELS check.
    monkeypatch.setattr(payments_service, "MAX_RECEIPT_PIXELS", 100)
    with pytest.raises(BotMediaError) as exc_bomb:
        download_and_validate_receipt(client, FileAttachment(file_id="f_png", kind="photo"))
    assert exc_bomb.value.code == "invalid_receipt_image"

    # 5) Transient delivery error propagates (for router retry).
    client.files["temp_err"] = BotDeliveryError("timeout", permanent=False)
    with pytest.raises(BotDeliveryError) as exc_temp:
        download_and_validate_receipt(client, FileAttachment(file_id="temp_err", kind="photo"))
    assert exc_temp.value.permanent is False


def test_payment_submit_end_to_end_image_private_storage_no_web_account_and_outbox(
    management_environment,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    monkeypatch.setattr(payments_service, "RECEIPT_DIR", tmp_path)

    client = MediaPlatformClient("telegram")
    chat_id = 6100
    bot = FlowRunner(factory, client, chat_id=chat_id, start_uid=1)

    # 1) Unlinked user cannot submit payment.
    assert bot.cb("py:start") == UpdateResult.PROCESSED
    assert "شمارهٔ خودت رو با دکمهٔ پایین بفرست" in client.messages[-1]["text"]

    # 2) Seed linked guest WITHOUT GuestAccount, settings, staff link, and 3 events.
    with factory() as session, session.begin():
        admin = User(
            username="admin_pay",
            password_hash="x",
            full_name="مدیر مالی",
            role="super_admin",
            is_active=True,
        )
        guest = Guest(first_name="نیما", last_name="رضایی", phone="09126100100")
        session.add_all(
            [
                admin,
                guest,
                Setting(key="card_number", value="6037-9911-2222-3333"),
                Setting(key="account_holder", value="مجموعه فرهنگی هشتی"),
            ]
        )
        session.flush()
        session.add(Wallet(guest_id=guest.id, balance=0))
        guest_link = BotLink(
            platform="telegram",
            platform_user_id=chat_id,
            platform_chat_id=chat_id,
            actor_type="guest",
            guest_id=guest.id,
            linked_via="share_contact",
        )
        staff_link = BotLink(
            platform="telegram",
            platform_user_id=99610,
            platform_chat_id=99610,
            actor_type="user",
            user_id=admin.id,
            linked_via="web_token",
        )
        closed_active_ev = Event(
            event_number=401,
            title="هشتی بسته ولی فعال",
            registration_status="closed",
            is_cancelled=False,
        )
        cancelled_ev = Event(
            event_number=402,
            title="هشتی لغوشده",
            registration_status="open",
            is_cancelled=True,
        )
        cancelled_reg_ev = Event(
            event_number=403,
            title="هشتی ثبت‌نام لغو",
            registration_status="open",
            is_cancelled=False,
        )
        session.add_all([guest_link, staff_link, closed_active_ev, cancelled_ev, cancelled_reg_ev])
        session.flush()
        session.add_all(
            [
                Registration(
                    event_id=closed_active_ev.id,
                    guest_id=guest.id,
                    status="active",
                    source="telegram",
                ),
                Registration(
                    event_id=cancelled_ev.id,
                    guest_id=guest.id,
                    status="active",
                    source="telegram",
                ),
                Registration(
                    event_id=cancelled_reg_ev.id,
                    guest_id=guest.id,
                    status="cancelled",
                    source="telegram",
                ),
            ]
        )
        event_id = closed_active_ev.id
        cancelled_event_id = cancelled_ev.id
        cancelled_reg_event_id = cancelled_reg_ev.id
        guest_id = guest.id
        guest_link_id = guest_link.id

    # 3) Start payment -> ONLY closed_active_ev is offered (non-cancelled + active reg).
    assert bot.cb("py:start") == UpdateResult.PROCESSED
    event_cbs = inline_callbacks(client.messages[-1])
    assert f"py:ev:{event_id}" in event_cbs
    assert f"py:ev:{cancelled_event_id}" not in event_cbs
    assert f"py:ev:{cancelled_reg_event_id}" not in event_cbs

    # 4) Select event -> displays card number & account holder from Settings.
    assert bot.cb(f"py:ev:{event_id}") == UpdateResult.PROCESSED
    card_msg = client.messages[-1]["text"]
    assert "<code>6037-9911-2222-3333</code>" in card_msg
    assert client.messages[-1]["parse_mode"] == "HTML"
    assert "مجموعه فرهنگی هشتی" in card_msg

    # 5) Invalid amounts rejected; Persian comma-separated amount accepted.
    bot.msg("0")
    assert ERROR_MESSAGES["invalid_amount"] in client.messages[-1]["text"]
    bot.msg("پانصد هزار")
    assert ERROR_MESSAGES["invalid_amount"] in client.messages[-1]["text"]
    bot.msg("۲۵۰٬۰۰۰")
    assert "تصویر رسید" in client.messages[-1]["text"]

    # 6) Invalid PDF attachment rejected immediately without leaving PAY_EVIDENCE.
    client.files["bad_pdf"] = b"%PDF-1.4 invalid"
    process_update(
        factory,
        platform="telegram",
        raw_update=doc_update(bot._next(), chat_id, "bad_pdf", file_size=20),
        client=client,
    )
    assert ERROR_MESSAGES["invalid_receipt_image"] in client.messages[-1]["text"]

    # 7) Valid PNG with octet-stream MIME + caption tracking code succeeds.
    png_bytes = _make_image_bytes("PNG", (40, 30))
    client.files["ok_png"] = png_bytes
    process_update(
        factory,
        platform="telegram",
        raw_update=doc_update(
            bot._next(), chat_id, "ok_png", file_size=len(png_bytes), caption="TRK-991"
        ),
        client=client,
    )
    confirm_msg = client.messages[-1]
    assert "۲۵۰٬۰۰۰ تومان" in confirm_msg["text"]
    assert "TRK-991" in confirm_msg["text"]
    ok_cb = _find_cb(confirm_msg, "py:ok:")

    # 8) Confirm submit.
    assert bot.cb(ok_cb) == UpdateResult.PROCESSED
    assert "رسیدت ثبت شد" in client.messages[-1]["text"]

    # Verify DB & private files.
    with factory() as session:
        rows = session.scalars(select(PaymentSubmission)).all()
        assert len(rows) == 1
        payment = rows[0]
        assert payment.guest_id == guest_id
        assert payment.event_id == event_id
        assert payment.amount == 250_000
        assert payment.tracking_code == "TRK-991"
        assert payment.status == "pending"
        assert payment.source == "telegram"
        assert payment.original_receipt_path is not None
        assert payment.display_receipt_path is not None

        orig_file = tmp_path / payment.original_receipt_path
        disp_file = tmp_path / payment.display_receipt_path
        assert orig_file.is_file()
        assert disp_file.is_file()
        assert orig_file.read_bytes() == png_bytes
        assert disp_file.read_bytes().startswith(b"\xff\xd8\xff")

        outboxes = session.scalars(
            select(BotOutbox).where(BotOutbox.event_type == "payment_submitted")
        ).all()
        assert len(outboxes) == 1
        assert outboxes[0].ref_entity_id == payment.id

        audit = session.scalar(select(AuditLog).where(AuditLog.action == "payment.submit"))
        assert audit is not None
        assert audit.actor_type == "bot_guest"
        assert audit.metadata_json == {
            "channel": "telegram",
            "bot_link_id": guest_link_id,
            "platform_user_id": chat_id,
        }
        assert session.scalar(select(func.count()).select_from(GuestAccount)) == 0

    # 9) Replay / double-click on same py:ok:{nonce} is rejected cleanly without downloading.
    downloads_before = len(client.download_calls)
    assert bot.cb(ok_cb) == UpdateResult.PROCESSED
    assert client.callbacks[-1]["text"] == ERROR_MESSAGES["stale_button"]
    assert len(client.download_calls) == downloads_before
    assert len(list(tmp_path.iterdir())) == 2


def test_payment_submit_tracking_only_cleanup_on_failure_retry_and_inactive_guest(
    management_environment,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    monkeypatch.setattr(payments_service, "RECEIPT_DIR", tmp_path)

    client = MediaPlatformClient("bale")
    chat_id = 7200
    bot = FlowRunner(factory, client, chat_id=chat_id, start_uid=200)

    with factory() as session, session.begin():
        admin = User(
            username="admin_bale_pay",
            password_hash="x",
            full_name="مدیر بله",
            role="super_admin",
            is_active=True,
        )
        guest = Guest(first_name="مریم", last_name="کریمی", phone="09127200200")
        ev = Event(event_number=501, title="هشتی بله", registration_status="open")
        session.add_all([admin, guest, ev])
        session.flush()
        session.add(Wallet(guest_id=guest.id, balance=0))
        account = GuestAccount(
            guest_id=guest.id, phone=guest.phone, password_hash="x", is_active=True
        )
        g_link = BotLink(
            platform="bale",
            platform_user_id=chat_id,
            platform_chat_id=chat_id,
            actor_type="guest",
            guest_id=guest.id,
            linked_via="web_token",
        )
        s_link = BotLink(
            platform="bale",
            platform_user_id=99720,
            platform_chat_id=99720,
            actor_type="user",
            user_id=admin.id,
            linked_via="web_token",
        )
        reg = Registration(event_id=ev.id, guest_id=guest.id, status="active", source="bale")
        session.add_all([account, g_link, s_link, reg])
        event_id = ev.id
        guest_id = guest.id

    # 1) Tracking-code-only submission on Bale works via /pay.
    assert bot.msg("/pay") == UpdateResult.PROCESSED
    assert bot.cb(f"py:receipt:{event_id}") == UpdateResult.PROCESSED
    assert bot.msg("100000") == UpdateResult.PROCESSED
    assert bot.msg("BALE-CODE-77") == UpdateResult.PROCESSED
    assert bot.cb(_find_cb(client.messages[-1], "py:ok:")) == UpdateResult.PROCESSED

    with factory() as session:
        rows = session.scalars(select(PaymentSubmission)).all()
        assert len(rows) == 1
        assert rows[0].source == "bale"
        assert rows[0].tracking_code == "BALE-CODE-77"
        assert rows[0].display_receipt_path is None

    # 2) Simulate DB failure AFTER writing files -> verify file Cleanup + safe idempotent Retry!
    jpeg_bytes = _make_image_bytes("JPEG", (32, 32))
    client.files["retry_jpg"] = jpeg_bytes
    assert bot.cb("py:start") == UpdateResult.PROCESSED
    assert bot.cb(f"py:ev:{event_id}") == UpdateResult.PROCESSED
    assert bot.msg("180000") == UpdateResult.PROCESSED
    process_update(
        factory,
        platform="bale",
        raw_update=doc_update(bot._next(), chat_id, "retry_jpg", file_size=len(jpeg_bytes)),
        client=client,
    )
    retry_cb = _find_cb(client.messages[-1], "py:ok:")

    real_queue = payments_service.queue_payment_submitted
    attempts = {"count": 0}

    def flaky_queue(*args, **kwargs):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise OperationalError("SELECT 1", {}, Exception("simulated_db_blip"))
        return real_queue(*args, **kwargs)

    monkeypatch.setattr(payments_service, "queue_payment_submitted", flaky_queue)

    retry_update_id = bot._next()
    first_try = process_update(
        factory,
        platform="bale",
        raw_update=cb_update(retry_update_id, chat_id, retry_cb),
        client=client,
    )
    assert first_try == UpdateResult.TRANSIENT_ERROR
    # Crucial: ZERO orphan files left on disk after rollback!
    assert list(tmp_path.iterdir()) == []
    # FSM preserved PAY_CONFIRM so retry succeeds with exact same nonce & Idempotency-Key.
    with factory() as session:
        conv = session.scalar(
            select(BotConversation).where(
                BotConversation.platform == "bale", BotConversation.chat_id == chat_id
            )
        )
        assert conv is not None and conv.state == BotState.PAY_CONFIRM

    # Second try with same update_id succeeds and writes exactly 2 files (.original + .jpg).
    second_try = process_update(
        factory,
        platform="bale",
        raw_update=cb_update(retry_update_id, chat_id, retry_cb),
        client=client,
    )
    assert second_try == UpdateResult.PROCESSED
    assert len(list(tmp_path.iterdir())) == 2
    with factory() as session:
        rows = session.scalars(
            select(PaymentSubmission).where(PaymentSubmission.amount == 180_000)
        ).all()
        assert len(rows) == 1

    # 3) Deactivating guest account mid-flow blocks submission immediately.
    assert bot.cb("py:start") == UpdateResult.PROCESSED
    assert bot.cb(f"py:ev:{event_id}") == UpdateResult.PROCESSED
    assert bot.msg("50000") == UpdateResult.PROCESSED
    assert bot.msg("BLOCKED-CODE") == UpdateResult.PROCESSED
    blocked_cb = _find_cb(client.messages[-1], "py:ok:")

    with factory() as session, session.begin():
        acc = session.scalar(select(GuestAccount).where(GuestAccount.guest_id == guest_id))
        assert acc is not None
        acc.is_active = False

    assert bot.cb(blocked_cb) == UpdateResult.PROCESSED
    assert ERROR_MESSAGES["account_inactive"] in client.messages[-1]["text"]
    with factory() as session:
        assert (
            session.scalar(
                select(PaymentSubmission).where(PaymentSubmission.tracking_code == "BLOCKED-CODE")
            )
            is None
        )
