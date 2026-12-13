"""Bot account linking, one-time tokens/codes, Share Contact, replacement, and revocation."""

import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.bot import Platform
from app.models import AuditLog, BotLink, BotLinkToken, Guest, Wallet
from app.repositories import auth as auth_repo
from app.repositories import bot as bot_repo
from app.repositories import guests as guests_repo
from app.repositories import users as users_repo
from app.services.guests import normalize_phone

BotActorType = Literal["guest", "user"]

VALID_PLATFORMS = {"telegram", "bale"}
WEB_TOKEN_TTL = timedelta(minutes=10)
ADMIN_GUEST_TOKEN_TTL = timedelta(hours=24)
BALE_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
BALE_CODE_LENGTH = 8
BALE_CODE_TTL = timedelta(minutes=10)
LINK_CODE_MAX_ATTEMPTS = 5
LINK_CODE_WINDOW = timedelta(minutes=15)
CONVERSATION_TTL = timedelta(minutes=30)


class BotLinkError(Exception):
    def __init__(self, code: str, status: int = 400):
        super().__init__(code)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class BotLinkView:
    id: int
    platform: Platform
    platform_user_id: int
    platform_chat_id: int
    actor_type: BotActorType
    guest_id: int | None
    user_id: int | None
    linked_via: str
    linked_at: datetime
    revoked_at: datetime | None
    revoked_reason: str | None


@dataclass(frozen=True)
class IssuedBotToken:
    token: str
    platform: Platform
    actor_type: BotActorType
    expires_at: datetime
    is_short_code: bool
    deep_link: str | None = None


@dataclass(frozen=True)
class LinkResult:
    status: Literal["linked", "already_linked", "replaced", "guest_not_found"]
    link: BotLinkView | None = None
    replaced_link_id: int | None = None
    phone: str | None = None
    created_guest: bool = False


@dataclass(frozen=True)
class DualRoleLinks:
    guest_link: BotLinkView | None
    user_link: BotLinkView | None


def _to_link_view(link: BotLink) -> BotLinkView:
    return BotLinkView(
        id=link.id,
        platform=link.platform,  # type: ignore[arg-type]
        platform_user_id=link.platform_user_id,
        platform_chat_id=link.platform_chat_id,
        actor_type=link.actor_type,  # type: ignore[arg-type]
        guest_id=link.guest_id,
        user_id=link.user_id,
        linked_via=link.linked_via,
        linked_at=link.linked_at,
        revoked_at=link.revoked_at,
        revoked_reason=link.revoked_reason,
    )


def _validate_platform(platform: str) -> Platform:
    if platform not in VALID_PLATFORMS:
        raise BotLinkError("invalid_platform", 422)
    return platform  # type: ignore[return-value]


def hash_link_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_bale_link_code() -> str:
    return "".join(secrets.choice(BALE_CODE_ALPHABET) for _ in range(BALE_CODE_LENGTH))


def build_deep_link(platform: Platform, bot_username: str | None, raw_token: str) -> str | None:
    if not bot_username:
        return None
    username = bot_username.strip().lstrip("@")
    if not username:
        return None
    base = "https://t.me" if platform == "telegram" else "https://ble.ir"
    return f"{base}/{username}?start={raw_token}"


def normalize_contact_phone(raw_phone: str) -> str:
    digits = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    cleaned = re.sub(r"[\s\-()]", "", raw_phone.translate(digits))
    if cleaned.startswith("0098") and len(cleaned) == 14:
        cleaned = "+98" + cleaned[4:]
    elif cleaned.startswith("98") and len(cleaned) == 12:
        cleaned = "+" + cleaned
    try:
        return normalize_phone(cleaned)
    except ValueError:
        raise BotLinkError("invalid_phone", 422) from None


def _audit_link_revoked(
    session: Session,
    *,
    link: BotLink,
    now: datetime,
    reason: str,
    actor_type: str,
    actor_id: int | None,
) -> None:
    target_key = "user_id" if link.actor_type == "user" else "guest_id"
    target_id = link.user_id if link.actor_type == "user" else link.guest_id
    session.add(
        AuditLog(
            actor_type=actor_type,
            actor_id=actor_id,
            action="bot_link.revoked",
            entity_type="bot_link",
            entity_id=link.id,
            before_json={"revoked_at": None},
            after_json={"revoked_at": now.isoformat(), "revoked_reason": reason},
            metadata_json={
                "channel": link.platform,
                "bot_link_id": link.id,
                "platform_user_id": link.platform_user_id,
                "target_actor_type": link.actor_type,
                target_key: target_id,
                "reason": reason,
            },
        )
    )


