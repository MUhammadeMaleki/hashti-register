from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from sqlalchemy import func, select
from test_management import management_environment  # noqa: F401

from app.core.database import build_session_factory
from app.models import (
    AuditLog,
    BotConversation,
    BotLink,
    Guest,
    GuestAccount,
    User,
    Wallet,
)
from app.repositories import bot as bot_repo
from app.services.bot_links import (
    BALE_CODE_ALPHABET,
    BALE_CODE_LENGTH,
    BotLinkError,
    consume_link_code,
    consume_link_token,
    create_and_link_new_guest,
    get_platform_user_links,
    hash_link_token,
    issue_guest_link_token,
    issue_user_link_token,
    link_guest_by_share_contact,
    list_guest_links,
    unlink_by_platform_user,
    unlink_guest_platform,
    unlink_user_platform,
)


def test_share_contact_table_rules_and_new_guest_flow(management_environment):  # noqa: F811
    engine, _ = management_environment
    factory = build_session_factory(engine)
    with factory() as session, session.begin():
        guest_a = Guest(first_name="مهمان", last_name="اول", phone="09120000901")
        guest_b = Guest(first_name="مهمان", last_name="دوم", phone="09120000902")
        disabled_guest = Guest(first_name="مسدود", last_name="مهمان", phone="09120000903")
        session.add_all([guest_a, guest_b, disabled_guest])
        session.flush()
        session.add_all(
            [
                Wallet(guest_id=guest_a.id, balance=0),
                Wallet(guest_id=guest_b.id, balance=0),
                Wallet(guest_id=disabled_guest.id, balance=0),
                GuestAccount(
                    guest_id=disabled_guest.id,
                    phone=disabled_guest.phone,
                    password_hash="hash",
                    is_active=False,
                ),
            ]
        )
        guest_a_id, guest_b_id = guest_a.id, guest_b.id

    with factory() as session:
        # Forwarded or unverified contact must be rejected.
        with pytest.raises(BotLinkError) as mismatch:
            link_guest_by_share_contact(
                session,
                platform="telegram",
                platform_user_id=9101,
                platform_chat_id=9101,
                contact_user_id=9999,
                contact_phone="989120000901",
            )
        assert mismatch.value.code == "contact_owner_mismatch"
        with pytest.raises(BotLinkError) as missing_owner:
            link_guest_by_share_contact(
                session,
                platform="telegram",
                platform_user_id=9101,
                platform_chat_id=9101,
                contact_user_id=None,
                contact_phone="989120000901",
            )
        assert missing_owner.value.code == "contact_owner_mismatch"

        # Disabled web account blocks Share Contact linking.
        with pytest.raises(BotLinkError) as inactive:
            link_guest_by_share_contact(
                session,
                platform="telegram",
                platform_user_id=9109,
                platform_chat_id=9109,
                contact_user_id=9109,
                contact_phone="09120000903",
            )
        assert inactive.value.code == "account_inactive"

        # Free profile + free Telegram user -> linked.
        linked = link_guest_by_share_contact(
            session,
            platform="telegram",
            platform_user_id=9101,
            platform_chat_id=19101,
            contact_user_id=9101,
            contact_phone="989120000901",
        )
        assert linked.status == "linked"
        assert linked.link is not None
        assert linked.link.guest_id == guest_a_id
        assert linked.link.linked_via == "share_contact"

        # Repeating Share Contact from same Telegram account -> idempotent already_linked.
        repeat = link_guest_by_share_contact(
            session,
            platform="telegram",
            platform_user_id=9101,
            platform_chat_id=29101,
            contact_user_id=9101,
            contact_phone="+989120000901",
        )
        assert repeat.status == "already_linked"
        assert repeat.link is not None
        assert repeat.link.id == linked.link.id
        assert repeat.link.platform_chat_id == 29101

        # Same guest can also link Bale simultaneously.
        bale_linked = link_guest_by_share_contact(
            session,
            platform="bale",
            platform_user_id=9201,
            platform_chat_id=19201,
            contact_user_id=9201,
            contact_phone="۰۹۱۲۰۰۰۰۹۰۱",
        )
        assert bale_linked.status == "linked"
        assert {item.platform for item in list_guest_links(session, guest_id=guest_a_id)} == {
            "telegram",
            "bale",
        }
        session.rollback()

        # Another Telegram account trying Share Contact on already-linked profile -> rejected.
        with pytest.raises(BotLinkError) as already_taken:
            link_guest_by_share_contact(
                session,
                platform="telegram",
                platform_user_id=9102,
                platform_chat_id=19102,
                contact_user_id=9102,
                contact_phone="09120000901",
            )
        assert already_taken.value.code == "profile_already_linked"

        # Already-linked Telegram account trying Share Contact for another guest -> rejected.
        with pytest.raises(BotLinkError) as platform_busy:
            link_guest_by_share_contact(
                session,
                platform="telegram",
                platform_user_id=9101,
                platform_chat_id=29101,
                contact_user_id=9101,
                contact_phone="09120000902",
            )
        assert platform_busy.value.code == "platform_account_already_linked"

        # Unknown phone does not auto-create profile; returns guest_not_found for confirmation.
        unknown = link_guest_by_share_contact(
            session,
            platform="telegram",
            platform_user_id=9105,
            platform_chat_id=19105,
            contact_user_id=9105,
            contact_phone="989120000999",
        )
        assert unknown.status == "guest_not_found"
        assert unknown.phone == "09120000999"
        assert session.scalar(select(Guest).where(Guest.phone == "09120000999")) is None
        session.rollback()

        # Confirmed new guest creates Guest + zero Wallet + BotLink atomically.
        created = create_and_link_new_guest(
            session,
            platform="telegram",
            platform_user_id=9105,
            platform_chat_id=19105,
            phone="09120000999",
            first_name="تازه‌وارد",
            last_name="هشتی",
        )
        assert created.status == "linked"
        assert created.created_guest is True
        assert created.link is not None
        new_guest = session.get(Guest, created.link.guest_id)
        assert new_guest is not None and new_guest.phone == "09120000999"
        new_wallet = session.scalar(select(Wallet).where(Wallet.guest_id == new_guest.id))
        assert new_wallet is not None and new_wallet.balance == 0
        assert session.get(Guest, guest_b_id) is not None


