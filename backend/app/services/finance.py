"""Transactional primitives for the append-only wallet ledger and retry control."""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models import Event, EventDiscount, Registration, Wallet, WalletTransaction
from app.repositories import finance as finance_repo


class FinanceError(Exception):
    def __init__(self, code: str, status: int = 409):
        super().__init__(code)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class EffectResult:
    status: int
    body: dict
    resource_type: str | None = None
    resource_id: int | None = None


@dataclass(frozen=True)
class FinanceState:
    active_charges: int
    active_settlements: int
    debt: int
    active_discounts: int = 0


def run_idempotent(
    session: Session,
    *,
    actor_type: str,
    actor_id: int,
    operation: str,
    key: str,
    payload: dict,
    effect: Callable[[Session], EffectResult],
) -> EffectResult:
    """Claim key, execute effect and persist response in one database transaction."""
    if not key or len(key) > 100 or not operation or len(operation) > 100:
        raise FinanceError("invalid_idempotency_key", 422)
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()
    with session.begin():
        created, request = finance_repo.claim_idempotency(
            session,
            actor_type=actor_type,
            actor_id=actor_id,
            operation=operation,
            key=key,
            request_hash=digest,
        )
        if request.request_hash != digest:
            raise FinanceError("idempotency_payload_conflict")
        if created is None:
            if request.completed_at is None or request.response_json is None:
                raise FinanceError("idempotency_in_progress")
            return EffectResult(
                request.response_status,
                request.response_json,
                request.resource_type,
                request.resource_id,
            )
        result = effect(session)
        request.response_status = result.status
        request.response_json = result.body
        request.resource_type = result.resource_type
        request.resource_id = result.resource_id
        request.completed_at = datetime.now(UTC)
        finance_repo.flush(session)
        return result


def lock_registration_wallet(
    session: Session,
    registration_id: int,
) -> tuple[Event, Registration, Wallet]:
    """Acquire event → registration → wallet in the documented order."""
    event_id = finance_repo.registration_event_id(session, registration_id)
    if event_id is None:
        raise FinanceError("registration_not_found", 404)
    event = finance_repo.event_for_update(session, event_id)
    registration = finance_repo.registration_for_update(session, registration_id)
    wallet = finance_repo.wallet_by_guest(session, registration.guest_id, lock=True)
    if wallet is None:
        raise FinanceError("wallet_not_found", 404)
    return event, registration, wallet


def registration_finance(session: Session, registration_id: int) -> FinanceState:
    charges = finance_repo.active_charge_total(session, registration_id)
    discounts = finance_repo.discount_total(session, registration_id)
    net_settlements = finance_repo.net_settlements(session, registration_id)
    return finance_state_from_totals(charges, discounts, net_settlements)


def finance_state_from_totals(
    charges: int, discounts: int, net_settlements: int
) -> FinanceState:
    """Use one invariant and debt formula for scalar and batched reads."""
    active_settlements = -net_settlements
    debt = charges - discounts - active_settlements
    if active_settlements < 0 or discounts < 0 or debt < 0:
        raise FinanceError("finance_invariant_broken")
    return FinanceState(charges, active_settlements, debt, discounts)


def reduce_discount_excess(
    session: Session,
    *,
    registration_id: int,
    charges: int,
    actor_id: int,
    key: str,
    reason: str,
) -> list[dict]:
    """Retain discounts up to remaining charges; reverse newest grants first."""
    active = finance_repo.discount_total(session, registration_id)
    remaining = max(0, active - charges)
    reversals: list[dict] = []
    if not remaining:
        return reversals
    grants = finance_repo.positive_discount_grants(session, registration_id)
    for grant in grants:
        available = grant.amount + finance_repo.discount_reversal_total(session, grant.id)
        amount = min(remaining, available)
        if amount <= 0:
            continue
        reversal = EventDiscount(
            registration_id=registration_id,
            original_discount_id=grant.id,
            amount=-amount,
            reason=reason,
            actor_id=actor_id,
            idempotency_key="discount-reversal:"
            + hashlib.sha256(f"{key}:{registration_id}:{grant.id}".encode()).hexdigest(),
        )
        finance_repo.add(session, reversal)
        finance_repo.flush(session)
        reversals.append({"id": reversal.id, "original_discount_id": grant.id, "amount": amount})
        remaining -= amount
        if not remaining:
            break
    if remaining:
        raise FinanceError("finance_invariant_broken")
    return reversals


def active_settlement(session: Session, settlement_id: int) -> int:
    original = finance_repo.get_transaction(session, settlement_id, lock=True)
    if original is None or original.type != "settlement":
        raise FinanceError("settlement_not_found", 404)
    active = -original.amount - finance_repo.refund_total(session, settlement_id)
    if active < 0:
        raise FinanceError("finance_invariant_broken")
    return active


