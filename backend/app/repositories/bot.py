from datetime import datetime, timedelta

from sqlalchemy import and_, delete, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, aliased

from app.models import (
    BotConversation,
    BotLink,
    BotLinkToken,
    BotOutbox,
    BotProcessedUpdate,
    EventSecretary,
    GuestAccount,
    User,
)

BotEntity = BotConversation | BotLink | BotLinkToken | BotOutbox | BotProcessedUpdate


def get_link(session: Session, link_id: int) -> BotLink | None:
    return session.get(BotLink, link_id)


def link_for_update(session: Session, link_id: int) -> BotLink | None:
    return session.scalar(select(BotLink).where(BotLink.id == link_id).with_for_update())


def active_staff_links_for_event(session: Session, event_id: int | None) -> list[BotLink]:
    statement = (
        select(BotLink)
        .join(User, User.id == BotLink.user_id)
        .outerjoin(
            EventSecretary,
            and_(
                EventSecretary.user_id == User.id,
                EventSecretary.event_id == event_id,
            ),
        )
        .where(
            BotLink.actor_type == "user",
            BotLink.revoked_at.is_(None),
            User.is_active.is_(True),
            (User.role == "super_admin" if event_id is None else
             or_(User.role == "super_admin", EventSecretary.event_id == event_id)),
        )
        .order_by(BotLink.id)
        .distinct(BotLink.id)
    )
    return list(session.scalars(statement).all())


def active_guest_links(session: Session, guest_id: int) -> list[BotLink]:
    statement = (
        select(BotLink)
        .outerjoin(GuestAccount, GuestAccount.guest_id == BotLink.guest_id)
        .where(
            BotLink.actor_type == "guest",
            BotLink.guest_id == guest_id,
            BotLink.revoked_at.is_(None),
            or_(GuestAccount.id.is_(None), GuestAccount.is_active.is_(True)),
        )
        .order_by(BotLink.id)
    )
    return list(session.scalars(statement).all())


def active_link_for_platform_user(
    session: Session,
    platform: str,
    platform_user_id: int,
    actor_type: str,
    *,
    lock: bool = False,
) -> BotLink | None:
    statement = select(BotLink).where(
        BotLink.platform == platform,
        BotLink.platform_user_id == platform_user_id,
        BotLink.actor_type == actor_type,
        BotLink.revoked_at.is_(None),
    )
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def active_link_for_guest(
    session: Session, platform: str, guest_id: int, *, lock: bool = False
) -> BotLink | None:
    statement = select(BotLink).where(
        BotLink.platform == platform,
        BotLink.guest_id == guest_id,
        BotLink.revoked_at.is_(None),
    )
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def active_link_for_user(
    session: Session, platform: str, user_id: int, *, lock: bool = False
) -> BotLink | None:
    statement = select(BotLink).where(
        BotLink.platform == platform,
        BotLink.user_id == user_id,
        BotLink.revoked_at.is_(None),
    )
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def active_links_for_guest(session: Session, guest_id: int) -> list[BotLink]:
    return list(
        session.scalars(
            select(BotLink)
            .where(
                BotLink.actor_type == "guest",
                BotLink.guest_id == guest_id,
                BotLink.revoked_at.is_(None),
            )
            .order_by(BotLink.platform, BotLink.id)
        ).all()
    )


def active_links_for_user(session: Session, user_id: int) -> list[BotLink]:
    return list(
        session.scalars(
            select(BotLink)
            .where(
                BotLink.actor_type == "user",
                BotLink.user_id == user_id,
                BotLink.revoked_at.is_(None),
            )
            .order_by(BotLink.platform, BotLink.id)
        ).all()
    )


def active_links_for_platform_user(
    session: Session, platform: str, platform_user_id: int
) -> list[BotLink]:
    return list(
        session.scalars(
            select(BotLink)
            .where(
                BotLink.platform == platform,
                BotLink.platform_user_id == platform_user_id,
                BotLink.revoked_at.is_(None),
            )
            .order_by(BotLink.actor_type, BotLink.id)
        ).all()
    )


