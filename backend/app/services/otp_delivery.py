"""Send OTP codes through Kavenegar's Verify/Lookup path, outside DB transactions."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.services.guests import normalize_phone
from app.services.kavenegar import (
    DELIVERED_STATUS,
    FAILED_STATUSES,
    PENDING_STATUSES,
    KavenegarClient,
    KavenegarError,
)
from app.services.otp_challenges import issue_challenge, mark_delivery


@dataclass(frozen=True)
class OtpRequestResult:
    status: str
    challenge_id: UUID | None = None
    retry_after: int = 0


def send_otp_request(
    sessions: sessionmaker[Session],
    *,
    settings: Settings,
    client: KavenegarClient,
    phone: str,
    purpose: str,
    browser_nonce: str,
    origin_ip: str,
) -> OtpRequestResult:
    if not settings.otp_enabled or not settings.otp_secret or not settings.kavenegar_otp_template:
        raise ValueError("otp_not_configured")
    secret = bytes.fromhex(settings.otp_secret.get_secret_value())
    normalized = normalize_phone(phone)
    with sessions() as session:
        issued = issue_challenge(
            session,
            phone=normalized,
            purpose=purpose,
            browser_nonce=browser_nonce,
            origin_ip=origin_ip,
            secret=secret,
        )
    if issued.status != "pending":
        return OtpRequestResult(status=issued.status, retry_after=issued.retry_after)
    assert issued.challenge_id is not None and issued.code is not None
    try:
        result = client.send_otp(
            receptor=normalized,
            token=issued.code,
            template=settings.kavenegar_otp_template,
        )
        delivery = (
            "failed"
            if result.provider_status in FAILED_STATUSES
            else "sent"
            if result.provider_status in PENDING_STATUSES | {DELIVERED_STATUS}
            else "uncertain"
        )
    except KavenegarError as error:
        delivery = "uncertain" if error.uncertain else "failed"
    with sessions() as session:
        recorded = mark_delivery(session, challenge_id=issued.challenge_id, status=delivery)
    if not recorded:
        return OtpRequestResult(status="expired")
    return OtpRequestResult(
        status="send_failed" if delivery == "failed" else delivery,
        challenge_id=issued.challenge_id if delivery != "failed" else None,
    )