def refund_excess(
    session: Session,
    *,
    registration_id: int,
    wallet: Wallet,
    actor_id: int,
    key: str,
    reason: str,
) -> list[dict]:
    """Trim excess discounts, then refund wallet payments above net charges."""
    charges = finance_repo.active_charge_total(session, registration_id)
    reduce_discount_excess(
        session,
        registration_id=registration_id,
        charges=charges,
        actor_id=actor_id,
        key=key,
        reason=reason,
    )
    discounts = finance_repo.discount_total(session, registration_id)
    net = finance_repo.net_settlements(session, registration_id)
    remaining = max(0, -net - (charges - discounts))
    if not remaining:
        return []
    settlements = finance_repo.settlement_transactions(session, registration_id, lock=True)
    refunds = []
    for original in reversed(settlements):
        amount = min(remaining, active_settlement(session, original.id))
        if not amount:
            continue
        refund_key = (
            reason
            + ":"
            + hashlib.sha256(f"{key}:{registration_id}:{original.id}".encode()).hexdigest()
        )
        refund = append_transaction(
            session,
            wallet=wallet,
            type="refund",
            amount=amount,
            registration_id=registration_id,
            original_transaction_id=original.id,
            actor_type="user",
            actor_id=actor_id,
            key=refund_key,
            reason=reason,
        )
        refunds.append({"id": refund.id, "amount": amount, "settlement_id": original.id})
        remaining -= amount
        if not remaining:
            break
    if remaining:
        raise FinanceError("finance_invariant_broken")
    return refunds


def append_transaction(
    session: Session,
    *,
    wallet: Wallet,
    type: str,
    amount: int,
    actor_type: str,
    actor_id: int,
    key: str,
    registration_id: int | None = None,
    payment_submission_id: int | None = None,
    original_transaction_id: int | None = None,
    note: str = "",
    reason: str | None = None,
) -> WalletTransaction:
    """Append one ledger row and update the already-locked wallet in the same transaction."""
    if not isinstance(amount, int) or isinstance(amount, bool) or amount == 0:
        raise FinanceError("invalid_amount", 422)
    if type not in {"topup", "settlement", "refund", "manual_adjust"}:
        raise FinanceError("invalid_transaction_type", 422)
    if not key or len(key) > 100:
        raise FinanceError("invalid_idempotency_key", 422)
    if type == "topup":
        valid = (
            amount > 0
            and payment_submission_id is not None
            and registration_id is None
            and original_transaction_id is None
        )
    elif type == "settlement":
        valid = (
            amount < 0
            and registration_id is not None
            and payment_submission_id is None
            and original_transaction_id is None
        )
    elif type == "refund":
        valid = (
            amount > 0
            and registration_id is not None
            and original_transaction_id is not None
            and payment_submission_id is None
        )
    else:
        valid = (
            bool(note.strip())
            and registration_id is None
            and payment_submission_id is None
            and original_transaction_id is None
        )
    if not valid:
        raise FinanceError("invalid_transaction", 422)
    if type == "topup":
        payment = finance_repo.get_payment(session, payment_submission_id)
        if payment is None or payment.guest_id != wallet.guest_id or payment.status != "approved":
            raise FinanceError("invalid_payment_submission")
    if type in {"settlement", "refund"}:
        registration = finance_repo.get_registration(session, registration_id)
        if registration is None or registration.guest_id != wallet.guest_id:
            raise FinanceError("invalid_registration_wallet")
        if type == "settlement":
            event = finance_repo.get_event(session, registration.event_id)
            if registration.status != "active" or event is None or event.is_cancelled:
                raise FinanceError("settlement_not_allowed")
    if type == "refund":
        original = finance_repo.get_transaction(session, original_transaction_id)
        if (
            original is None
            or original.wallet_id != wallet.id
            or original.registration_id != registration_id
            or amount > active_settlement(session, original_transaction_id)
        ):
            raise FinanceError("refund_exceeds_settlement")
    if type == "settlement":
        state = registration_finance(session, registration_id)
        if -amount > state.debt:
            raise FinanceError("settlement_exceeds_debt")
    if finance_repo.wallet_ledger_balance(session, wallet.id) != wallet.balance:
        raise FinanceError("wallet_ledger_mismatch")
    if wallet.balance + amount < 0:
        raise FinanceError("insufficient_balance")
    transaction = WalletTransaction(
        wallet_id=wallet.id,
        type=type,
        amount=amount,
        registration_id=registration_id,
        payment_submission_id=payment_submission_id,
        original_transaction_id=original_transaction_id,
        note=note,
        reason=reason,
        actor_type=actor_type,
        actor_id=actor_id,
        idempotency_key=key,
    )
    finance_repo.add(session, transaction)
    wallet.balance += amount
    finance_repo.flush(session)
    return transaction