def _audit_link_created(
    session: Session,
    *,
    link: BotLink,
    actor_type: str,
    actor_id: int | None,
    replaced_link_id: int | None = None,
) -> None:
    metadata: dict = {
        "channel": link.platform,
        "bot_link_id": link.id,
        "platform_user_id": link.platform_user_id,
        "linked_via": link.linked_via,
        "target_actor_type": link.actor_type,
    }
    if replaced_link_id is not None:
        metadata["replaced_link_id"] = replaced_link_id
    session.add(
        AuditLog(
            actor_type=actor_type,
            actor_id=actor_id,
            action="bot_link.linked",
            entity_type="bot_link",
            entity_id=link.id,
            after_json={
                "platform": link.platform,
                "actor_type": link.actor_type,
                "guest_id": link.guest_id,
                "user_id": link.user_id,
                "linked_via": link.linked_via,
            },
            metadata_json=metadata,
        )
    )


def revoke_user_bot_access(
    session: Session,
    *,
    user_id: int,
    reason: str,
    actor_type: str = "system",
    actor_id: int | None = None,
) -> tuple[int, int]:
    now = datetime.now(UTC)
    links = bot_repo.revoke_active_user_links(session, user_id, revoked_at=now, reason=reason)
    tokens_revoked = bot_repo.revoke_unused_user_tokens(session, user_id, revoked_at=now)
    for link in links:
        _audit_link_revoked(
            session,
            link=link,
            now=now,
            reason=reason,
            actor_type=actor_type,
            actor_id=actor_id,
        )
    return len(links), tokens_revoked


def revoke_guest_bot_access(
    session: Session,
    *,
    guest_id: int,
    reason: str,
    actor_type: str = "system",
    actor_id: int | None = None,
) -> tuple[int, int]:
    now = datetime.now(UTC)
    links = bot_repo.revoke_active_guest_links(session, guest_id, revoked_at=now, reason=reason)
    tokens_revoked = bot_repo.revoke_unused_guest_tokens(session, guest_id, revoked_at=now)
    for link in links:
        _audit_link_revoked(
            session,
            link=link,
            now=now,
            reason=reason,
            actor_type=actor_type,
            actor_id=actor_id,
        )
    return len(links), tokens_revoked


def list_guest_links(session: Session, *, guest_id: int) -> list[BotLinkView]:
    return [_to_link_view(link) for link in bot_repo.active_links_for_guest(session, guest_id)]


def list_user_links(session: Session, *, user_id: int) -> list[BotLinkView]:
    return [_to_link_view(link) for link in bot_repo.active_links_for_user(session, user_id)]


def get_platform_user_links(
    session: Session, *, platform: Platform, platform_user_id: int
) -> DualRoleLinks:
    _validate_platform(platform)
    links = bot_repo.active_links_for_platform_user(session, platform, platform_user_id)
    guest_link = next((_to_link_view(item) for item in links if item.actor_type == "guest"), None)
    user_link = next((_to_link_view(item) for item in links if item.actor_type == "user"), None)
    return DualRoleLinks(guest_link=guest_link, user_link=user_link)


def issue_guest_link_token(
    session: Session,
    *,
    platform: Platform,
    guest_id: int,
    issued_by_type: Literal["guest", "user"],
    issued_by_id: int,
    is_admin_issued: bool = False,
    short_code: bool = False,
    bot_username: str | None = None,
) -> IssuedBotToken:
    validated_platform = _validate_platform(platform)
    now = datetime.now(UTC)
    raw_token = generate_bale_link_code() if short_code else secrets.token_urlsafe(32)
    ttl = (
        BALE_CODE_TTL
        if short_code
        else (ADMIN_GUEST_TOKEN_TTL if is_admin_issued else WEB_TOKEN_TTL)
    )
    expires_at = now + ttl
    with session.begin():
        guest = guests_repo.guest_for_update(session, guest_id)
        if guest is None:
            raise BotLinkError("guest_not_found", 404)
        account = auth_repo.guest_account_by_guest_id(session, guest_id)
        if account is not None and not account.is_active:
            raise BotLinkError("account_inactive", 403)
        bot_repo.revoke_unused_tokens_for_platform_guest(
            session, validated_platform, guest_id, revoked_at=now
        )
        token_row = BotLinkToken(
            token_hash=hash_link_token(raw_token),
            platform=validated_platform,
            actor_type="guest",
            guest_id=guest_id,
            issued_by_type=issued_by_type,
            issued_by_id=issued_by_id,
            expires_at=expires_at,
        )
        bot_repo.add(session, token_row)
        bot_repo.flush(session)
        session.add(
            AuditLog(
                actor_type=issued_by_type,
                actor_id=issued_by_id,
                action="bot_link.token_issued",
                entity_type="bot_link_token",
                entity_id=token_row.id,
                after_json={
                    "platform": validated_platform,
                    "actor_type": "guest",
                    "guest_id": guest_id,
                    "expires_at": expires_at.isoformat(),
                    "is_short_code": short_code,
                },
                metadata_json={"channel": "web", "platform": validated_platform},
            )
        )
    deep_link = None if short_code else build_deep_link(validated_platform, bot_username, raw_token)
    return IssuedBotToken(
        token=raw_token,
        platform=validated_platform,
        actor_type="guest",
        expires_at=expires_at,
        is_short_code=short_code,
        deep_link=deep_link,
    )


