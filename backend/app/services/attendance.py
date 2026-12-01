"""Atomic attendance transitions and entry-charge/refund accounting."""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models import AuditLog, EventCharge
from app.repositories import events as events_repo
from app.repositories import finance as finance_repo
from app.services.auth import Actor
from app.services.finance import (
    EffectResult,
    FinanceError,
    lock_registration_wallet,
    refund_excess,
    registration_finance,
    run_idempotent,
)

ATTENDANCE = {"pending", "present", "absent_kept", "absent_forfeited"}


def change_attendance(
    session: Session,
    *,
    registration_id: int,
    target: str,
    actor: Actor,
    key: str,
) -> EffectResult:
    if target not in ATTENDANCE:
        raise FinanceError("invalid_attendance", 422)

    def effect(current: Session) -> EffectResult:
        event, registration, wallet = lock_registration_wallet(current, registration_id)
        if (
            actor.role != "super_admin"
            and events_repo.event_secretary_id(current, event.id, actor.id) is None
        ):
            raise FinanceError("forbidden", 403)
        if event.is_cancelled:
            raise FinanceError("event_cancelled")
        if registration.status != "active":
            raise FinanceError("registration_cancelled")
        before = registration.attendance
        if before == target:
            state = registration_finance(current, registration_id)
            return EffectResult(
                200,
                {
                    "registration_id": registration_id,
                    "attendance": target,
                    "changed": False,
                    "debt": state.debt,
                    "wallet_balance": wallet.balance,
                },
                "registration",
                registration_id,
            )
        if target == "pending":
            raise FinanceError("attendance_back_to_pending")
        charges = finance_repo.registration_charges(current, registration_id, lock=True)
        before_total = sum(charge.amount for charge in charges if not charge.is_cancelled)
        created_ids: list[int] = []
        cancelled_ids: list[int] = []
        now = datetime.now(UTC)
        if target == "absent_kept":
            to_cancel = [charge for charge in charges if not charge.is_cancelled]
        elif target == "absent_forfeited":
            to_cancel = [
                charge for charge in charges if not charge.is_cancelled and charge.type == "order"
            ]
        else:
            to_cancel = []
        for charge in to_cancel:
            charge.is_cancelled = True
            charge.cancelled_at = now
            charge.cancel_reason = "attendance_changed"
            cancelled_ids.append(charge.id)
        active_entry = any(charge.type == "entry" and not charge.is_cancelled for charge in charges)
        if target in {"present", "absent_forfeited"} and event.entry_fee > 0 and not active_entry:
            entry = EventCharge(
                registration_id=registration_id,
                type="entry",
                description="ورودی رویداد",
                amount=event.entry_fee,
                created_by=actor.id,
            )
            finance_repo.add(current, entry)
            finance_repo.flush(current)
            created_ids.append(entry.id)
        finance_repo.flush(current)
        refunds = refund_excess(
            current,
            registration_id=registration_id,
            wallet=wallet,
            actor_id=actor.id,
            key=key,
            reason="attendance_changed",
        )
        registration.attendance = target
        finance_repo.flush(current)
        state = registration_finance(current, registration_id)
        finance_repo.add(
            current,
            AuditLog(
                actor_type="user",
                actor_id=actor.id,
                action="registration.attendance_changed",
                entity_type="registration",
                entity_id=registration_id,
                before_json={
                    "status": registration.status,
                    "attendance": before,
                    "active_charge_total": before_total,
                },
                after_json={
                    "status": registration.status,
                    "attendance": target,
                    "active_charge_total": state.active_charges,
                    "active_settlements": state.active_settlements,
                    "debt": state.debt,
                },
                metadata_json={
                    "idempotency_key": key,
                    "created_charge_ids": created_ids,
                    "cancelled_charge_ids": cancelled_ids,
                    "refunds": refunds,
                    "refunded_total": sum(item["amount"] for item in refunds),
                },
            ),
        )
        return EffectResult(
            200,
            {
                "registration_id": registration_id,
                "attendance": target,
                "changed": True,
                "created_charge_ids": created_ids,
                "cancelled_charge_ids": cancelled_ids,
                "refunds": refunds,
                "debt": state.debt,
                "wallet_balance": wallet.balance,
            },
            "registration",
            registration_id,
        )

    return run_idempotent(
        session,
        actor_type="user",
        actor_id=actor.id,
        operation="attendance.change",
        key=key,
        payload={"registration_id": registration_id, "target": target},
        effect=effect,
    )


def list_event_registrations(session: Session, event_id: int, limit: int, offset: int) -> dict:
    from app.repositories import payments as payments_repo
    from app.repositories import registrations as registrations_repo

    total, rows = registrations_repo.event_registration_page(session, event_id, limit, offset)
    guest_ids = [guest.id for _, guest, _ in rows]
    payments_by_guest: dict[int, list[dict]] = {guest_id: [] for guest_id in guest_ids}
    if guest_ids:
        payments = payments_repo.event_guest_payments(session, event_id, guest_ids)
        for payment in payments:
            payments_by_guest[payment.guest_id].append(
                {
                    "id": payment.id,
                    "amount": payment.amount,
                    "status": payment.status,
                    "created_at": payment.created_at.isoformat(),
                }
            )
    items = []
    for registration, guest, wallet in rows:
        state = registration_finance(session, registration.id)
        items.append(
            {
                "id": registration.id,
                "guest_id": guest.id,
                "first_name": guest.first_name,
                "last_name": guest.last_name,
                "phone": guest.phone,
                "status": registration.status,
                "attendance": registration.attendance,
                "source": registration.source,
                "active_charge_total": state.active_charges,
                "active_settlements": state.active_settlements,
                "active_discounts": state.active_discounts,
                "debt": state.debt,
                "wallet_balance": wallet.balance,
                "event_payments": payments_by_guest[guest.id],
            }
        )
    return {"items": items, "total": total, "limit": limit, "offset": offset}