def test_concurrent_new_guest_confirmation_creates_one_profile(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    gate = Barrier(2)

    def create(platform: str, user_id: int):
        with factory() as session:
            gate.wait()
            result = create_and_link_new_guest(
                session,
                platform=platform,  # type: ignore[arg-type]
                platform_user_id=user_id,
                platform_chat_id=user_id,
                phone="09120000998",
                first_name="هم‌زمان",
                last_name="هشتی",
            )
            assert result.link is not None
            return result.created_guest, result.link.guest_id

    with ThreadPoolExecutor(max_workers=2) as pool:
        telegram = pool.submit(create, "telegram", 9198)
        bale = pool.submit(create, "bale", 9298)
        outcomes = [telegram.result(timeout=15), bale.result(timeout=15)]

    assert sorted(created for created, _ in outcomes) == [False, True]
    assert len({guest_id for _, guest_id in outcomes}) == 1
    guest_id = outcomes[0][1]
    with factory() as session:
        assert session.scalar(
            select(func.count()).select_from(Guest).where(Guest.phone == "09120000998")
        ) == 1
        assert session.scalar(
            select(func.count()).select_from(Wallet).where(Wallet.guest_id == guest_id)
        ) == 1
        assert session.scalar(
            select(func.count()).select_from(BotLink).where(
                BotLink.guest_id == guest_id,
                BotLink.revoked_at.is_(None),
            )
        ) == 2


def test_one_time_token_issuance_replacement_validation_and_concurrency(
    management_environment,  # noqa: F811
):
    engine, _ = management_environment
    factory = build_session_factory(engine)
    with factory() as session, session.begin():
        boss = User(
            username="link-boss",
            full_name="مدیر",
            password_hash="hash",
            role="super_admin",
        )
        secretary = User(
            username="link-sec",
            full_name="دبیر",
            password_hash="hash",
            role="secretary",
        )
        guest_a = Guest(first_name="مهمان", last_name="الف", phone="09120000911")
        guest_b = Guest(first_name="مهمان", last_name="ب", phone="09120000912")
        session.add_all([boss, secretary, guest_a, guest_b])
        session.flush()
        session.add_all(
            [
                Wallet(guest_id=guest_a.id, balance=0),
                Wallet(guest_id=guest_b.id, balance=0),
            ]
        )
        boss_id, secretary_id = boss.id, secretary.id
        guest_a_id, guest_b_id = guest_a.id, guest_b.id

    with factory() as session:
        # Self-service guest token has 10m TTL; admin-issued has 24h TTL and revokes older token.
        first_token = issue_guest_link_token(
            session,
            platform="telegram",
            guest_id=guest_a_id,
            issued_by_type="guest",
            issued_by_id=101,
            bot_username="@hashti_bot",
        )
        bale_token = issue_guest_link_token(
            session,
            platform="bale",
            guest_id=guest_a_id,
            issued_by_type="guest",
            issued_by_id=101,
            bot_username="hashti_bale_bot",
        )
        assert first_token.deep_link == f"https://t.me/hashti_bot?start={first_token.token}"
        assert bale_token.deep_link == f"https://ble.ir/hashti_bale_bot?start={bale_token.token}"
        assert timedelta(minutes=9) < first_token.expires_at - datetime.now(UTC) <= timedelta(
            minutes=10, seconds=5
        )

        admin_token = issue_guest_link_token(
            session,
            platform="telegram",
            guest_id=guest_a_id,
            issued_by_type="user",
            issued_by_id=boss_id,
            is_admin_issued=True,
            bot_username="hashti_bot",
        )
        assert timedelta(hours=23, minutes=59) < admin_token.expires_at - datetime.now(UTC)

        # Previous unused Telegram token is revoked; Bale stays valid; raw token not logged.
        old_row = bot_repo.token_by_hash(session, hash_link_token(first_token.token))
        bale_row = bot_repo.token_by_hash(session, hash_link_token(bale_token.token))
        assert old_row is not None and old_row.revoked_at is not None
        assert bale_row is not None and bale_row.revoked_at is None
        audits = session.scalars(select(AuditLog)).all()
        assert all(admin_token.token not in str(row.after_json) for row in audits)
        session.rollback()

        # Revoked token and wrong-platform token are rejected.
        with pytest.raises(BotLinkError) as revoked_err:
            consume_link_token(
                session,
                platform="telegram",
                raw_token=first_token.token,
                platform_user_id=9201,
                platform_chat_id=19201,
            )
        assert revoked_err.value.code == "token_invalid"
        with pytest.raises(BotLinkError) as wrong_platform:
            consume_link_token(
                session,
                platform="bale",
                raw_token=admin_token.token,
                platform_user_id=9201,
                platform_chat_id=19201,
            )
        assert wrong_platform.value.code == "token_invalid"

        # Consume admin token -> linked with linked_via="admin_token".
        linked = consume_link_token(
            session,
            platform="telegram",
            raw_token=admin_token.token,
            platform_user_id=9201,
            platform_chat_id=19201,
        )
        assert linked.status == "linked"
        assert linked.link is not None
        assert linked.link.linked_via == "admin_token"

        # Reusing consumed token fails.
        with pytest.raises(BotLinkError) as reused:
            consume_link_token(
                session,
                platform="telegram",
                raw_token=admin_token.token,
                platform_user_id=9202,
                platform_chat_id=19202,
            )
        assert reused.value.code == "token_invalid"

        # Same Telegram user consuming a fresh token for same guest -> already_linked & used.
        same_user_token = issue_guest_link_token(
            session,
            platform="telegram",
            guest_id=guest_a_id,
            issued_by_type="guest",
            issued_by_id=101,
        )
        same_res = consume_link_token(
            session,
            platform="telegram",
            raw_token=same_user_token.token,
            platform_user_id=9201,
            platform_chat_id=29201,
        )
        assert same_res.status == "already_linked"
        assert same_res.link is not None and same_res.link.id == linked.link.id

        # Link guest_b to Telegram user 9299 so we can test cross-profile conflict.
        b_token = issue_guest_link_token(
            session,
            platform="telegram",
            guest_id=guest_b_id,
            issued_by_type="user",
            issued_by_id=boss_id,
        )
        assert (
            consume_link_token(
                session,
                platform="telegram",
                raw_token=b_token.token,
                platform_user_id=9299,
                platform_chat_id=19299,
            ).status
            == "linked"
        )

        # Controlled replacement of guest_a: Telegram user 9299 (bound to guest_b) is rejected,
        # and the token stays unused so free Telegram user 9202 can replace 9201.
        replace_token = issue_guest_link_token(
            session,
            platform="telegram",
            guest_id=guest_a_id,
            issued_by_type="user",
            issued_by_id=boss_id,
        )
        with pytest.raises(BotLinkError) as conflict:
            consume_link_token(
                session,
                platform="telegram",
                raw_token=replace_token.token,
                platform_user_id=9299,
                platform_chat_id=19299,
            )
        assert conflict.value.code == "platform_account_already_linked"

        replaced = consume_link_token(
            session,
            platform="telegram",
            raw_token=replace_token.token,
            platform_user_id=9202,
            platform_chat_id=19202,
        )
        assert replaced.status == "replaced"
        assert replaced.replaced_link_id == linked.link.id
        assert replaced.link is not None and replaced.link.platform_user_id == 9202
        old_link = session.get(BotLink, linked.link.id)
        assert old_link.revoked_at is not None and old_link.revoked_reason == "replaced"
        session.rollback()

        # Staff linking, controlled replacement, and inactive check.
        staff_t1 = issue_user_link_token(session, platform="telegram", user_id=secretary_id)
        staff_l1 = consume_link_token(
            session,
            platform="telegram",
            raw_token=staff_t1.token,
            platform_user_id=9301,
            platform_chat_id=19301,
        )
        assert staff_l1.status == "linked"
        staff_t2 = issue_user_link_token(session, platform="telegram", user_id=secretary_id)
        staff_l2 = consume_link_token(
            session,
            platform="telegram",
            raw_token=staff_t2.token,
            platform_user_id=9302,
            platform_chat_id=19302,
        )
        assert staff_l2.status == "replaced"
        assert staff_l2.replaced_link_id == staff_l1.link.id

        # Expired token is rejected.
        exp_token = issue_user_link_token(session, platform="bale", user_id=boss_id)
        with session.begin():
            row = bot_repo.token_by_hash(session, hash_link_token(exp_token.token), lock=True)
            row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        with pytest.raises(BotLinkError) as expired_err:
            consume_link_token(
                session,
                platform="bale",
                raw_token=exp_token.token,
                platform_user_id=9305,
                platform_chat_id=19305,
            )
        assert expired_err.value.code == "token_invalid"

        # Concurrent consumption of the same token succeeds exactly once.
        race_token = issue_user_link_token(session, platform="bale", user_id=boss_id)

    gate = Barrier(2)

    def race_consume(tg_uid: int):
        with factory() as worker_session:
            gate.wait()
            try:
                return consume_link_token(
                    worker_session,
                    platform="bale",
                    raw_token=race_token.token,
                    platform_user_id=tg_uid,
                    platform_chat_id=tg_uid + 10000,
                ).status
            except BotLinkError as error:
                return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(race_consume, 9401)
        f2 = pool.submit(race_consume, 9402)
        outcomes = [f1.result(timeout=15), f2.result(timeout=15)]
    assert sorted(outcomes) == ["linked", "token_invalid"]


def test_dual_role_and_independent_unlink_paths(management_environment):  # noqa: F811
    engine, _ = management_environment
    factory = build_session_factory(engine)
    with factory() as session, session.begin():
        staff = User(
            username="dual-staff",
            full_name="دبیر مهمان",
            password_hash="hash",
            role="secretary",
        )
        guest = Guest(first_name="دبیر", last_name="مهمان", phone="09120000921")
        session.add_all([staff, guest])
        session.flush()
        session.add(Wallet(guest_id=guest.id, balance=0))
        staff_id, guest_id = staff.id, guest.id

    with factory() as session:
        # Same Telegram account links as both guest and user.
        guest_res = link_guest_by_share_contact(
            session,
            platform="telegram",
            platform_user_id=9501,
            platform_chat_id=19501,
            contact_user_id=9501,
            contact_phone="09120000921",
        )
        assert guest_res.status == "linked"
        staff_token = issue_user_link_token(session, platform="telegram", user_id=staff_id)
        staff_res = consume_link_token(
            session,
            platform="telegram",
            raw_token=staff_token.token,
            platform_user_id=9501,
            platform_chat_id=19501,
        )
        assert staff_res.status == "linked"

        dual = get_platform_user_links(session, platform="telegram", platform_user_id=9501)
        assert dual.guest_link is not None and dual.user_link is not None
        session.rollback()

        # Unlink guest role only -> staff role stays active.
        unlinked_guest = unlink_by_platform_user(
            session, platform="telegram", platform_user_id=9501, actor_type="guest"
        )
        assert unlinked_guest.revoked_reason == "user_unlinked"
        after_guest = get_platform_user_links(session, platform="telegram", platform_user_id=9501)
        assert after_guest.guest_link is None and after_guest.user_link is not None
        session.rollback()

        # Re-link guest, then unlink user role via web self-service -> guest role stays active.
        assert (
            link_guest_by_share_contact(
                session,
                platform="telegram",
                platform_user_id=9501,
                platform_chat_id=19501,
                contact_user_id=9501,
                contact_phone="09120000921",
            ).status
            == "linked"
        )
        unlinked_staff = unlink_user_platform(session, user_id=staff_id, platform="telegram")
        assert unlinked_staff.revoked_reason == "user_unlinked"
        with pytest.raises(BotLinkError) as missing_staff:
            unlink_user_platform(session, user_id=staff_id, platform="telegram")
        assert missing_staff.value.code == "bot_link_not_found"

        # Admin revoking guest link also revokes pending unused tokens for that platform.
        pending_token = issue_guest_link_token(
            session,
            platform="telegram",
            guest_id=guest_id,
            issued_by_type="user",
            issued_by_id=staff_id,
        )
        admin_revoked = unlink_guest_platform(
            session,
            guest_id=guest_id,
            platform="telegram",
            reason="admin_revoked",
            actor_type="user",
            actor_id=staff_id,
        )
        assert admin_revoked.revoked_reason == "admin_revoked"
        token_row = bot_repo.token_by_hash(session, hash_link_token(pending_token.token))
        assert token_row is not None and token_row.revoked_at is not None
        assert (
            session.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action == "bot_link.revoked")
            )
            == 3
        )