def revoke_unused_tokens_for_platform_guest(
    session: Session, platform: str, guest_id: int, *, revoked_at: datetime
) -> int:
    result = session.execute(
        update(BotLinkToken)
        .where(
            BotLinkToken.platform == platform,
            BotLinkToken.actor_type == "guest",
            BotLinkToken.guest_id == guest_id,
            BotLinkToken.used_at.is_(None),
            BotLinkToken.revoked_at.is_(None),
        )
        .values(revoked_at=revoked_at)
    )
    return result.rowcount or 0


def revoke_unused_tokens_for_platform_user(
    session: Session, platform: str, user_id: int, *, revoked_at: datetime
) -> int:
    result = session.execute(
        update(BotLinkToken)
        .where(
            BotLinkToken.platform == platform,
            BotLinkToken.actor_type == "user",
            BotLinkToken.user_id == user_id,
            BotLinkToken.used_at.is_(None),
            BotLinkToken.revoked_at.is_(None),
        )
        .values(revoked_at=revoked_at)
    )
    return result.rowcount or 0


def ensure_conversation_for_update(
    session: Session, platform: str, chat_id: int, *, default_expires_at: datetime
) -> BotConversation:
    session.execute(
        pg_insert(BotConversation)
        .values(
            platform=platform,
            chat_id=chat_id,
            state="IDLE",
            payload_json={},
            expires_at=default_expires_at,
        )
        .on_conflict_do_nothing(index_elements=["platform", "chat_id"])
    )
    conversation = conversation_by_chat(session, platform, chat_id, lock=True)
    assert conversation is not None
    return conversation


def reset_conversation_flow(conversation: BotConversation, *, expires_at: datetime) -> None:
    """Reset only FSM fields, preserving link_code rate-limit counters."""
    conversation.state = "IDLE"
    conversation.flow_nonce = None
    conversation.payload_json = {}
    conversation.expires_at = expires_at


def token_by_hash(
    session: Session, token_hash: str, *, lock: bool = False
) -> BotLinkToken | None:
    statement = select(BotLinkToken).where(BotLinkToken.token_hash == token_hash)
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def conversation_by_chat(
    session: Session, platform: str, chat_id: int, *, lock: bool = False
) -> BotConversation | None:
    statement = select(BotConversation).where(
        BotConversation.platform == platform, BotConversation.chat_id == chat_id
    )
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def processed_update_by_id(
    session: Session, platform: str, update_id: int, *, lock: bool = False
) -> BotProcessedUpdate | None:
    statement = select(BotProcessedUpdate).where(
        BotProcessedUpdate.platform == platform,
        BotProcessedUpdate.update_id == update_id,
    )
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def claim_processed_update(
    session: Session,
    *,
    platform: str,
    update_id: int,
    now: datetime,
    reclaim_before: datetime,
) -> str:
    inserted = session.scalar(
        pg_insert(BotProcessedUpdate)
        .values(
            platform=platform,
            update_id=update_id,
            status="processing",
            received_at=now,
            updated_at=now,
        )
        .on_conflict_do_nothing(index_elements=["platform", "update_id"])
        .returning(BotProcessedUpdate.update_id)
    )
    if inserted is not None:
        return "claimed"

    existing = processed_update_by_id(session, platform, update_id, lock=True)
    if existing is None:
        return "in_progress"
    if existing.status in {"processed", "failed_permanent"}:
        return "duplicate_final"
    if existing.status == "processing" and existing.updated_at > reclaim_before:
        return "in_progress"
    existing.status = "processing"
    existing.updated_at = now
    return "claimed"


def finalize_processed_update(
    session: Session,
    *,
    platform: str,
    update_id: int,
    status: str,
    now: datetime,
    last_error: str | None = None,
) -> None:
    row = processed_update_by_id(session, platform, update_id, lock=True)
    if row is None:
        return
    row.status = status
    row.updated_at = now
    row.last_error = last_error[:1000] if last_error else None


def release_processing_update(session: Session, *, platform: str, update_id: int) -> None:
    session.execute(
        delete(BotProcessedUpdate).where(
            BotProcessedUpdate.platform == platform,
            BotProcessedUpdate.update_id == update_id,
            BotProcessedUpdate.status == "processing",
        )
    )


