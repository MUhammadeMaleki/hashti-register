"""Explicit wallet settlement, linked refunds and manual adjustments."""

import hashlib

from sqlalchemy.orm import Session

from app.models import AuditLog, EventDiscount
from app.repositories import auth as auth_repo
from app.repositories import events as events_repo
from app.repositories import finance as finance_repo
from app.repositories import registrations as registrations_repo
from app.services.actor import GuestActorContext
from app.services.auth import Actor
from app.services.finance import (
    EffectResult,
    FinanceError,
    active_settlement,
    append_transaction,
    lock_registration_wallet,
    registration_finance,
    run_idempotent,
)

SettlementActor = Actor | GuestActorContext


def _actor_type(actor: SettlementActor) -> str:
    return actor.actor_type if isinstance(actor, GuestActorContext) else actor.type


def _actor_id(actor: SettlementActor) -> int:
    return actor.actor_id if isinstance(actor, GuestActorContext) else actor.id


def _ledger_key(operation: str, actor: SettlementActor, key: str) -> str:
    identity = f"{_actor_type(actor)}:{_actor_id(actor)}:{key}"
    return operation + ":" + hashlib.sha256(identity.encode()).hexdigest()


def authorize_registration(
    session: Session, registration_id: int, actor: SettlementActor
) -> int:
    registration = registrations_repo.get_registration(session, registration_id)
    if registration is None:
        raise FinanceError("registration_not_found", 404)
    if isinstance(actor, GuestActorContext):
        if actor.owner_guest_id != registration.guest_id:
            raise FinanceError("registration_not_found", 404)
    elif actor.type == "guest":
        account = auth_repo.guest_account_by_id(session, actor.id)
        if account is None or account.guest_id != registration.guest_id:
            raise FinanceError("registration_not_found", 404)
    elif (
        actor.role != "super_admin"
        and events_repo.event_secretary_id(session, registration.event_id, actor.id) is None
    ):
        raise FinanceError("forbidden", 403)
    return registration.event_id


def settlement_operations(session: Session, registration_id: int) -> list[dict]:
    """Project each recorded settlement attempt, including discount-only operations."""
    logs = finance_repo.settlement_audit_logs(session, registration_id)
    result = []
    for log in logs:
        metadata = log.metadata_json or {}
        transaction_id = metadata.get("transaction_id")
        discount_id = metadata.get("discount_id")
        transaction = (
            finance_repo.get_transaction(session, transaction_id) if transaction_id else None
        )
        discount = finance_repo.get_discount(session, discount_id) if discount_id else None
        if not transaction and not discount:
            continue
        if (
            transaction
            and (transaction.type != "settlement" or transaction.registration_id != registration_id)
        ) or (discount and (discount.registration_id != registration_id or discount.amount <= 0)):
            raise FinanceError("finance_invariant_broken")
        active_payment = active_settlement(session, transaction.id) if transaction else 0
        active_discount = 0
        if discount:
            active_discount = discount.amount + finance_repo.discount_reversal_total(
                session, discount.id
            )
            if active_discount < 0:
                raise FinanceError("finance_invariant_broken")
        result.append(
            {
                "id": log.id,
                "registration_id": registration_id,
                "amount": -transaction.amount if transaction else 0,
                "discount_amount": discount.amount if discount else 0,
                "active_amount": active_payment,
                "active_discount_amount": active_discount,
                "created_at": log.created_at,
            }
        )
    return result


