"""Atomic order mutations and event-wide entry-fee changes."""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models import AuditLog, EventCharge
from app.repositories import events as events_repo
from app.repositories import finance as finance_repo
from app.repositories import registrations as registrations_repo
from app.services.auth import Actor
from app.services.finance import (
    EffectResult,
    FinanceError,
    lock_registration_wallet,
    refund_excess,
    registration_finance,
    run_idempotent,
)


def _authorized(session: Session, event_id: int, actor: Actor) -> None:
    if (
        actor.role != "super_admin"
        and events_repo.event_secretary_id(session, event_id, actor.id) is None
    ):
        raise FinanceError("forbidden", 403)


def change_order(
    session: Session,
    *,
    registration_id: int,
    charge_id: int | None,
    description: str | None,
    amount: int | None,
    cancel: bool,
    actor: Actor,
    key: str,
) -> EffectResult:
    operation = "order.cancel" if cancel else ("order.update" if charge_id else "order.create")
    payload = {
        "registration_id": registration_id,
        "charge_id": charge_id,
        "description": description,
        "amount": amount,
        "cancel": cancel,
    }

    def effect(current: Session) -> EffectResult:
        event, registration, wallet = lock_registration_wallet(current, registration_id)
        _authorized(current, event.id, actor)
        if event.is_cancelled:
            raise FinanceError("event_cancelled")
        if registration.status != "active":
            raise FinanceError("registration_cancelled")
        if charge_id is None and registration.attendance in {"pending", "absent_kept"}:
            raise FinanceError("order_attendance_not_allowed")
        charge = None
        if charge_id is not None:
            charge = finance_repo.charge_for_update(current, charge_id, registration_id)
            if charge is None or charge.type != "order":
                raise FinanceError("order_not_found", 404)
            if charge.is_cancelled:
                raise FinanceError("order_cancelled")
        before = (
            None
            if charge is None
            else {"description": charge.description, "amount": charge.amount, "is_cancelled": False}
        )
        if cancel:
            charge.is_cancelled = True
            charge.cancelled_at = datetime.now(UTC)
            charge.cancel_reason = "order_cancelled"
        elif charge is None:
            charge = EventCharge(
                registration_id=registration_id,
                type="order",
                description=description,
                amount=amount,
                created_by=actor.id,
            )
            finance_repo.add(current, charge)
        else:
            charge.description = description
            charge.amount = amount
        finance_repo.flush(current)
        refunds = refund_excess(
            current,
            registration_id=registration_id,
            wallet=wallet,
            actor_id=actor.id,
            key=key,
            reason=operation,
        )
        state = registration_finance(current, registration_id)
        finance_repo.add(
            current,
            AuditLog(
                actor_type="user",
                actor_id=actor.id,
                action=operation,
                entity_type="event_charge",
                entity_id=charge.id,
                before_json=before,
                after_json={
                    "description": charge.description,
                    "amount": charge.amount,
                    "is_cancelled": charge.is_cancelled,
                    "debt": state.debt,
                },
                metadata_json={
                    "idempotency_key": key,
                    "registration_id": registration_id,
                    "refunds": refunds,
                },
            ),
        )
        return EffectResult(
            200,
            {
                "id": charge.id,
                "registration_id": registration_id,
                "description": charge.description,
                "amount": charge.amount,
                "is_cancelled": charge.is_cancelled,
                "refunds": refunds,
                "debt": state.debt,
                "wallet_balance": wallet.balance,
            },
            "event_charge",
            charge.id,
        )

    return run_idempotent(
        session,
        actor_type="user",
        actor_id=actor.id,
        operation=operation,
        key=key,
        payload=payload,
        effect=effect,
    )