def issue_user_link_token(
    session: Session,
    *,
    platform: Platform,
    user_id: int,
    short_code: bool = False,
    bot_username: str | None = None,
) -> IssuedBotToken:
    validated_platform = _validate_platform(platform)
    now = datetime.now(UTC)
    raw_token = generate_bale_link_code() if short_code else secrets.token_urlsafe(32)
    expires_at = now + (BALE_CODE_TTL if short_code else WEB_TOKEN_TTL)
    with session.begin():
        user = users_repo.get_user_for_update(session, user_id)
        if user is None:
            raise BotLinkError("user_not_found", 404)
        if not user.is_active:
            raise BotLinkError("account_inactive", 403)
        bot_repo.revoke_unused_tokens_for_platform_user(
            session, validated_platform, user_id, revoked_at=now
        )
        token_row = BotLinkToken(
            token_hash=hash_link_token(raw_token),
            platform=validated_platform,
            actor_type="user",
            user_id=user_id,
            issued_by_type="user",
            issued_by_id=user_id,
            expires_at=expires_at,
        )
        bot_repo.add(session, token_row)
        bot_repo.flush(session)
        session.add(
            AuditLog(
                actor_type="user",
                actor_id=user_id,
                action="bot_link.token_issued",
                entity_type="bot_link_token",
                entity_id=token_row.id,
                after_json={
                    "platform": validated_platform,
                    "actor_type": "user",
                    "user_id": user_id,
                    "expires_at": expires_at.isoformat(),
                    "is_short_code": short_code,
                },
                metadata_json={"channel": "web", "platform": validated_platform},
            )
        )
    deep_link = None if short_code else build_deep_link(validated_platform, bot_username, raw_token)
    return IssuedBotToken(
        token=raw_token,
        platform=validated_platform,
        actor_type="user",
        expires_at=expires_at,
        is_short_code=short_code,
        deep_link=deep_link,
    )