def settle_registration_in_transaction(
    session: Session,
    *,
    registration_id: int,
    amount: int,
    actor: SettlementActor,
    key: str,
    discount_amount: int = 0,
    discount_reason: str = "",
) -> EffectResult:
    discount_reason = discount_reason.strip()
    if (
        isinstance(amount, bool)
        or not isinstance(amount, int)
        or amount < 0
        or isinstance(discount_amount, bool)
        or not isinstance(discount_amount, int)
        or discount_amount < 0
        or amount + discount_amount <= 0
    ):
        raise FinanceError("invalid_amount", 422)
    if discount_amount and (_actor_type(actor) != "user" or not discount_reason):
        raise FinanceError("invalid_discount", 422)

    event, registration, wallet = lock_registration_wallet(session, registration_id)
    authorize_registration(session, registration_id, actor)
    if event.is_cancelled or registration.status != "active":
        raise FinanceError("settlement_not_allowed")
    state = registration_finance(session, registration_id)
    if amount + discount_amount > state.debt:
        raise FinanceError("settlement_exceeds_debt")
    if amount > wallet.balance:
        raise FinanceError("insufficient_balance")
    discount = None
    if discount_amount:
        discount = EventDiscount(
            registration_id=registration_id,
            amount=discount_amount,
            reason=discount_reason,
            actor_id=_actor_id(actor),
            idempotency_key=_ledger_key("discount", actor, key),
        )
        finance_repo.add(session, discount)
        finance_repo.flush(session)
    transaction = None
    if amount:
        transaction = append_transaction(
            session,
            wallet=wallet,
            type="settlement",
            amount=-amount,
            registration_id=registration_id,
            actor_type=_actor_type(actor),
            actor_id=_actor_id(actor),
            key=_ledger_key("settlement", actor, key),
        )
    after = registration_finance(session, registration_id)
    finance_repo.add(
        session,
        AuditLog(
            actor_type=_actor_type(actor),
            actor_id=_actor_id(actor),
            action="registration.settled",
            entity_type="registration",
            entity_id=registration_id,
            before_json={"debt": state.debt, "wallet_balance": wallet.balance + amount},
            after_json={"debt": after.debt, "wallet_balance": wallet.balance},
            metadata_json={
                **(actor.audit_metadata() if isinstance(actor, GuestActorContext) else {}),
                "idempotency_key": key,
                "transaction_id": transaction.id if transaction else None,
                "discount_id": discount.id if discount else None,
                "amount": amount,
                "discount_amount": discount_amount,
                "discount_reason": discount_reason if discount else None,
            },
        ),
    )
    return EffectResult(
        200,
        {
            "transaction_id": transaction.id if transaction else None,
            "discount_id": discount.id if discount else None,
            "registration_id": registration_id,
            "amount": amount,
            "discount_amount": discount_amount,
            "debt": after.debt,
            "wallet_balance": wallet.balance,
        },
        "wallet_transaction" if transaction else "event_discount",
        transaction.id if transaction else discount.id,
    )


def settle_registration(
    session: Session,
    *,
    registration_id: int,
    amount: int,
    actor: SettlementActor,
    key: str,
    discount_amount: int = 0,
    discount_reason: str = "",
) -> EffectResult:
    discount_reason = discount_reason.strip()
    def effect(current: Session) -> EffectResult:
        return settle_registration_in_transaction(
            current, registration_id=registration_id, amount=amount, actor=actor, key=key,
            discount_amount=discount_amount, discount_reason=discount_reason,
        )

    payload = {"registration_id": registration_id, "amount": amount}
    if discount_amount:
        payload.update({"discount_amount": discount_amount, "discount_reason": discount_reason})
    return run_idempotent(
        session,
        actor_type=_actor_type(actor),
        actor_id=_actor_id(actor),
        operation="registration.settle",
        key=key,
        payload=payload,
        effect=effect,
    )