def change_entry_fee(
    session: Session,
    *,
    event_id: int,
    amount: int,
    actor: Actor,
    key: str,
) -> EffectResult:
    if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
        raise FinanceError("invalid_amount", 422)

    def effect(current: Session) -> EffectResult:
        event = events_repo.event_for_update(current, event_id)
        if event is None:
            raise FinanceError("event_not_found", 404)
        _authorized(current, event_id, actor)
        if event.is_cancelled:
            raise FinanceError("event_cancelled")
        old = event.entry_fee
        if old == amount:
            return EffectResult(
                200,
                {
                    "event_id": event_id,
                    "entry_fee": amount,
                    "changed": False,
                    "registrations": 0,
                    "refunds": 0,
                },
                "event",
                event_id,
            )
        registrations = registrations_repo.active_for_attendance(current, event_id)
        wallets = (
            finance_repo.wallets_for_guests(current, [row.guest_id for row in registrations])
            if registrations
            else []
        )
        by_guest = {wallet.guest_id: wallet for wallet in wallets}
        created, cancelled, updated, refund_total = [], [], [], 0
        for registration in registrations:
            entries = finance_repo.active_entry_charges(current, registration.id)
            if len(entries) > 1:
                raise FinanceError("finance_invariant_broken")
            entry = entries[0] if entries else None
            if amount == 0 and entry:
                entry.is_cancelled = True
                entry.cancelled_at = datetime.now(UTC)
                entry.cancel_reason = "entry_fee_zero"
                cancelled.append(entry.id)
            elif amount > 0 and entry:
                entry.amount = amount
                updated.append(entry.id)
            elif amount > 0:
                entry = EventCharge(
                    registration_id=registration.id,
                    type="entry",
                    description="ورودی رویداد",
                    amount=amount,
                    created_by=actor.id,
                )
                finance_repo.add(current, entry)
                finance_repo.flush(current)
                created.append(entry.id)
            finance_repo.flush(current)
            refunds = refund_excess(
                current,
                registration_id=registration.id,
                wallet=by_guest[registration.guest_id],
                actor_id=actor.id,
                key=key,
                reason="entry_fee.change",
            )
            refund_total += sum(row["amount"] for row in refunds)
            registration_finance(current, registration.id)
        event.entry_fee = amount
        finance_repo.add(
            current,
            AuditLog(
                actor_type="user",
                actor_id=actor.id,
                action="event.entry_fee_changed",
                entity_type="event",
                entity_id=event_id,
                before_json={"entry_fee": old},
                after_json={"entry_fee": amount},
                metadata_json={
                    "idempotency_key": key,
                    "created_charge_ids": created,
                    "cancelled_charge_ids": cancelled,
                    "updated_charge_ids": updated,
                    "refunded_total": refund_total,
                },
            ),
        )
        return EffectResult(
            200,
            {
                "event_id": event_id,
                "entry_fee": amount,
                "changed": True,
                "registrations": len(registrations),
                "refunds": refund_total,
            },
            "event",
            event_id,
        )

    return run_idempotent(
        session,
        actor_type="user",
        actor_id=actor.id,
        operation="event.entry_fee.change",
        key=key,
        payload={"event_id": event_id, "amount": amount},
        effect=effect,
    )


def authorize_event(session: Session, event_id: int, actor: Actor) -> None:
    from fastapi import HTTPException

    if events_repo.get_event(session, event_id) is None:
        raise HTTPException(status_code=404, detail="event_not_found")
    if (
        actor.role != "super_admin"
        and events_repo.event_secretary_id(session, event_id, actor.id) is None
    ):
        raise HTTPException(status_code=403, detail="forbidden")


def authorize_registration_event(session: Session, registration_id: int, actor: Actor) -> None:
    from fastapi import HTTPException

    event_id = registrations_repo.registration_event_id(session, registration_id)
    if event_id is None:
        raise HTTPException(status_code=404, detail="registration_not_found")
    authorize_event(session, event_id, actor)


def list_charges(session: Session, registration_id: int) -> list[dict]:
    rows = finance_repo.registration_charges(session, registration_id)
    return [
        {
            "id": row.id,
            "type": row.type,
            "description": row.description,
            "amount": row.amount,
            "is_cancelled": row.is_cancelled,
        }
        for row in rows
    ]