def _consume_locked_token(
    session: Session,
    *,
    platform: Platform,
    token_hash: str,
    platform_user_id: int,
    platform_chat_id: int,
    now: datetime,
) -> LinkResult:
    token = bot_repo.token_by_hash(session, token_hash, lock=True)
    if (
        token is None
        or token.platform != platform
        or token.used_at is not None
        or token.revoked_at is not None
        or token.expires_at <= now
    ):
        raise BotLinkError("token_invalid", 400)

    if token.actor_type == "user":
        assert token.user_id is not None
        user = users_repo.get_user_for_update(session, token.user_id)
        if user is None or not user.is_active:
            raise BotLinkError("account_inactive", 403)
        existing_platform_link = bot_repo.active_link_for_platform_user(
            session, platform, platform_user_id, "user", lock=True
        )
        existing_target_link = bot_repo.active_link_for_user(
            session, platform, token.user_id, lock=True
        )
        if existing_platform_link is not None and existing_platform_link.user_id != token.user_id:
            raise BotLinkError("platform_account_already_linked", 409)
        if (
            existing_target_link is not None
            and existing_target_link.platform_user_id == platform_user_id
        ):
            existing_target_link.platform_chat_id = platform_chat_id
            token.used_at = now
            return LinkResult(status="already_linked", link=_to_link_view(existing_target_link))
        replaced_link_id = None
        if existing_target_link is not None:
            existing_target_link.revoked_at = now
            existing_target_link.revoked_reason = "replaced"
            replaced_link_id = existing_target_link.id
            bot_repo.flush(session)
            _audit_link_revoked(
                session,
                link=existing_target_link,
                now=now,
                reason="replaced",
                actor_type="user",
                actor_id=token.user_id,
            )
        new_link = BotLink(
            platform=platform,
            platform_user_id=platform_user_id,
            platform_chat_id=platform_chat_id,
            actor_type="user",
            user_id=token.user_id,
            linked_via="web_token",
        )
        bot_repo.add(session, new_link)
        bot_repo.flush(session)
        token.used_at = now
        _audit_link_created(
            session,
            link=new_link,
            actor_type="user",
            actor_id=token.user_id,
            replaced_link_id=replaced_link_id,
        )
        return LinkResult(
            status="replaced" if replaced_link_id is not None else "linked",
            link=_to_link_view(new_link),
            replaced_link_id=replaced_link_id,
        )

    assert token.guest_id is not None
    guest = guests_repo.guest_for_update(session, token.guest_id)
    if guest is None:
        raise BotLinkError("guest_not_found", 404)
    account = auth_repo.guest_account_by_guest_id(session, token.guest_id)
    if account is not None and not account.is_active:
        raise BotLinkError("account_inactive", 403)
    existing_platform_link = bot_repo.active_link_for_platform_user(
        session, platform, platform_user_id, "guest", lock=True
    )
    existing_target_link = bot_repo.active_link_for_guest(
        session, platform, token.guest_id, lock=True
    )
    if existing_platform_link is not None and existing_platform_link.guest_id != token.guest_id:
        raise BotLinkError("platform_account_already_linked", 409)
    if (
        existing_target_link is not None
        and existing_target_link.platform_user_id == platform_user_id
    ):
        existing_target_link.platform_chat_id = platform_chat_id
        token.used_at = now
        return LinkResult(status="already_linked", link=_to_link_view(existing_target_link))
    replaced_link_id = None
    if existing_target_link is not None:
        existing_target_link.revoked_at = now
        existing_target_link.revoked_reason = "replaced"
        replaced_link_id = existing_target_link.id
        bot_repo.flush(session)
        _audit_link_revoked(
            session,
            link=existing_target_link,
            now=now,
            reason="replaced",
            actor_type="bot_guest",
            actor_id=token.guest_id,
        )
    linked_via = "admin_token" if token.issued_by_type == "user" else "web_token"
    new_link = BotLink(
        platform=platform,
        platform_user_id=platform_user_id,
        platform_chat_id=platform_chat_id,
        actor_type="guest",
        guest_id=token.guest_id,
        linked_via=linked_via,
    )
    bot_repo.add(session, new_link)
    bot_repo.flush(session)
    token.used_at = now
    _audit_link_created(
        session,
        link=new_link,
        actor_type="bot_guest",
        actor_id=token.guest_id,
        replaced_link_id=replaced_link_id,
    )
    return LinkResult(
        status="replaced" if replaced_link_id is not None else "linked",
        link=_to_link_view(new_link),
        replaced_link_id=replaced_link_id,
    )


def consume_link_token(
    session: Session,
    *,
    platform: Platform,
    raw_token: str,
    platform_user_id: int,
    platform_chat_id: int,
) -> LinkResult:
    validated_platform = _validate_platform(platform)
    cleaned = raw_token.strip()
    if not cleaned:
        raise BotLinkError("token_invalid", 400)
    now = datetime.now(UTC)
    with session.begin():
        return _consume_locked_token(
            session,
            platform=validated_platform,
            token_hash=hash_link_token(cleaned),
            platform_user_id=platform_user_id,
            platform_chat_id=platform_chat_id,
            now=now,
        )