def mark_telegram_processing_reclaimable(session: Session, *, now: datetime) -> int:
    return mark_platform_processing_reclaimable(session, platform="telegram", now=now)


def mark_platform_processing_reclaimable(session: Session, *, platform: str, now: datetime) -> int:
    result = session.execute(
        update(BotProcessedUpdate)
        .where(
            BotProcessedUpdate.platform == platform,
            BotProcessedUpdate.status == "processing",
        )
        .values(updated_at=now - timedelta(seconds=120))
    )
    return result.rowcount or 0


def initial_telegram_poll_offset(session: Session) -> int:
    return initial_platform_poll_offset(session, platform="telegram")


def initial_platform_poll_offset(session: Session, *, platform: str) -> int:
    max_final = session.scalar(
        select(func.max(BotProcessedUpdate.update_id)).where(
            BotProcessedUpdate.platform == platform,
            BotProcessedUpdate.status.in_(("processed", "failed_permanent")),
        )
    )
    return (max_final + 1) if max_final is not None else 0


def outbox_by_dedup_key(
    session: Session, dedup_key: str, *, lock: bool = False
) -> BotOutbox | None:
    statement = select(BotOutbox).where(BotOutbox.dedup_key == dedup_key)
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def outbox_for_update(session: Session, outbox_id: int) -> BotOutbox | None:
    return session.scalar(select(BotOutbox).where(BotOutbox.id == outbox_id).with_for_update())


def insert_outbox_if_absent(
    session: Session,
    *,
    dedup_key: str,
    platform: str,
    bot_link_id: int,
    chat_id: int,
    event_type: str,
    ref_entity_type: str,
    ref_entity_id: int,
    payload_json: dict,
    parent_outbox_id: int | None = None,
    next_retry_at: datetime | None = None,
) -> int | None:
    values: dict = {
        "dedup_key": dedup_key,
        "platform": platform,
        "bot_link_id": bot_link_id,
        "chat_id": chat_id,
        "event_type": event_type,
        "ref_entity_type": ref_entity_type,
        "ref_entity_id": ref_entity_id,
        "parent_outbox_id": parent_outbox_id,
        "payload_json": payload_json,
    }
    if next_retry_at is not None:
        values["next_retry_at"] = next_retry_at
    statement = (
        pg_insert(BotOutbox)
        .values(**values)
        .on_conflict_do_nothing(index_elements=["dedup_key"])
        .returning(BotOutbox.id)
    )
    return session.scalar(statement)


def claim_pending_outbox(
    session: Session,
    *,
    limit: int,
    now: datetime,
    platforms: tuple[str, ...] | None = None,
) -> list[BotOutbox]:
    filters = [
        BotOutbox.status == "pending",
        BotOutbox.next_retry_at <= now,
    ]
    if platforms is not None:
        if not platforms:
            return []
        filters.append(BotOutbox.platform.in_(platforms))
    rows = list(
        session.scalars(
            select(BotOutbox)
            .where(*filters)
            .order_by(BotOutbox.id.asc())
            .with_for_update(skip_locked=True)
            .limit(limit)
        ).all()
    )
    for row in rows:
        row.status = "processing"
        row.updated_at = now
    return rows


def recover_stuck_outbox(session: Session, *, cutoff: datetime, now: datetime) -> int:
    result = session.execute(
        update(BotOutbox)
        .where(
            BotOutbox.status == "processing",
            BotOutbox.updated_at <= cutoff,
        )
        .values(status="pending", next_retry_at=now, updated_at=now)
    )
    return result.rowcount or 0


