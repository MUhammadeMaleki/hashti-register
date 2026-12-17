"""PostgreSQL queries for campaign audience selection, stats, and conversion attribution."""

from datetime import datetime

from sqlalchemy import and_, case, func, not_, or_, select, text
from sqlalchemy.orm import Session

from app.models import (
    BotLink,
    Campaign,
    CampaignDelivery,
    Event,
    EventCharge,
    EventDiscount,
    Guest,
    GuestInterestTag,
    InterestTag,
    Registration,
    User,
    Wallet,
    WalletTransaction,
)


def next_campaign_sms_local_id(session: Session) -> int:
    return int(session.execute(text("SELECT nextval('campaign_sms_local_id_seq')")).scalar_one())


def _guest_debt_subquery():
    charges = (
        select(
            EventCharge.registration_id.label("registration_id"),
            func.sum(EventCharge.amount).label("amount"),
        )
        .where(EventCharge.is_cancelled.is_(False))
        .group_by(EventCharge.registration_id)
        .subquery()
    )
    settlements = (
        select(
            WalletTransaction.registration_id.label("registration_id"),
            (-func.sum(WalletTransaction.amount)).label("amount"),
        )
        .where(WalletTransaction.type.in_(["settlement", "refund"]))
        .group_by(WalletTransaction.registration_id)
        .subquery()
    )
    discounts = (
        select(
            EventDiscount.registration_id.label("registration_id"),
            func.sum(EventDiscount.amount).label("amount"),
        )
        .group_by(EventDiscount.registration_id)
        .subquery()
    )
    reg_debt = func.greatest(
        0,
        func.coalesce(charges.c.amount, 0)
        - func.coalesce(settlements.c.amount, 0)
        - func.coalesce(discounts.c.amount, 0),
    )
    return (
        select(
            Registration.guest_id.label("guest_id"),
            func.sum(reg_debt).label("total_debt"),
        )
        .outerjoin(charges, charges.c.registration_id == Registration.id)
        .outerjoin(settlements, settlements.c.registration_id == Registration.id)
        .outerjoin(discounts, discounts.c.registration_id == Registration.id)
        .group_by(Registration.guest_id)
        .subquery()
    )


def _active_bot_guest_ids(platform: str | None = None):
    stmt = select(BotLink.guest_id).where(
        BotLink.actor_type == "guest",
        BotLink.guest_id.is_not(None),
        BotLink.revoked_at.is_(None),
    )
    if platform is not None:
        stmt = stmt.where(BotLink.platform == platform)
    return stmt


def audience_filters(
    *,
    q: str,
    normalized_phone: str | None,
    phone_term: str,
    interest_tag_ids: list[int],
    attended_event_ids: list[int],
    attendance_history: str,
    finance_filter: str,
    channel_filter: str,
    age_min: int | None,
    age_max: int | None,
    gender: str | None,
    target_event_id: int | None,
    exclude_registered: bool,
) -> list:
    filters = []
    search = q.strip()
    if search:
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        escaped_phone = phone_term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        filters.append(
            or_(
                Guest.phone == normalized_phone
                if normalized_phone
                else Guest.phone.ilike(f"%{escaped_phone}%", escape="\\"),
                Guest.first_name.ilike(pattern, escape="\\"),
                Guest.last_name.ilike(pattern, escape="\\"),
                (Guest.first_name + " " + Guest.last_name).ilike(pattern, escape="\\"),
            )
        )
    if interest_tag_ids:
        filters.append(
            Guest.id.in_(
                select(GuestInterestTag.guest_id).where(
                    GuestInterestTag.tag_id.in_(interest_tag_ids)
                )
            )
        )
    if attended_event_ids:
        filters.append(
            Guest.id.in_(
                select(Registration.guest_id).where(
                    Registration.event_id.in_(attended_event_ids),
                    Registration.status == "active",
                )
            )
        )
    if attendance_history == "any":
        filters.append(
            Guest.id.in_(
                select(Registration.guest_id).where(
                    Registration.status == "active",
                    Registration.attendance == "present",
                )
            )
        )
    elif attendance_history == "none":
        filters.append(
            not_(
                Guest.id.in_(
                    select(Registration.guest_id).where(
                        Registration.status == "active",
                        Registration.attendance == "present",
                    )
                )
            )
        )
    if finance_filter == "debtor":
        debt_sq = _guest_debt_subquery()
        filters.append(
            Guest.id.in_(select(debt_sq.c.guest_id).where(debt_sq.c.total_debt > 0))
        )
    elif finance_filter == "has_credit":
        filters.append(
            Guest.id.in_(select(Wallet.guest_id).where(Wallet.balance > 0))
        )
    if channel_filter == "telegram":
        filters.append(Guest.id.in_(_active_bot_guest_ids("telegram")))
    elif channel_filter == "bale":
        filters.append(Guest.id.in_(_active_bot_guest_ids("bale")))
    elif channel_filter == "any_bot":
        filters.append(Guest.id.in_(_active_bot_guest_ids(None)))
    elif channel_filter == "sms_only":
        filters.append(not_(Guest.id.in_(_active_bot_guest_ids(None))))
    if age_min is not None:
        filters.append(Guest.age >= age_min)
    if age_max is not None:
        filters.append(Guest.age <= age_max)
    if gender:
        filters.append(Guest.gender == gender)
    if target_event_id is not None and exclude_registered:
        filters.append(
            not_(
                Guest.id.in_(
                    select(Registration.guest_id).where(
                        Registration.event_id == target_event_id,
                        Registration.status == "active",
                    )
                )
            )
        )
    return filters