def test_bale_short_code_format_and_persistent_rate_limit(management_environment):  # noqa: F811
    engine, _ = management_environment
    factory = build_session_factory(engine)
    with factory() as session, session.begin():
        guest = Guest(first_name="بله", last_name="کد", phone="09120000931")
        session.add(guest)
        session.flush()
        session.add(Wallet(guest_id=guest.id, balance=0))
        guest_id = guest.id

    with factory() as session:
        issued = issue_guest_link_token(
            session,
            platform="bale",
            guest_id=guest_id,
            issued_by_type="guest",
            issued_by_id=guest_id,
            short_code=True,
            bot_username="hashti_bale",
        )
        assert issued.is_short_code is True
        assert issued.deep_link is None
        assert len(issued.token) == BALE_CODE_LENGTH
        assert all(ch in BALE_CODE_ALPHABET for ch in issued.token)
        assert timedelta(minutes=9) < issued.expires_at - datetime.now(UTC) <= timedelta(
            minutes=10, seconds=5
        )

        # 5 wrong attempts fill the 15-minute window and persist across transactions.
        for attempt in range(5):
            with pytest.raises(BotLinkError) as bad:
                consume_link_code(
                    session,
                    platform="bale",
                    raw_code=f"WRONG00{attempt}",
                    platform_user_id=9601,
                    platform_chat_id=19601,
                )
            assert bad.value.code == "token_invalid"

        # Simulating Cancel / new flow / conversation reset MUST NOT clear rate-limit counters.
        with session.begin():
            conv = bot_repo.conversation_by_chat(session, "bale", 19601, lock=True)
            assert conv is not None
            assert conv.link_code_failed_attempts == 5
            assert conv.link_code_window_started_at is not None
            conv.state = "REG_CONFIRM"
            conv.flow_nonce = "abcd1234"
            conv.payload_json = {"step": 2}
            bot_repo.reset_conversation_flow(
                conv, expires_at=datetime.now(UTC) - timedelta(minutes=5)
            )

        conv_after = bot_repo.conversation_by_chat(session, "bale", 19601)
        assert conv_after is not None
        assert conv_after.state == "IDLE"
        assert conv_after.flow_nonce is None
        assert conv_after.payload_json == {}
        assert conv_after.link_code_failed_attempts == 5
        assert conv_after.link_code_window_started_at is not None
        session.rollback()

        # 6th attempt within 15 minutes is rate-limited even with the real valid code.
        with pytest.raises(BotLinkError) as limited:
            consume_link_code(
                session,
                platform="bale",
                raw_code=issued.token,
                platform_user_id=9601,
                platform_chat_id=19601,
            )
        assert limited.value.code == "link_code_rate_limited"
        assert limited.value.status == 429
        # Valid token remained unconsumed during lockout.
        token_row = bot_repo.token_by_hash(session, hash_link_token(issued.token))
        assert token_row is not None and token_row.used_at is None
        session.rollback()

        # Once 15 minutes pass, window resets and valid code (case-insensitive) succeeds.
        with session.begin():
            conv = bot_repo.conversation_by_chat(session, "bale", 19601, lock=True)
            conv.link_code_window_started_at = datetime.now(UTC) - timedelta(minutes=16)

        result = consume_link_code(
            session,
            platform="bale",
            raw_code=f"  {issued.token.lower()}  ",
            platform_user_id=9601,
            platform_chat_id=19601,
        )
        assert result.status == "linked"
        assert result.link is not None and result.link.guest_id == guest_id
        conv_reset = session.scalar(
            select(BotConversation).where(
                BotConversation.platform == "bale", BotConversation.chat_id == 19601
            )
        )
        assert conv_reset.link_code_failed_attempts == 0
        assert conv_reset.link_code_window_started_at is None