def cancel_settlement_operation(
    session: Session,
    *,
    operation_id: int,
    reason: str,
    actor: Actor,
    key: str,
) -> EffectResult:
    reason = reason.strip()
    if not reason:
        raise FinanceError("invalid_cancellation_reason", 422)

    def effect(current: Session) -> EffectResult:
        log = finance_repo.settlement_audit_log(current, operation_id)
        if log is None:
            raise FinanceError("settlement_operation_not_found", 404)
        event, registration, wallet = lock_registration_wallet(current, log.entity_id)
        authorize_registration(current, registration.id, actor)
        if event.is_cancelled or registration.status != "active":
            raise FinanceError("settlement_cancellation_not_allowed")
        metadata = log.metadata_json or {}
        transaction_id = metadata.get("transaction_id")
        discount_id = metadata.get("discount_id")
        transaction = (
            finance_repo.get_transaction(current, transaction_id, lock=True)
            if transaction_id
            else None
        )
        discount = (
            finance_repo.get_discount(current, discount_id, lock=True) if discount_id else None
        )
        if (
            (not transaction and not discount)
            or (
                transaction_id
                and (
                    transaction is None
                    or transaction.type != "settlement"
                    or transaction.registration_id != registration.id
                    or transaction.wallet_id != wallet.id
                )
            )
            or (
                discount_id
                and (
                    discount is None
                    or discount.amount <= 0
                    or discount.registration_id != registration.id
                )
            )
        ):
            raise FinanceError("invalid_settlement_operation")
        payment = active_settlement(current, transaction.id) if transaction else 0
        discount_amount = 0
        if discount:
            discount_amount = discount.amount + finance_repo.discount_reversal_total(
                current, discount.id
            )
            if discount_amount < 0:
                raise FinanceError("finance_invariant_broken")
        if not payment and not discount_amount:
            raise FinanceError("settlement_already_cancelled")
        before = registration_finance(current, registration.id)
        reversal = None
        if discount_amount:
            reversal = EventDiscount(
                registration_id=registration.id,
                original_discount_id=discount.id,
                amount=-discount_amount,
                reason=reason,
                actor_id=actor.id,
                idempotency_key=_ledger_key("discount-cancel", actor, key),
            )
            finance_repo.add(current, reversal)
            finance_repo.flush(current)
        refund = None
        if payment:
            refund = append_transaction(
                current,
                wallet=wallet,
                type="refund",
                amount=payment,
                registration_id=registration.id,
                original_transaction_id=transaction.id,
                actor_type="user",
                actor_id=actor.id,
                key=_ledger_key("settlement-cancel", actor, key),
                reason=reason,
            )
        after = registration_finance(current, registration.id)
        finance_repo.add(
            current,
            AuditLog(
                actor_type="user",
                actor_id=actor.id,
                action="registration.settlement_cancelled",
                entity_type="registration",
                entity_id=registration.id,
                before_json={"debt": before.debt, "wallet_balance": wallet.balance - payment},
                after_json={"debt": after.debt, "wallet_balance": wallet.balance},
                metadata_json={
                    "idempotency_key": key,
                    "operation_id": operation_id,
                    "settlement_id": transaction_id,
                    "discount_id": discount_id,
                    "refund_id": refund.id if refund else None,
                    "discount_reversal_id": reversal.id if reversal else None,
                    "amount": payment,
                    "discount_amount": discount_amount,
                    "reason": reason,
                },
            ),
        )
        return EffectResult(
            200,
            {
                "operation_id": operation_id,
                "registration_id": registration.id,
                "refunded_amount": payment,
                "cancelled_discount_amount": discount_amount,
                "debt": after.debt,
                "wallet_balance": wallet.balance,
            },
            "registration",
            registration.id,
        )

    return run_idempotent(
        session,
        actor_type="user",
        actor_id=actor.id,
        operation="registration.settlement_cancel",
        key=key,
        payload={"operation_id": operation_id, "reason": reason},
        effect=effect,
    )


