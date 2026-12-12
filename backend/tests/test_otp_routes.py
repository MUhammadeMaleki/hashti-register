from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker
from test_management import write_headers

from app.core.config import Settings
from app.main import create_app
from app.models import Event, EventCharge, Registration
from app.services.kavenegar import KavenegarClient, SmsResult

ORIGIN = "http://testserver"
HEADERS = {"Origin": ORIGIN, "Sec-Fetch-Site": "same-origin"}


class FakeProvider:
    code = ""

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        pass

    def send_otp(self, *, receptor: str, token: str, template: str) -> SmsResult:
        assert receptor.startswith("09") and template == "hashti"
        self.code = token
        return SmsResult(message_id="123", provider_status=1)


def test_otp_http_unknown_phone_completes_account_without_password(db_session, monkeypatch):
    settings = Settings(
        _env_file=None,
        database_url=Settings().database_url,
        auth_secret=SecretStr("a" * 64),
        public_origin=ORIGIN,
        otp_enabled=True,
        otp_secret=SecretStr("b" * 64),
        kavenegar_api_key=SecretStr("fake-key"),
        kavenegar_otp_template="hashti",
        argon2_memory_cost=8192,
        argon2_time_cost=1,
        argon2_parallelism=1,
    )
    fake = FakeProvider()
    monkeypatch.setattr(
        KavenegarClient,
        "from_otp_settings",
        classmethod(lambda _cls, _settings: fake),
    )
    phone = "091" + str(uuid4().int)[-8:]
    with TestClient(create_app(settings), base_url=ORIGIN, client=("127.0.0.1", 50000)) as client:
        client.app.state.sessions = sessionmaker(
            bind=db_session.connection(), join_transaction_mode="create_savepoint"
        )
        assert client.get("/api/auth/guest/otp/availability").json() == {"enabled": True}
        blocked = client.post(
            "/api/auth/guest/register",
            headers=HEADERS,
            json={
                "phone": phone,
                "first_name": "تست",
                "last_name": "هشتی",
                "password": "long-password-123",
            },
        )
        assert blocked.status_code == 403 and blocked.json()["detail"] == "otp_required"
        requested = client.post(
            "/api/auth/guest/otp/request",
            headers=HEADERS,
            json={"phone": phone, "purpose": "access"},
        )
        assert requested.status_code == 200
        assert requested.json()["challenge_id"]
        verified = client.post(
            "/api/auth/guest/otp/verify",
            headers=HEADERS,
            json={
                "challenge_id": requested.json()["challenge_id"],
                "phone": phone,
                "purpose": "access",
                "code": fake.code,
            },
        )
        assert verified.status_code == 200
        assert verified.json()["status"] == "complete_profile"
        completed = client.post(
            "/api/auth/guest/account/complete",
            headers=HEADERS,
            json={"first_name": "تست", "last_name": "هشتی"},
        )
        assert completed.status_code == 200
        assert completed.json()["status"] == "authenticated"
        assert client.get("/api/auth/session").status_code == 200
        event = Event(event_number=891, title="مسیر OTP", registration_status="open", entry_fee=100)
        db_session.add(event)
        db_session.flush()
        event_id = event.id
        db_session.commit()
        registered = client.post(
            f"/api/public/events/{event_id}/register",
            headers=write_headers(client),
            json={"request_id": str(uuid4()), "companions": []},
        )
        assert registered.status_code == 200, registered.text
        assert registered.json()["self"]["status"] == "created"
        assert db_session.scalar(select(func.count()).select_from(Registration)) == 1
        assert db_session.scalar(select(func.count()).select_from(EventCharge)) == 1
        assert (
            client.post(
                "/api/auth/guest/account/complete",
                headers=HEADERS,
                json={"first_name": "تکرار", "last_name": "تست"},
            ).status_code
            == 401
        )
