from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    Event,
    EventCharge,
    EventDiscount,
    Guest,
    IdempotencyRequest,
    PaymentSubmission,
    Registration,
    Wallet,
    WalletTransaction,
)


def claim_idempotency(
    session: Session,
    *,
    actor_type: str,
    actor_id: int,
    operation: str,
    key: str,
    request_hash: str,
) -> tuple[int | None, IdempotencyRequest | None]:
    created = session.scalar(
        insert(IdempotencyRequest)
        .values(
            actor_type=actor_type,
            actor_id=actor_id,
            operation=operation,
            key=key,
            request_hash=request_hash,
        )
        .on_conflict_do_nothing(
            index_elements=[
                "actor_type",
                "actor_id",
                "operation",
                "key",
            ]
        )
        .returning(IdempotencyRequest.id)
    )
    request = session.scalar(
        select(IdempotencyRequest)
        .where(
            IdempotencyRequest.actor_type == actor_type,
            IdempotencyRequest.actor_id == actor_id,
            IdempotencyRequest.operation == operation,
            IdempotencyRequest.key == key,
        )
        .with_for_update()
    )
    return created, request


def registration_event_id(session: Session, registration_id: int) -> int | None:
    return session.scalar(select(Registration.event_id).where(Registration.id == registration_id))


def get_event(session: Session, event_id: int) -> Event | None:
    return session.get(Event, event_id)


def event_for_update(session: Session, event_id: int) -> Event | None:
    return session.scalar(select(Event).where(Event.id == event_id).with_for_update())


def get_registration(session: Session, registration_id: int) -> Registration | None:
    return session.get(Registration, registration_id)


def registration_for_update(session: Session, registration_id: int) -> Registration | None:
    return session.scalar(
        select(Registration).where(Registration.id == registration_id).with_for_update()
    )


def wallet_by_guest(session: Session, guest_id: int, *, lock: bool = False) -> Wallet | None:
    statement = select(Wallet).where(Wallet.guest_id == guest_id)
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def wallet_by_id(session: Session, wallet_id: int) -> Wallet | None:
    return session.get(Wallet, wallet_id)


def active_charge_total(session: Session, registration_id: int) -> int:
    return int(
        session.scalar(
            select(func.coalesce(func.sum(EventCharge.amount), 0)).where(
                EventCharge.registration_id == registration_id, EventCharge.is_cancelled.is_(False)
            )
        )
        or 0
    )


def discount_total(session: Session, registration_id: int) -> int:
    return int(
        session.scalar(
            select(func.coalesce(func.sum(EventDiscount.amount), 0)).where(
                EventDiscount.registration_id == registration_id
            )
        )
        or 0
    )


def net_settlements(session: Session, registration_id: int) -> int:
    return int(
        session.scalar(
            select(func.coalesce(func.sum(WalletTransaction.amount), 0)).where(
                WalletTransaction.registration_id == registration_id,
                WalletTransaction.type.in_(["settlement", "refund"]),
            )
        )
        or 0
    )


def registration_charges(
    session: Session, registration_id: int, *, lock: bool = False, active_only: bool = False
) -> list[EventCharge]:
    filters = [EventCharge.registration_id == registration_id]
    if active_only:
        filters.append(EventCharge.is_cancelled.is_(False))
    statement = select(EventCharge).where(*filters).order_by(EventCharge.id)
    if lock:
        statement = statement.with_for_update()
    return list(session.scalars(statement).all())


def active_entry_charges(session: Session, registration_id: int) -> list[EventCharge]:
    return list(
        session.scalars(
            select(EventCharge)
            .where(
                EventCharge.registration_id == registration_id,
                EventCharge.type == "entry",
                EventCharge.is_cancelled.is_(False),
            )
            .order_by(EventCharge.id)
            .with_for_update()
        ).all()
    )


def charge_for_update(session: Session, charge_id: int, registration_id: int) -> EventCharge | None:
    return session.scalar(
        select(EventCharge)
        .where(
            EventCharge.id == charge_id,
            EventCharge.registration_id == registration_id,
        )
        .with_for_update()
    )


def positive_discount_grants(session: Session, registration_id: int) -> list[EventDiscount]:
    return list(
        session.scalars(
            select(EventDiscount)
            .where(
                EventDiscount.registration_id == registration_id,
                EventDiscount.amount > 0,
            )
            .order_by(EventDiscount.id.desc())
            .with_for_update()
        ).all()
    )


def discount_reversal_total(session: Session, discount_id: int) -> int:
    return int(
        session.scalar(
            select(func.coalesce(func.sum(EventDiscount.amount), 0)).where(
                EventDiscount.original_discount_id == discount_id
            )
        )
        or 0
    )