def refund_settlement(
    session: Session,
    *,
    settlement_id: int,
    amount: int,
    reason: str,
    actor: Actor,
    key: str,
) -> EffectResult:
    if amount <= 0 or not reason.strip():
        raise FinanceError("invalid_refund", 422)
    reason = reason.strip()

    def effect(current: Session) -> EffectResult:
        original_id = finance_repo.transaction_registration_id(current, settlement_id)
        if original_id is None:
            raise FinanceError("settlement_not_found", 404)
        _, registration, wallet = lock_registration_wallet(current, original_id)
        authorize_registration(current, original_id, actor)
        original = finance_repo.get_transaction(current, settlement_id, lock=True)
        if original is None or original.type != "settlement":
            raise FinanceError("settlement_not_found", 404)
        if original.registration_id != registration.id or original.wallet_id != wallet.id:
            raise FinanceError("invalid_settlement")
        if amount > active_settlement(current, settlement_id):
            raise FinanceError("refund_exceeds_settlement")
        before = registration_finance(current, registration.id)
        refund = append_transaction(
            current,
            wallet=wallet,
            type="refund",
            amount=amount,
            registration_id=registration.id,
            original_transaction_id=settlement_id,
            actor_type=actor.type,
            actor_id=actor.id,
            key=_ledger_key("refund", actor, key),
            reason=reason,
        )
        after = registration_finance(current, registration.id)
        finance_repo.add(
            current,
            AuditLog(
                actor_type=actor.type,
                actor_id=actor.id,
                action="registration.refunded",
                entity_type="registration",
                entity_id=registration.id,
                before_json={"debt": before.debt},
                after_json={"debt": after.debt},
                metadata_json={
                    "idempotency_key": key,
                    "settlement_id": settlement_id,
                    "refund_id": refund.id,
                    "amount": amount,
                    "reason": reason,
                },
            ),
        )
        return EffectResult(
            200,
            {
                "transaction_id": refund.id,
                "settlement_id": settlement_id,
                "amount": amount,
                "debt": after.debt,
                "wallet_balance": wallet.balance,
            },
            "wallet_transaction",
            refund.id,
        )

    return run_idempotent(
        session,
        actor_type="user",
        actor_id=actor.id,
        operation="registration.refund",
        key=key,
        payload={"settlement_id": settlement_id, "amount": amount, "reason": reason},
        effect=effect,
    )


def adjust_wallet(
    session: Session,
    *,
    guest_id: int,
    amount: int,
    note: str,
    actor: Actor,
    key: str,
) -> EffectResult:
    if amount == 0 or not note.strip():
        raise FinanceError("invalid_adjustment", 422)
    note = note.strip()

    def effect(current: Session) -> EffectResult:
        wallet = finance_repo.wallet_by_guest(current, guest_id, lock=True)
        if wallet is None:
            raise FinanceError("guest_not_found", 404)
        before = wallet.balance
        transaction = append_transaction(
            current,
            wallet=wallet,
            type="manual_adjust",
            amount=amount,
            actor_type="user",
            actor_id=actor.id,
            key=_ledger_key("manual_adjust", actor, key),
            note=note,
        )
        finance_repo.add(
            current,
            AuditLog(
                actor_type="user",
                actor_id=actor.id,
                action="wallet.manual_adjusted",
                entity_type="wallet",
                entity_id=wallet.id,
                before_json={"balance": before},
                after_json={"balance": wallet.balance},
                metadata_json={
                    "idempotency_key": key,
                    "transaction_id": transaction.id,
                    "amount": amount,
                    "note": note,
                },
            ),
        )
        return EffectResult(
            200,
            {
                "transaction_id": transaction.id,
                "guest_id": guest_id,
                "amount": amount,
                "wallet_balance": wallet.balance,
            },
            "wallet_transaction",
            transaction.id,
        )

    return run_idempotent(
        session,
        actor_type="user",
        actor_id=actor.id,
        operation="wallet.manual_adjust",
        key=key,
        payload={"guest_id": guest_id, "amount": amount, "note": note},
        effect=effect,
    )


def list_settlements(session: Session, registration_id: int) -> list[dict]:
    rows = finance_repo.settlement_transactions(session, registration_id)
    return [
        {
            "id": row.id,
            "amount": -row.amount,
            "active_amount": active_settlement(session, row.id),
            "created_at": row.created_at,
        }
        for row in rows
    ]