def consume_link_code(
    session: Session,
    *,
    platform: Platform,
    raw_code: str,
    platform_user_id: int,
    platform_chat_id: int,
) -> LinkResult:
    """Consume a short fallback code with persistent 5-attempts/15-min rate limiting."""
    validated_platform = _validate_platform(platform)
    now = datetime.now(UTC)
    normalized = raw_code.strip().upper()
    invalid_error: BotLinkError | None = None
    result: LinkResult | None = None

    with session.begin():
        conversation = bot_repo.ensure_conversation_for_update(
            session,
            validated_platform,
            platform_chat_id,
            default_expires_at=now + CONVERSATION_TTL,
        )
        if (
            conversation.link_code_window_started_at is not None
            and now - conversation.link_code_window_started_at >= LINK_CODE_WINDOW
        ):
            conversation.link_code_failed_attempts = 0
            conversation.link_code_window_started_at = None

        if (
            conversation.link_code_failed_attempts >= LINK_CODE_MAX_ATTEMPTS
            and conversation.link_code_window_started_at is not None
            and now - conversation.link_code_window_started_at < LINK_CODE_WINDOW
        ):
            raise BotLinkError("link_code_rate_limited", 429)

        if not normalized:
            invalid_error = BotLinkError("token_invalid", 400)
        else:
            try:
                result = _consume_locked_token(
                    session,
                    platform=validated_platform,
                    token_hash=hash_link_token(normalized),
                    platform_user_id=platform_user_id,
                    platform_chat_id=platform_chat_id,
                    now=now,
                )
            except BotLinkError as error:
                if error.code != "token_invalid":
                    raise
                invalid_error = error

        if invalid_error is not None:
            if conversation.link_code_window_started_at is None:
                conversation.link_code_window_started_at = now
                conversation.link_code_failed_attempts = 1
            else:
                conversation.link_code_failed_attempts += 1
        else:
            conversation.link_code_failed_attempts = 0
            conversation.link_code_window_started_at = None

    if invalid_error is not None:
        raise invalid_error
    assert result is not None
    return result


def link_guest_by_share_contact(
    session: Session,
    *,
    platform: Platform,
    platform_user_id: int,
    platform_chat_id: int,
    contact_user_id: int | None,
    contact_phone: str,
) -> LinkResult:
    validated_platform = _validate_platform(platform)
    if contact_user_id is None or contact_user_id != platform_user_id:
        raise BotLinkError("contact_owner_mismatch", 403)
    phone = normalize_contact_phone(contact_phone)

    with session.begin():
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"bot-link:{validated_platform}:{platform_user_id}"},
        )
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"guest-phone:{phone}"},
        )
        existing_platform_link = bot_repo.active_link_for_platform_user(
            session, validated_platform, platform_user_id, "guest", lock=True
        )
        guest = guests_repo.guest_by_phone(session, phone, lock=True)
        if guest is None:
            if existing_platform_link is not None:
                raise BotLinkError("platform_account_already_linked", 409)
            return LinkResult(status="guest_not_found", phone=phone)

        account = auth_repo.guest_account_by_guest_id(session, guest.id)
        if account is not None and not account.is_active:
            raise BotLinkError("account_inactive", 403)

        if existing_platform_link is not None and existing_platform_link.guest_id != guest.id:
            raise BotLinkError("platform_account_already_linked", 409)

        existing_guest_link = bot_repo.active_link_for_guest(
            session, validated_platform, guest.id, lock=True
        )
        if existing_guest_link is not None:
            if existing_guest_link.platform_user_id == platform_user_id:
                existing_guest_link.platform_chat_id = platform_chat_id
                return LinkResult(
                    status="already_linked",
                    link=_to_link_view(existing_guest_link),
                    phone=phone,
                )
            raise BotLinkError("profile_already_linked", 409)

        new_link = BotLink(
            platform=validated_platform,
            platform_user_id=platform_user_id,
            platform_chat_id=platform_chat_id,
            actor_type="guest",
            guest_id=guest.id,
            linked_via="share_contact",
        )
        bot_repo.add(session, new_link)
        bot_repo.flush(session)
        _audit_link_created(
            session,
            link=new_link,
            actor_type="bot_guest",
            actor_id=guest.id,
        )
        return LinkResult(status="linked", link=_to_link_view(new_link), phone=phone)