def get_discount(session: Session, discount_id: int, *, lock: bool = False) -> EventDiscount | None:
    statement = select(EventDiscount).where(EventDiscount.id == discount_id)
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def get_transaction(
    session: Session, transaction_id: int, *, lock: bool = False
) -> WalletTransaction | None:
    statement = select(WalletTransaction).where(WalletTransaction.id == transaction_id)
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def transaction_registration_id(session: Session, transaction_id: int) -> int | None:
    return session.scalar(
        select(WalletTransaction.registration_id).where(
            WalletTransaction.id == transaction_id,
            WalletTransaction.type == "settlement",
        )
    )


def settlement_transactions(session: Session, registration_id: int, *, lock: bool = False):
    statement = (
        select(WalletTransaction)
        .where(
            WalletTransaction.registration_id == registration_id,
            WalletTransaction.type == "settlement",
        )
        .order_by(WalletTransaction.id)
    )
    if lock:
        statement = statement.with_for_update()
    return list(session.scalars(statement).all())


def settlement_ids(session: Session, registration_id: int) -> list[int]:
    return list(
        session.scalars(
            select(WalletTransaction.id)
            .where(
                WalletTransaction.registration_id == registration_id,
                WalletTransaction.type == "settlement",
            )
            .order_by(WalletTransaction.id)
        ).all()
    )


def refund_total(session: Session, settlement_id: int) -> int:
    return int(
        session.scalar(
            select(func.coalesce(func.sum(WalletTransaction.amount), 0)).where(
                WalletTransaction.original_transaction_id == settlement_id,
                WalletTransaction.type == "refund",
            )
        )
        or 0
    )


def wallet_ledger_balance(session: Session, wallet_id: int) -> int:
    return int(
        session.scalar(
            select(func.coalesce(func.sum(WalletTransaction.amount), 0)).where(
                WalletTransaction.wallet_id == wallet_id
            )
        )
        or 0
    )


def wallet_transactions(
    session: Session, wallet_id: int, *, limit: int | None = None
) -> list[WalletTransaction]:
    statement = (
        select(WalletTransaction)
        .where(WalletTransaction.wallet_id == wallet_id)
        .order_by(WalletTransaction.id.desc())
    )
    if limit is not None:
        statement = statement.limit(limit)
    return list(session.scalars(statement).all())


def settlement_audit_logs(session: Session, registration_id: int) -> list[AuditLog]:
    return list(
        session.scalars(
            select(AuditLog)
            .where(
                AuditLog.entity_type == "registration",
                AuditLog.entity_id == registration_id,
                AuditLog.action == "registration.settled",
            )
            .order_by(AuditLog.id.desc())
        ).all()
    )


def settlement_audit_log(session: Session, operation_id: int) -> AuditLog | None:
    return session.scalar(
        select(AuditLog).where(
            AuditLog.id == operation_id,
            AuditLog.entity_type == "registration",
            AuditLog.action == "registration.settled",
        )
    )


def wallets_for_guests(session: Session, guest_ids: list[int]) -> list[Wallet]:
    return list(
        session.scalars(
            select(Wallet)
            .where(Wallet.guest_id.in_(guest_ids))
            .order_by(Wallet.id)
            .with_for_update()
        ).all()
    )


def reconciliation_page(
    session: Session, guest_id: int | None, limit: int, offset: int
) -> tuple[int, list]:
    totals = (
        select(
            WalletTransaction.wallet_id.label("wallet_id"),
            func.sum(WalletTransaction.amount).label("ledger_balance"),
        )
        .group_by(WalletTransaction.wallet_id)
        .subquery()
    )
    filters = [Wallet.guest_id == guest_id] if guest_id is not None else []
    total = session.scalar(select(func.count()).select_from(Wallet).where(*filters)) or 0
    rows = session.execute(
        select(
            Wallet.id,
            Wallet.guest_id,
            Wallet.balance,
            Guest.first_name,
            Guest.last_name,
            func.coalesce(totals.c.ledger_balance, 0),
        )
        .join(Guest, Guest.id == Wallet.guest_id)
        .outerjoin(
            totals,
            totals.c.wallet_id == Wallet.id,
        )
        .where(*filters)
        .order_by(Wallet.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return total, list(rows)


def get_payment(session: Session, payment_id: int) -> PaymentSubmission | None:
    return session.get(PaymentSubmission, payment_id)


def add(session: Session, record: object) -> None:
    session.add(record)


def flush(session: Session) -> None:
    session.flush()