def audience_page(
    session: Session, *, filters: list, limit: int, offset: int
) -> tuple[int, list[Guest]]:
    total = int(session.scalar(select(func.count()).select_from(Guest).where(*filters)) or 0)
    guests = list(
        session.scalars(
            select(Guest)
            .where(*filters)
            .order_by(Guest.created_at.desc(), Guest.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return total, guests


def audience_all_guests(
    session: Session, *, filters: list, max_count: int
) -> tuple[int, list[Guest]]:
    total = int(session.scalar(select(func.count()).select_from(Guest).where(*filters)) or 0)
    guests = list(
        session.scalars(
            select(Guest)
            .where(*filters)
            .order_by(Guest.created_at.desc(), Guest.id.desc())
            .limit(max_count)
        ).all()
    )
    return total, guests


def active_guest_bot_links(
    session: Session, guest_ids: list[int]
) -> dict[tuple[int, str], BotLink]:
    if not guest_ids:
        return {}
    rows = session.scalars(
        select(BotLink).where(
            BotLink.actor_type == "guest",
            BotLink.guest_id.in_(guest_ids),
            BotLink.revoked_at.is_(None),
        )
    ).all()
    return {(row.guest_id, row.platform): row for row in rows if row.guest_id is not None}


def guests_by_ids(session: Session, guest_ids: list[int]) -> dict[int, Guest]:
    if not guest_ids:
        return {}
    rows = session.scalars(select(Guest).where(Guest.id.in_(guest_ids))).all()
    return {row.id: row for row in rows}


def guest_tags_map(session: Session, guest_ids: list[int]) -> dict[int, list[dict]]:
    if not guest_ids:
        return {}
    rows = session.execute(
        select(GuestInterestTag.guest_id, InterestTag.id, InterestTag.name)
        .join(InterestTag, InterestTag.id == GuestInterestTag.tag_id)
        .where(GuestInterestTag.guest_id.in_(guest_ids))
        .order_by(InterestTag.name)
    ).all()
    result: dict[int, list[dict]] = {}
    for guest_id, tag_id, tag_name in rows:
        result.setdefault(guest_id, []).append({"id": tag_id, "name": tag_name})
    return result


def guest_attended_counts(session: Session, guest_ids: list[int]) -> dict[int, int]:
    if not guest_ids:
        return {}
    rows = session.execute(
        select(Registration.guest_id, func.count())
        .where(
            Registration.guest_id.in_(guest_ids),
            Registration.status == "active",
            Registration.attendance == "present",
        )
        .group_by(Registration.guest_id)
    ).all()
    return {guest_id: int(count) for guest_id, count in rows}


def guest_wallet_balances(session: Session, guest_ids: list[int]) -> dict[int, int]:
    if not guest_ids:
        return {}
    rows = session.execute(
        select(Wallet.guest_id, Wallet.balance).where(Wallet.guest_id.in_(guest_ids))
    ).all()
    return {guest_id: int(balance) for guest_id, balance in rows}


def guest_debts(session: Session, guest_ids: list[int]) -> dict[int, int]:
    if not guest_ids:
        return {}
    debt_sq = _guest_debt_subquery()
    rows = session.execute(
        select(debt_sq.c.guest_id, debt_sq.c.total_debt).where(debt_sq.c.guest_id.in_(guest_ids))
    ).all()
    return {guest_id: int(debt or 0) for guest_id, debt in rows}


def active_registered_guest_ids(
    session: Session, event_id: int, guest_ids: list[int]
) -> set[int]:
    if not guest_ids:
        return set()
    rows = session.scalars(
        select(Registration.guest_id).where(
            Registration.event_id == event_id,
            Registration.guest_id.in_(guest_ids),
            Registration.status == "active",
        )
    ).all()
    return set(rows)


def recent_event_campaign_guest_ids(
    session: Session, *, event_id: int, guest_ids: list[int], since: datetime
) -> set[int]:
    if not guest_ids:
        return set()
    rows = session.scalars(
        select(CampaignDelivery.guest_id)
        .join(Campaign, Campaign.id == CampaignDelivery.campaign_id)
        .where(
            Campaign.target_event_id == event_id,
            Campaign.status == "queued",
            CampaignDelivery.guest_id.in_(guest_ids),
            CampaignDelivery.created_at >= since,
            CampaignDelivery.status.in_(["queued", "processing", "sent", "delivered"]),
        )
        .distinct()
    ).all()
    return set(rows)


def campaign_for_update(session: Session, campaign_id: int) -> Campaign | None:
    return session.scalar(
        select(Campaign).where(Campaign.id == campaign_id).with_for_update()
    )


def campaign_delivery_stats(session: Session, campaign_ids: list[int]) -> dict[int, dict]:
    if not campaign_ids:
        return {}
    rows = session.execute(
        select(
            CampaignDelivery.campaign_id,
            CampaignDelivery.channel,
            CampaignDelivery.status,
            CampaignDelivery.failure_kind,
            func.count(),
        )
        .where(CampaignDelivery.campaign_id.in_(campaign_ids))
        .group_by(
            CampaignDelivery.campaign_id,
            CampaignDelivery.channel,
            CampaignDelivery.status,
            CampaignDelivery.failure_kind,
        )
    ).all()
    stats: dict[int, dict] = {}
    for camp_id in campaign_ids:
        stats[camp_id] = {
            "total": 0,
            "queued": 0,
            "processing": 0,
            "sent": 0,
            "delivered": 0,
            "failed": 0,
            "failed_retryable": 0,
            "failed_permanent": 0,
            "unknown": 0,
            "stale": 0,
            "cancelled": 0,
            "by_channel": {"telegram": 0, "bale": 0, "sms": 0},
        }
    for camp_id, channel, status, failure_kind, count in rows:
        count = int(count)
        entry = stats[camp_id]
        entry["total"] += count
        if status in entry:
            entry[status] += count
        if status == "failed":
            if failure_kind == "permanent":
                entry["failed_permanent"] += count
            else:
                entry["failed_retryable"] += count
        if channel in entry["by_channel"]:
            entry["by_channel"][channel] += count
    return stats


def campaign_conversion_stats(session: Session, campaign: Campaign) -> dict | None:
    if campaign.kind != "event_invite" or campaign.target_event_id is None:
        return None
    if campaign.confirmed_at is None:
        return {
            "invited_guests": 0,
            "bot_clicks": {"total": 0, "telegram": 0, "bale": 0},
            "direct_registrations": {"total": 0, "telegram": 0, "bale": 0, "sms": 0},
            "indirect_registrations": 0,
            "companion_registrations": 0,
            "total_invited_registered": 0,
            "total_seats": 0,
        }

    invited_rows = session.execute(
        select(
            CampaignDelivery.guest_id,
            CampaignDelivery.channel,
            CampaignDelivery.clicked_at,
        ).where(
            CampaignDelivery.campaign_id == campaign.id,
            CampaignDelivery.status.in_(["sent", "delivered"]),
        )
    ).all()
    invited_guest_ids: set[int] = set()
    click_tg: set[int] = set()
    click_bale: set[int] = set()
    for guest_id, channel, clicked_at in invited_rows:
        invited_guest_ids.add(guest_id)
        if clicked_at is not None:
            if channel == "telegram":
                click_tg.add(guest_id)
            elif channel == "bale":
                click_bale.add(guest_id)

    direct_rows = session.execute(
        select(Registration.guest_id, Registration.source_campaign_channel).where(
            Registration.event_id == campaign.target_event_id,
            Registration.status == "active",
            Registration.source_campaign_id == campaign.id,
        )
    ).all()
    direct_by_channel = {"telegram": 0, "bale": 0, "sms": 0}
    direct_invited_guests: set[int] = set()
    companion_count = 0
    for guest_id, channel in direct_rows:
        if guest_id in invited_guest_ids:
            direct_invited_guests.add(guest_id)
            if channel in direct_by_channel:
                direct_by_channel[channel] += 1
        else:
            companion_count += 1

    indirect_count = 0
    if invited_guest_ids:
        indirect_count = int(
            session.scalar(
                select(func.count(Registration.id)).where(
                    Registration.event_id == campaign.target_event_id,
                    Registration.status == "active",
                    Registration.source_campaign_id.is_(None),
                    Registration.guest_id.in_(invited_guest_ids),
                    Registration.created_at >= campaign.confirmed_at,
                )
            )
            or 0
        )

    direct_total = len(direct_invited_guests)
    total_invited_registered = direct_total + indirect_count
    return {
        "invited_guests": len(invited_guest_ids),
        "bot_clicks": {
            "total": len(click_tg | click_bale),
            "telegram": len(click_tg),
            "bale": len(click_bale),
        },
        "direct_registrations": {
            "total": direct_total,
            **direct_by_channel,
        },
        "indirect_registrations": indirect_count,
        "companion_registrations": companion_count,
        "total_invited_registered": total_invited_registered,
        "total_seats": total_invited_registered + companion_count,
    }


def list_campaigns_page(
    session: Session, *, limit: int, offset: int
) -> tuple[int, list[tuple[Campaign, str, Event | None]]]:
    base_where = [Campaign.status != "draft"]
    total = int(session.scalar(select(func.count()).select_from(Campaign).where(*base_where)) or 0)
    rows = list(
        session.execute(
            select(Campaign, User.full_name, Event)
            .join(User, User.id == Campaign.created_by)
            .outerjoin(Event, Event.id == Campaign.target_event_id)
            .where(*base_where)
            .order_by(Campaign.created_at.desc(), Campaign.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return total, rows


def campaign_deliveries_page(
    session: Session,
    *,
    campaign_id: int,
    status: str | None,
    channel: str | None,
    failure_kind: str | None,
    limit: int,
    offset: int,
) -> tuple[int, list[tuple[CampaignDelivery, Guest]]]:
    filters = [CampaignDelivery.campaign_id == campaign_id]
    if status:
        filters.append(CampaignDelivery.status == status)
    if channel:
        filters.append(CampaignDelivery.channel == channel)
    if failure_kind:
        filters.append(CampaignDelivery.failure_kind == failure_kind)
    total = int(
        session.scalar(select(func.count()).select_from(CampaignDelivery).where(*filters)) or 0
    )
    order_priority = case(
        (CampaignDelivery.status == "failed", 0),
        (CampaignDelivery.status == "unknown", 1),
        (CampaignDelivery.status == "queued", 2),
        (CampaignDelivery.status == "processing", 3),
        else_=4,
    )
    rows = list(
        session.execute(
            select(CampaignDelivery, Guest)
            .join(Guest, Guest.id == CampaignDelivery.guest_id)
            .where(*filters)
            .order_by(order_priority, CampaignDelivery.id.asc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return total, rows


def campaign_unique_recipient_counts(session: Session, campaign_ids: list[int]) -> dict[int, int]:
    if not campaign_ids:
        return {}
    rows = session.execute(
        select(CampaignDelivery.campaign_id, func.count(func.distinct(CampaignDelivery.guest_id)))
        .where(CampaignDelivery.campaign_id.in_(campaign_ids))
        .group_by(CampaignDelivery.campaign_id)
    ).all()
    return {camp_id: int(count) for camp_id, count in rows}


def event_choices_for_campaigns(session: Session) -> list[Event]:
    return list(
        session.scalars(
            select(Event)
            .where(Event.is_cancelled.is_(False))
            .order_by(
                and_(Event.registration_status == "open").desc(),
                Event.event_date.desc().nulls_first(),
                Event.event_number.desc(),
            )
            .limit(100)
        ).all()
    )