def cleanup_bot_tables(session: Session, *, now: datetime) -> dict[str, int]:
    updates_cutoff = now - timedelta(days=7)
    latest_telegram_update_id = session.scalar(
        select(func.max(BotProcessedUpdate.update_id)).where(
            BotProcessedUpdate.platform == "telegram",
            BotProcessedUpdate.status.in_(("processed", "failed_permanent")),
        )
    )
    update_filters = [BotProcessedUpdate.received_at < updates_cutoff]
    if latest_telegram_update_id is not None:
        update_filters.append(
            or_(
                BotProcessedUpdate.platform != "telegram",
                BotProcessedUpdate.update_id != latest_telegram_update_id,
            )
        )
    deleted_updates = (
        session.execute(delete(BotProcessedUpdate).where(*update_filters)).rowcount or 0
    )

    conv_cutoff = now - timedelta(hours=24)
    rate_limit_cutoff = now - timedelta(minutes=15)
    deleted_conversations = (
        session.execute(
            delete(BotConversation).where(
                BotConversation.expires_at < conv_cutoff,
                or_(
                    BotConversation.link_code_window_started_at.is_(None),
                    BotConversation.link_code_window_started_at <= rate_limit_cutoff,
                ),
            )
        ).rowcount
        or 0
    )

    outbox_cutoff = now - timedelta(days=30)
    deleted_children = (
        session.execute(
            delete(BotOutbox).where(
                BotOutbox.parent_outbox_id.is_not(None),
                BotOutbox.status.in_(("sent", "skipped")),
                BotOutbox.updated_at < outbox_cutoff,
            )
        ).rowcount
        or 0
    )
    child_alias = aliased(BotOutbox)
    has_child = exists(select(1).where(child_alias.parent_outbox_id == BotOutbox.id))
    deleted_parents = (
        session.execute(
            delete(BotOutbox).where(
                BotOutbox.status.in_(("sent", "skipped")),
                BotOutbox.updated_at < outbox_cutoff,
                ~has_child,
            )
        ).rowcount
        or 0
    )
    return {
        "processed_updates": deleted_updates,
        "conversations": deleted_conversations,
        "outbox": deleted_children + deleted_parents,
    }


def payment_submitted_outboxes(
    session: Session, payment_id: int, *, lock: bool = False
) -> list[BotOutbox]:
    statement = (
        select(BotOutbox)
        .where(
            BotOutbox.event_type == "payment_submitted",
            BotOutbox.ref_entity_type == "payment_submission",
            BotOutbox.ref_entity_id == payment_id,
            BotOutbox.status.in_(("pending", "sent")),
        )
        .order_by(BotOutbox.id)
    )
    if lock:
        statement = statement.with_for_update()
    return list(session.scalars(statement).all())


def add(session: Session, entity: BotEntity) -> None:
    session.add(entity)


def revoke_active_user_links(
    session: Session, user_id: int, *, revoked_at: datetime, reason: str
) -> list[BotLink]:
    links = list(
        session.scalars(
            select(BotLink)
            .where(
                BotLink.actor_type == "user",
                BotLink.user_id == user_id,
                BotLink.revoked_at.is_(None),
            )
            .order_by(BotLink.id)
            .with_for_update()
        ).all()
    )
    for link in links:
        link.revoked_at = revoked_at
        link.revoked_reason = reason
    return links


def revoke_unused_user_tokens(
    session: Session, user_id: int, *, revoked_at: datetime
) -> int:
    result = session.execute(
        update(BotLinkToken)
        .where(
            BotLinkToken.actor_type == "user",
            BotLinkToken.user_id == user_id,
            BotLinkToken.used_at.is_(None),
            BotLinkToken.revoked_at.is_(None),
        )
        .values(revoked_at=revoked_at)
    )
    return result.rowcount or 0


def revoke_active_guest_links(
    session: Session, guest_id: int, *, revoked_at: datetime, reason: str
) -> list[BotLink]:
    links = list(
        session.scalars(
            select(BotLink)
            .where(
                BotLink.actor_type == "guest",
                BotLink.guest_id == guest_id,
                BotLink.revoked_at.is_(None),
            )
            .order_by(BotLink.id)
            .with_for_update()
        ).all()
    )
    for link in links:
        link.revoked_at = revoked_at
        link.revoked_reason = reason
    return links


def revoke_unused_guest_tokens(
    session: Session, guest_id: int, *, revoked_at: datetime
) -> int:
    result = session.execute(
        update(BotLinkToken)
        .where(
            BotLinkToken.actor_type == "guest",
            BotLinkToken.guest_id == guest_id,
            BotLinkToken.used_at.is_(None),
            BotLinkToken.revoked_at.is_(None),
        )
        .values(revoked_at=revoked_at)
    )
    return result.rowcount or 0


def flush(session: Session) -> None:
    session.flush()
