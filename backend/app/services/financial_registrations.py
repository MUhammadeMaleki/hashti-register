"""Read-only rows for the financial table below event attendance."""

from sqlalchemy.orm import Session

from app.repositories import financial_registrations as financial_repo
from app.repositories import payments as payments_repo
from app.services.finance import finance_state_from_totals


def _message_summary(delivery, *, current_value, message_kind: str) -> dict | None:
    if delivery is None:
        return None
    snapshot_value = (
        (delivery.finance_snapshot_json or {}).get("debt") if message_kind == "bill"
        else delivery.survey_url_snapshot if message_kind == "survey" else None
    )
    return {
        "id": delivery.id,
        "kind": delivery.kind,
        "channel": delivery.channel,
        "status": delivery.status,
        "created_at": delivery.created_at.isoformat(),
        "sent_at": delivery.sent_at.isoformat() if delivery.sent_at else None,
        "snapshot_value": snapshot_value,
        "value_changed": snapshot_value != current_value,
    }


def list_financial_registrations(
    session: Session,
    *,
    event_id: int,
    limit: int,
    offset: int,
    filter_by: financial_repo.FinancialFilter,
    message_kind: financial_repo.MessageKind,
) -> dict:
    from app.models import Event

    total, rows = financial_repo.financial_registration_page(
        session,
        event_id=event_id,
        limit=limit,
        offset=offset,
        filter_by=filter_by,
        message_kind=message_kind,
    )
    registration_ids = [registration.id for registration, *_ in rows]
    guest_ids = [guest.id for _, guest, *_ in rows]
    payments_by_guest: dict[int, list[dict]] = {guest_id: [] for guest_id in guest_ids}
    if guest_ids:
        for payment in payments_repo.event_guest_payments(session, event_id, guest_ids):
            payments_by_guest[payment.guest_id].append(
                {
                    "id": payment.id,
                    "amount": payment.amount,
                    "status": payment.status,
                    "created_at": payment.created_at.isoformat(),
                }
            )
    latest_bill = financial_repo.latest_messages(session, registration_ids, "bill")
    latest_survey = financial_repo.latest_messages(session, registration_ids, "survey")
    latest_any = financial_repo.latest_messages(session, registration_ids, "all")
    event = session.get(Event, event_id)
    items = []
    for registration, guest, wallet, charges, discounts, net_settlements in rows:
        state = finance_state_from_totals(
            int(charges), int(discounts), int(net_settlements)
        )
        recent = latest_any.get(registration.id)
        recent_kind = (
            "bill" if recent and recent.kind in {"bill", "combined"}
            else "survey" if recent and recent.kind == "survey" else "custom"
        )
        recent_value = (
            state.debt if recent_kind == "bill" else
            event.survey_url if recent_kind == "survey" else None
        )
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
                "active_discounts": state.active_discounts,
                "active_settlements": state.active_settlements,
                "debt": state.debt,
                "wallet_balance": wallet.balance,
                "event_payments": payments_by_guest[guest.id],
                "last_bill_message": _message_summary(
                    latest_bill.get(registration.id),
                    current_value=state.debt,
                    message_kind="bill",
                ),
                "last_survey_message": _message_summary(
                    latest_survey.get(registration.id),
                    current_value=event.survey_url,
                    message_kind="survey",
                ),
                "last_message": _message_summary(
                    recent, current_value=recent_value, message_kind=recent_kind,
                ),
            }
        )
    return {"items": items, "total": total, "limit": limit, "offset": offset}
