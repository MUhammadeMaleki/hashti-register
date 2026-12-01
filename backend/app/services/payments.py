"""Guest receipt submission, image processing and ownership-checked projections."""

import hashlib
from io import BytesIO
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException, Request, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener
from sqlalchemy.orm import Session

from app.core.storage import uploads_root
from app.models import AuditLog, PaymentSubmission
from app.repositories import events as events_repo
from app.repositories import payments as payments_repo
from app.repositories import registrations as registrations_repo
from app.services.actor import GuestActorContext
from app.services.auth import Actor
from app.services.bot_notifications import queue_payment_submitted
from app.services.finance import EffectResult, FinanceError, run_idempotent

RECEIPT_DIR = uploads_root() / "receipts"
MAX_RECEIPT_BYTES = 5 * 1024 * 1024
MAX_RECEIPT_PIXELS = 20_000_000
RECEIPT_MIMES = {
    "image/jpeg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
    "image/heic": "HEIF",
    "image/heif": "HEIF",
}
register_heif_opener()


def _magic_format(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "WEBP"
    if (
        len(data) >= 12
        and data[4:8] == b"ftyp"
        and data[8:12]
        in {
            b"heic",
            b"heix",
            b"hevc",
            b"hevx",
            b"mif1",
            b"msf1",
        }
    ):
        return "HEIF"
    return None


def validate_and_prepare_image(data: bytes, content_type: str) -> tuple[bytes, bytes]:
    if content_type not in RECEIPT_MIMES:
        raise HTTPException(422, "invalid_receipt_type")
    if len(data) > MAX_RECEIPT_BYTES:
        raise HTTPException(422, "invalid_receipt_size")
    expected = RECEIPT_MIMES[content_type]
    if _magic_format(data) != expected:
        raise HTTPException(422, "invalid_receipt_image")
    try:
        with Image.open(BytesIO(data)) as source:
            if source.format != expected or source.width * source.height > MAX_RECEIPT_PIXELS:
                raise ValueError("invalid format or pixel count")
            source.load()
            image = ImageOps.exif_transpose(source).convert("RGB")
            preview = BytesIO()
            image.save(preview, format="JPEG", quality=88)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(422, "invalid_receipt_image") from None
    return data, preview.getvalue()


async def _prepare_image(upload: UploadFile | None) -> tuple[bytes | None, bytes | None]:
    if upload is None:
        return None, None
    if upload.content_type not in RECEIPT_MIMES:
        raise HTTPException(422, "invalid_receipt_type")
    data = await upload.read(MAX_RECEIPT_BYTES + 1)
    return validate_and_prepare_image(data, upload.content_type)


def _serialize(row: PaymentSubmission) -> dict:
    return {
        "id": row.id,
        "amount": row.amount,
        "tracking_code": row.tracking_code,
        "event_id": row.event_id,
        "status": row.status,
        "source": row.source,
        "reject_reason": row.reject_reason,
        "has_image": row.display_receipt_path is not None,
        "created_at": row.created_at.isoformat(),
    }


def admin_payment(session: Session, payment_id: int, actor: Actor) -> PaymentSubmission:
    row = payments_repo.get_payment(session, payment_id)
    if row is None or (
        actor.role != "super_admin"
        and (
            row.event_id is None
            or events_repo.event_secretary_id(session, row.event_id, actor.id) is None
        )
    ):
        raise HTTPException(404, "payment_not_found")
    return row


def admin_detail(session: Session, row: PaymentSubmission) -> dict:
    guest = payments_repo.payment_guest(session, row.guest_id)
    event = payments_repo.payment_event(session, row.event_id) if row.event_id is not None else None
    return {
        **_serialize(row),
        "guest_id": row.guest_id,
        "guest_name": f"{guest.first_name} {guest.last_name}",
        "event_title": event.title if event else None,
        "reviewed_by": row.reviewed_by,
        "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
    }


def _submit_prepared(
    session: Session,
    actor: GuestActorContext,
    *,
    event_id: int | None,
    amount: int,
    tracking_code: str | None,
    original: bytes | None,
    display: bytes | None,
    key: str,
    source: Literal["web", "telegram", "bale"] = "web",
) -> dict:
    code = tracking_code.strip() if tracking_code else None
    code = code or None
    if amount <= 0 or (code is not None and len(code) > 200):
        raise HTTPException(422, "invalid_amount_or_tracking_code")
    if code is None and original is None:
        raise HTTPException(422, "payment_evidence_required")
    token = uuid4().hex
    original_name = f"{token}.original" if original is not None else None
    display_name = f"{token}.jpg" if display is not None else None
    unique_key = hashlib.sha256(f"{actor.actor_id}:{key}".encode()).hexdigest()
    payload = {
        "event_id": event_id,
        "amount": amount,
        "tracking_code": code,
        "image_sha256": hashlib.sha256(original).hexdigest() if original else None,
    }
    written: list[Path] = []

    def effect(db: Session) -> EffectResult:
        event = None
        if event_id is not None:
            event = events_repo.event_for_update(db, event_id)
            if event is None:
                raise FinanceError("event_not_found", 404)
            if event.is_cancelled:
                raise FinanceError("event_cancelled")
            registration = registrations_repo.registration_by_event_guest(
                db, event_id, actor.owner_guest_id, lock=True
            )
            if registration is None or registration.status != "active":
                raise FinanceError("active_registration_required", 403)
        if original is not None and display is not None:
            RECEIPT_DIR.mkdir(parents=True, exist_ok=True)
            for name, content in ((original_name, original), (display_name, display)):
                path = RECEIPT_DIR / name
                written.append(path)
                path.write_bytes(content)
        row = PaymentSubmission(
            guest_id=actor.owner_guest_id,
            event_id=event_id,
            amount=amount,
            tracking_code=code,
            original_receipt_path=original_name,
            display_receipt_path=display_name,
            idempotency_key=unique_key,
            source=source,
        )
        payments_repo.add(db, row)
        payments_repo.flush(db)
        payments_repo.add(
            db,
            AuditLog(
                actor_type=actor.actor_type,
                actor_id=actor.actor_id,
                action="payment.submit",
                entity_type="payment_submission",
                entity_id=row.id,
                request_id=key,
                after_json={
                    "amount": amount,
                    "event_id": event_id,
                    "has_image": display is not None,
                },
                metadata_json=actor.audit_metadata(),
            ),
        )
        if event is not None:
            guest = payments_repo.payment_guest(db, actor.owner_guest_id)
            if guest is not None:
                queue_payment_submitted(db, payment=row, event=event, guest=guest)
        return EffectResult(201, _serialize(row), "payment_submission", row.id)

    session.rollback()
    try:
        result = run_idempotent(
            session,
            actor_type=actor.actor_type,
            actor_id=actor.actor_id,
            operation="payment.submit",
            key=key,
            payload=payload,
            effect=effect,
        )
    except Exception:
        for path in written:
            path.unlink(missing_ok=True)
        raise
    return result.body


def submit_from_bytes(
    session: Session,
    actor: GuestActorContext,
    *,
    event_id: int | None,
    amount: int,
    tracking_code: str | None,
    image_bytes: bytes | None,
    content_type: str | None,
    key: str,
    source: Literal["web", "telegram", "bale"] = "web",
) -> dict:
    original: bytes | None = None
    display: bytes | None = None
    if image_bytes is not None:
        if not content_type:
            raise HTTPException(422, "invalid_receipt_type")
        original, display = validate_and_prepare_image(image_bytes, content_type)
    return _submit_prepared(
        session,
        actor,
        event_id=event_id,
        amount=amount,
        tracking_code=tracking_code,
        original=original,
        display=display,
        key=key,
        source=source,
    )


async def submit(
    request: Request,
    session: Session,
    actor: GuestActorContext,
    *,
    event_id: int | None,
    amount: int,
    tracking_code: str | None,
    receipt: UploadFile | None,
    key: str,
    source: Literal["web", "telegram", "bale"] = "web",
) -> dict:
    form = await request.form()
    if "event_id" in form or "guest_id" in form:
        raise HTTPException(422, "invalid_payment_fields")
    original, display = await _prepare_image(receipt)
    return _submit_prepared(
        session,
        actor,
        event_id=event_id,
        amount=amount,
        tracking_code=tracking_code,
        original=original,
        display=display,
        key=key,
        source=source,
    )


def list_mine(session: Session, actor: GuestActorContext) -> list[dict]:
    rows = payments_repo.guest_payments(session, actor.owner_guest_id)
    return [_serialize(row) for row in rows]


def receipt_content(row: PaymentSubmission) -> bytes:
    name = row.display_receipt_path
    if not name or Path(name).name != name:
        raise HTTPException(404, "receipt_not_found")
    try:
        return (RECEIPT_DIR / name).read_bytes()
    except OSError:
        raise HTTPException(404, "receipt_not_found") from None


def admin_payments(
    session: Session, *, status: str | None, actor: Actor, limit: int, offset: int
) -> dict:
    total, rows = payments_repo.admin_payment_page(
        session,
        status=status,
        actor_id=actor.id,
        is_super_admin=actor.role == "super_admin",
        limit=limit,
        offset=offset,
    )
    return {
        "items": [admin_detail(session, row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }
