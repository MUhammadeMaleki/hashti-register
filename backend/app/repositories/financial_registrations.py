"""SQL-side eligibility, filtering, and pagination for the event finance table."""

from typing import Literal

from sqlalchemy import func, select, true
from sqlalchemy.orm import Session

from app.models import (
    BotLink,
    Event,
    EventCharge,
    EventDiscount,
    EventMessageDelivery,
    Guest,
    Registration,
    Wallet,
    WalletTransaction,
)

FinancialFilter = Literal["all", "debt", "unsent", "failed", "changed"]
MessageKind = Literal["bill", "survey"]


def financial_totals():
    """SQL expressions shared by the finance table and message eligibility."""
    charges = (
        select(func.coalesce(func.sum(EventCharge.amount), 0))
        .where(
            EventCharge.registration_id == Registration.id,
            EventCharge.is_cancelled.is_(False),
        )
        .correlate(Registration)
        .scalar_subquery()
    )
    discounts = (
        select(func.coalesce(func.sum(EventDiscount.amount), 0))
        .where(EventDiscount.registration_id == Registration.id)
        .correlate(Registration)
        .scalar_subquery()
    )
    net_settlements = (
        select(func.coalesce(func.sum(WalletTransaction.amount), 0))
        .where(
            WalletTransaction.registration_id == Registration.id,
            WalletTransaction.type.in_(["settlement", "refund"]),
        )
        .correlate(Registration)
        .scalar_subquery()
    )
    return charges, discounts, net_settlements


def financial_registration_page(
    session: Session,
    *,
    event_id: int,
    limit: int,
    offset: int,
    filter_by: FinancialFilter,
    message_kind: MessageKind,
) -> tuple[int, list]:
    charges, discounts, net_settlements = financial_totals()
    debt = charges - discounts + net_settlements
    kinds = ["bill", "combined"] if message_kind == "bill" else ["survey", "combined"]
    latest = (
        select(
            EventMessageDelivery.id,
            EventMessageDelivery.status,
            EventMessageDelivery.finance_snapshot_json,
            EventMessageDelivery.survey_url_snapshot,
        )
        .where(
            EventMessageDelivery.registration_id == Registration.id,
            EventMessageDelivery.kind.in_(kinds),
        )
        .order_by(EventMessageDelivery.created_at.desc(), EventMessageDelivery.id.desc())
        .limit(1)
        .lateral("latest_message")
    )
    filters = [
        Registration.event_id == event_id,
        Registration.status == "active",
        Registration.attendance.in_(["present", "absent_forfeited"]),
    ]
    if filter_by == "debt":
        filters.append(debt > 0)
    elif filter_by in {"unsent", "failed", "changed"}:
        if message_kind == "survey":
            filters.append(Registration.attendance == "present")
        else:
            filters.append(debt > 0)
        if filter_by == "unsent":
            filters.append(latest.c.id.is_(None))
        elif filter_by == "failed":
            filters.append(latest.c.status == "failed")
        elif message_kind == "bill":
            filters.extend(
                [
                    latest.c.id.is_not(None),
                    latest.c.finance_snapshot_json["debt"].is_distinct_from(
                        func.to_jsonb(debt)
                    ),
                ]
            )
        else:
            filters.extend(
                [
                    latest.c.id.is_not(None),
                    latest.c.survey_url_snapshot.is_distinct_from(Event.survey_url),
                ]
            )

    base = (
        select(Registration.id)
        .join(Event, Event.id == Registration.event_id)
        .join(Guest, Guest.id == Registration.guest_id)
        .join(Wallet, Wallet.guest_id == Guest.id)
        .outerjoin(latest, true())
        .where(*filters)
    )
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    page_ids = base.order_by(Registration.id).limit(limit).offset(offset).subquery()
    rows = session.execute(
        select(Registration, Guest, Wallet, charges, discounts, net_settlements)
        .join(page_ids, page_ids.c.id == Registration.id)
        .join(Guest, Guest.id == Registration.guest_id)
        .join(Wallet, Wallet.guest_id == Guest.id)
        .order_by(Registration.id)
    ).all()
    return total, list(rows)


def message_option_rows(session: Session, event_id: int, registration_ids: list[int]) -> list:
    """Return only active registrations visible in the event financial table."""
    charges, discounts, net_settlements = financial_totals()
    return list(
        session.execute(
            select(
                Registration.id,
                Registration.guest_id,
                Registration.attendance,
                Guest.first_name,
                Guest.last_name,
                Guest.phone,
                charges.label("charges"),
                discounts.label("discounts"),
                net_settlements.label("net_settlements"),
                (charges - discounts + net_settlements).label("debt"),
            )
            .join(Guest, Guest.id == Registration.guest_id)
            .where(
                Registration.id.in_(registration_ids),
                Registration.event_id == event_id,
                Registration.status == "active",
                Registration.attendance.in_(["present", "absent_forfeited"]),
            )
        ).all()
    )


def active_guest_bot_links(
    session: Session, guest_ids: list[int]
) -> dict[tuple[int, str], BotLink]:
    if not guest_ids:
        return {}
    links = session.scalars(
        select(BotLink).where(
            BotLink.actor_type == "guest",
            BotLink.guest_id.in_(guest_ids),
            BotLink.revoked_at.is_(None),
        )
    ).all()
    return {(link.guest_id, link.platform): link for link in links}


def latest_messages(
    session: Session, registration_ids: list[int], message_kind: MessageKind | Literal["all"]
) -> dict[int, EventMessageDelivery]:
    if not registration_ids:
        return {}
    kinds = (["bill", "combined"] if message_kind == "bill" else
             ["survey", "combined"] if message_kind == "survey" else None)
    statement = (
        select(EventMessageDelivery)
        .distinct(EventMessageDelivery.registration_id)
        .where(
            EventMessageDelivery.registration_id.in_(registration_ids),
        )
        .order_by(
            EventMessageDelivery.registration_id,
            EventMessageDelivery.created_at.desc(),
            EventMessageDelivery.id.desc(),
        )
    )
    if kinds is not None:
        statement = statement.where(EventMessageDelivery.kind.in_(kinds))
    rows = session.scalars(statement).all()
    return {row.registration_id: row for row in rows}
