"""No provider request leaves the test process."""

from uuid import UUID

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.models import AuthOtpChallenge
from app.services.kavenegar import KavenegarClient
from app.services.otp_delivery import send_otp_request

BROWSER = "a" * 64
PHONE = "09123456780"


def configured(**overrides):
    values = dict(
        database_url="postgresql+psycopg://unused@127.0.0.1:1/unused",
        otp_enabled=True,
        otp_secret="ab" * 32,
        kavenegar_api_key="fake-private-key",
        kavenegar_otp_template="HashtiLogin",
        kavenegar_enabled=False,
    )
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_otp_configuration_is_independent_of_bill_sms():
    settings = configured()
    assert settings.kavenegar_enabled is False
    assert settings.otp_enabled is True
    with KavenegarClient.from_otp_settings(
        settings,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={
                    "return": {"status": 200},
                    "entries": [{"messageid": 88, "status": 1}],
                },
            ),
        ),
    ) as client:
        result = client.send_otp(receptor=PHONE, token="012345", template="HashtiLogin")
    assert result.message_id == "88"
    with pytest.raises(ValidationError):
        configured(otp_secret=None)
    with pytest.raises(ValidationError):
        configured(kavenegar_otp_template=None)
    with pytest.raises(ValidationError):
        configured(auth_secret="ab" * 32)
    assert (
        configured(otp_enabled=False, otp_secret="", kavenegar_otp_template="").otp_secret is None
    )


def test_verify_lookup_wire_contract_and_pending_challenge(db_session):
    requests = []

    def handler(request):
        requests.append(request)
        assert request.method == "POST"
        assert request.url.path.endswith("/verify/lookup.json")
        from urllib.parse import parse_qs

        data = parse_qs(request.content.decode())
        assert data["receptor"] == [PHONE]
        assert data["template"] == ["HashtiLogin"]
        assert data["type"] == ["sms"]
        assert len(data["token"][0]) == 6 and data["token"][0].isascii()
        return httpx.Response(
            200,
            json={
                "return": {"status": 200},
                "entries": [{"messageid": 88, "status": 1}],
            },
        )

    settings = configured()
    sessions = sessionmaker(bind=db_session.connection(), join_transaction_mode="create_savepoint")
    with KavenegarClient.from_otp_settings(
        settings,
        transport=httpx.MockTransport(handler),
    ) as client:
        result = send_otp_request(
            sessions,
            settings=settings,
            client=client,
            phone=PHONE,
            purpose="access",
            browser_nonce=BROWSER,
            origin_ip="127.0.0.1",
        )
    assert result.status == "sent" and isinstance(result.challenge_id, UUID)
    challenge = db_session.scalar(
        select(AuthOtpChallenge).where(
            AuthOtpChallenge.id == result.challenge_id,
        )
    )
    assert challenge.status == "sent"
    assert PHONE not in repr(challenge.__dict__)
    assert len(requests) == 1


@pytest.mark.parametrize("provider_status, expected", [(420, "send_failed"), (503, "uncertain")])
def test_provider_failure_has_no_automatic_retry(db_session, provider_status, expected):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(
            provider_status,
            json={
                "return": {"status": provider_status},
                "entries": [],
            },
        )

    settings = configured()
    sessions = sessionmaker(bind=db_session.connection(), join_transaction_mode="create_savepoint")
    with KavenegarClient.from_otp_settings(
        settings,
        transport=httpx.MockTransport(handler),
    ) as client:
        result = send_otp_request(
            sessions,
            settings=settings,
            client=client,
            phone=PHONE,
            purpose="access",
            browser_nonce=BROWSER,
            origin_ip="127.0.0.1",
        )
    assert result.status == expected
    assert len(calls) == 1
    assert "fake-private-key" not in repr(result)
    assert PHONE not in repr(result)
    challenge = db_session.scalar(
        select(AuthOtpChallenge).order_by(AuthOtpChallenge.created_at.desc())
    )
    assert challenge.status == ("failed" if expected == "send_failed" else "uncertain")


def test_rate_limit_blocks_send_without_contacting_provider(db_session):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(
            200,
            json={
                "return": {"status": 200},
                "entries": [{"messageid": 88, "status": 1}],
            },
        )

    settings = configured()
    sessions = sessionmaker(bind=db_session.connection(), join_transaction_mode="create_savepoint")
    with KavenegarClient.from_otp_settings(
        settings,
        transport=httpx.MockTransport(handler),
    ) as client:
        first = send_otp_request(
            sessions,
            settings=settings,
            client=client,
            phone=PHONE,
            purpose="access",
            browser_nonce=BROWSER,
            origin_ip="127.0.0.1",
        )
        second = send_otp_request(
            sessions,
            settings=settings,
            client=client,
            phone=PHONE,
            purpose="access",
            browser_nonce=BROWSER,
            origin_ip="127.0.0.1",
        )
    assert first.status == "sent"
    assert second.status == "rate_limited" and second.retry_after > 0
    assert len(calls) == 1