def create_and_link_new_guest(
    session: Session,
    *,
    platform: Platform,
    platform_user_id: int,
    platform_chat_id: int,
    phone: str,
    first_name: str,
    last_name: str,
) -> LinkResult:
    validated_platform = _validate_platform(platform)
    normalized_phone = normalize_contact_phone(phone)
    clean_first = first_name.strip()
    clean_last = last_name.strip()
    if not clean_first or not clean_last or len(clean_first) > 100 or len(clean_last) > 100:
        raise BotLinkError("invalid_guest_name", 422)

    with session.begin():
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"bot-link:{validated_platform}:{platform_user_id}"},
        )
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"guest-phone:{normalized_phone}"},
        )
        existing_platform_link = bot_repo.active_link_for_platform_user(
            session, validated_platform, platform_user_id, "guest", lock=True
        )
        guest = guests_repo.guest_by_phone(session, normalized_phone, lock=True)
        created_guest = guest is None
        if created_guest:
            if existing_platform_link is not None:
                raise BotLinkError("platform_account_already_linked", 409)
            guest = Guest(
                first_name=clean_first,
                last_name=clean_last,
                phone=normalized_phone,
            )
            guests_repo.add(session, guest)
            guests_repo.flush(session)
            guests_repo.add(session, Wallet(guest_id=guest.id, balance=0))
            guests_repo.flush(session)
        else:
            account = auth_repo.guest_account_by_guest_id(session, guest.id)
            if account is not None and not account.is_active:
                raise BotLinkError("account_inactive", 403)
            if existing_platform_link is not None and existing_platform_link.guest_id != guest.id:
                raise BotLinkError("platform_account_already_linked", 409)
            existing_guest_link = bot_repo.active_link_for_guest(
                session, validated_platform, guest.id, lock=True
            )
            if existing_guest_link is not None:
                if existing_guest_link.platform_user_id == platform_user_id:
                    existing_guest_link.platform_chat_id = platform_chat_id
                    return LinkResult(
                        status="already_linked",
                        link=_to_link_view(existing_guest_link),
                        phone=normalized_phone,
                    )
                raise BotLinkError("profile_already_linked", 409)

        new_link = BotLink(
            platform=validated_platform,
            platform_user_id=platform_user_id,
            platform_chat_id=platform_chat_id,
            actor_type="guest",
            guest_id=guest.id,
            linked_via="share_contact",
        )
        bot_repo.add(session, new_link)
        bot_repo.flush(session)
        _audit_link_created(
            session,
            link=new_link,
            actor_type="bot_guest",
            actor_id=guest.id,
        )
        return LinkResult(
            status="linked",
            link=_to_link_view(new_link),
            phone=normalized_phone,
            created_guest=created_guest,
        )


def unlink_by_platform_user(
    session: Session,
    *,
    platform: Platform,
    platform_user_id: int,
    actor_type: BotActorType,
) -> BotLinkView:
    validated_platform = _validate_platform(platform)
    if actor_type not in {"guest", "user"}:
        raise BotLinkError("invalid_actor_type", 422)
    now = datetime.now(UTC)
    with session.begin():
        link = bot_repo.active_link_for_platform_user(
            session, validated_platform, platform_user_id, actor_type, lock=True
        )
        if link is None:
            raise BotLinkError("bot_link_not_found", 404)
        link.revoked_at = now
        link.revoked_reason = "user_unlinked"
        audit_actor_type = "bot_guest" if actor_type == "guest" else "user"
        audit_actor_id = link.guest_id if actor_type == "guest" else link.user_id
        _audit_link_revoked(
            session,
            link=link,
            now=now,
            reason="user_unlinked",
            actor_type=audit_actor_type,
            actor_id=audit_actor_id,
        )
        return _to_link_view(link)


def unlink_guest_platform(
    session: Session,
    *,
    guest_id: int,
    platform: Platform,
    reason: Literal["user_unlinked", "admin_revoked"],
    actor_type: Literal["guest", "user"],
    actor_id: int,
) -> BotLinkView:
    validated_platform = _validate_platform(platform)
    now = datetime.now(UTC)
    with session.begin():
        link = bot_repo.active_link_for_guest(session, validated_platform, guest_id, lock=True)
        if link is None:
            raise BotLinkError("bot_link_not_found", 404)
        link.revoked_at = now
        link.revoked_reason = reason
        if reason == "admin_revoked":
            bot_repo.revoke_unused_tokens_for_platform_guest(
                session, validated_platform, guest_id, revoked_at=now
            )
        _audit_link_revoked(
            session,
            link=link,
            now=now,
            reason=reason,
            actor_type=actor_type,
            actor_id=actor_id,
        )
        return _to_link_view(link)


def unlink_user_platform(
    session: Session,
    *,
    user_id: int,
    platform: Platform,
) -> BotLinkView:
    validated_platform = _validate_platform(platform)
    now = datetime.now(UTC)
    with session.begin():
        link = bot_repo.active_link_for_user(session, validated_platform, user_id, lock=True)
        if link is None:
            raise BotLinkError("bot_link_not_found", 404)
        link.revoked_at = now
        link.revoked_reason = "user_unlinked"
        _audit_link_revoked(
            session,
            link=link,
            now=now,
            reason="user_unlinked",
            actor_type="user",
            actor_id=user_id,
        )
        return _to_link_view(link)
