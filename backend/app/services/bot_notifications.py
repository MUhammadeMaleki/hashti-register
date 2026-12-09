from typing import Literal

from sqlalchemy.orm import Session

from app.models import BotOutbox, Event, Guest, PaymentSubmission
from app.repositories import bot as bot_repo
from app.repositories import registrations as registrations_repo


def queue_registration_batch(
    session: Session,
    *,
    event: Event,
    batch_id: str,
    source: Literal["public", "telegram", "bale"],
    members: list[dict],
) -> None:
    links = bot_repo.active_staff_links_for_event(session, event.id)
    if not links:
        return
    active_count = registrations_repo.active_event_count(session, event.id)
    for link in links:
        bot_repo.add(
            session,
            BotOutbox(
                dedup_key=f"reg_batch:{batch_id}:{link.id}",
                platform=link.platform,
                bot_link_id=link.id,
                chat_id=link.platform_chat_id,
                event_type="registration_created",
                ref_entity_type="event",
                ref_entity_id=event.id,
                payload_json={
                    "batch_id": batch_id,
                    "event_id": event.id,
                    "event_number": event.event_number,
                    "event_title": event.title,
                    "source": source,
                    "successful_count": len(members),
                    "active_count": active_count,
                    "members": members,
                },
            ),
        )


def queue_payment_submitted(
    session: Session,
    *,
    payment: PaymentSubmission,
    event: Event | None,
    guest: Guest,
) -> None:
    links = bot_repo.active_staff_links_for_event(session, event.id if event else None)
    if not links:
        return
    payload = {
        "payment_id": payment.id,
        "event_id": event.id if event else None,
        "event_number": event.event_number if event else None,
        "event_title": event.title if event else None,
        "guest_id": guest.id,
        "guest_name": f"{guest.first_name} {guest.last_name}",
        "guest_phone": guest.phone,
        "amount": payment.amount,
        "tracking_code": payment.tracking_code,
        "has_image": payment.display_receipt_path is not None,
        "display_receipt_path": payment.display_receipt_path,
        "source": payment.source,
    }
    for link in links:
        bot_repo.add(
            session,
            BotOutbox(
                dedup_key=f"pay_sub:{payment.id}:{link.id}",
                platform=link.platform,
                bot_link_id=link.id,
                chat_id=link.platform_chat_id,
                event_type="payment_submitted",
                ref_entity_type="payment_submission",
                ref_entity_id=payment.id,
                payload_json=dict(payload),
            ),
        )


def queue_payment_reviewed(
    session: Session,
    *,
    payment: PaymentSubmission,
    event: Event | None,
    wallet_balance: int | None,
    settled_amount: int = 0,
    remaining_debt: int | None = None,
) -> None:
    submitted_rows = bot_repo.payment_submitted_outboxes(session, payment.id, lock=True)
    for row in submitted_rows:
        if row.status == "pending":
            row.status = "skipped"
        elif row.status == "sent" and row.sent_message_id is not None:
            bot_repo.add(
                session,
                BotOutbox(
                    dedup_key=f"pay_clear:{payment.id}:{row.id}",
                    platform=row.platform,
                    bot_link_id=row.bot_link_id,
                    chat_id=row.chat_id,
                    event_type="payment_buttons_clear",
                    ref_entity_type="payment_submission",
                    ref_entity_id=payment.id,
                    parent_outbox_id=row.id,
                    payload_json={
                        "payment_id": payment.id,
                        "event_id": payment.event_id,
                        "status": payment.status,
                        "message_id": row.sent_message_id,
                    },
                ),
            )

    guest_links = bot_repo.active_guest_links(session, payment.guest_id)
    if not guest_links:
        return
    payload = {
        "payment_id": payment.id,
        "status": payment.status,
        "amount": payment.amount,
        "tracking_code": payment.tracking_code,
        "event_id": payment.event_id,
        "event_number": event.event_number if event is not None else None,
        "event_title": event.title if event is not None else None,
        "reject_reason": payment.reject_reason,
        "wallet_balance": wallet_balance,
        "settled_amount": settled_amount,
        "remaining_debt": remaining_debt,
    }
    for link in guest_links:
        bot_repo.add(
            session,
            BotOutbox(
                dedup_key=f"pay_reviewed:{payment.id}:{link.id}",
                platform=link.platform,
                bot_link_id=link.id,
                chat_id=link.platform_chat_id,
                event_type="payment_reviewed",
                ref_entity_type="payment_submission",
                ref_entity_id=payment.id,
                payload_json=dict(payload),
            ),
        )
