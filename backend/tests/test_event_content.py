"""Post-event content is independent, public only for active events, and permission-bound."""

from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError
from test_management import ORIGIN, login, management_environment, write_headers  # noqa: F401

from app.core.database import build_session_factory
from app.main import create_app
from app.models import EventContent
from app.schemas.event_content import ReportUpdate, VideoUpdate
from app.seed import bootstrap_admin


def _png(color: str) -> bytes:
    image = Image.new("RGB", (40, 30), color)
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def test_rich_text_and_links_are_strict():
    report = ReportUpdate.model_validate(
        {
            "document": {
                "blocks": [
                    {
                        "type": "heading",
                        "content": [{"text": "شروع", "marks": ["bold"]}],
                    }
                ]
            }
        }
    )
    assert report.document.blocks[0].type == "heading"
    for bad in [
        {"document": {"blocks": [{"type": "script", "content": [{"text": "x"}]}]}},
        {
            "document": {
                "blocks": [
                    {
                        "type": "paragraph",
                        "content": [{"text": "x", "html": "<script>alert(1)</script>"}],
                    }
                ]
            }
        },
        {"audio_url": "javascript:alert(1)"},
        {"document": {"blocks": [{"type": "paragraph", "content": [{"text": "   "}]}]}},
    ]:
        with pytest.raises(ValidationError):
            ReportUpdate.model_validate(bad)
    with pytest.raises(ValidationError):
        VideoUpdate.model_validate({"url": "https://example.com/watch?v=1"})


def test_event_content_endpoints_are_independent(management_environment):  # noqa: F811
    engine, settings = management_environment
    with build_session_factory(engine)() as session:
        bootstrap_admin(session, username="boss", full_name="مدیر", password="boss-password-123")
    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        login(client, "boss", "boss-password-123")
        secretary = client.post(
            "/api/admin/users",
            headers=write_headers(client),
            json={
                "username": "secretary",
                "full_name": "دبیر",
                "password": "secretary-password",
            },
        )
        assert secretary.status_code == 201, secretary.text
        created = client.post(
            "/api/admin/events",
            headers=write_headers(client),
            json={
                "event_number": 1,
                "title": "هشتی تست",
                "secretary_ids": [secretary.json()["id"]],
            },
        )
        assert created.status_code == 201, created.text
        event_id = created.json()["id"]
        path = f"/api/admin/events/{event_id}/content"
        assert client.get(f"/api/public/events/{event_id}").json()["content"]["gallery"] == []

        executive = {
            "media_execution": {"text": "یادداشت رسانه", "quality": "very_good"},
            "media_playback": {"text": "یادداشت پخش", "quality": "good"},
            "participants_quality": {"text": "یادداشت مهمانان", "quality": "average"},
            "conversation_quality": {"text": "یادداشت گفت‌وگو", "quality": "bad"},
            "cafe_quality": {"text": "یادداشت کافه", "quality": "very_bad"},
            "facilitation_quality": {"text": "یادداشت تسهیلگری", "quality": "very_good"},
        }
        saved_executive = client.patch(
            f"/api/admin/events/{event_id}/executive-report",
            headers=write_headers(client), json=executive,
        )
        assert saved_executive.status_code == 200, saved_executive.text
        assert client.get(f"/api/admin/events/{event_id}").json()["executive_report"] == executive
        assert "executive_report" not in client.get(f"/api/public/events/{event_id}").json()
        assert client.patch(
            f"/api/admin/events/{event_id}/executive-report", json=executive,
        ).status_code == 403

        # Legacy 5-box / 3-state saved payload normalizes cleanly on read & re-save.
        with build_session_factory(engine)() as session, session.begin():
            content_row = session.get(EventContent, event_id)
            assert content_row is not None
            content_row.executive_report = {
                "media_execution": {"text": "قدیمی خوب", "quality": "desirable"},
                "media_playback": {"text": "قدیمی بد", "quality": "undesirable"},
                "participants_quality": {"text": "قدیمی وسط", "quality": "average"},
                "conversation_quality": {"text": "", "quality": None},
                "cafe_quality": {"text": "", "quality": None},
            }
        legacy_loaded = client.get(f"/api/admin/events/{event_id}").json()["executive_report"]
        assert legacy_loaded["media_execution"] == {"text": "قدیمی خوب", "quality": "good"}
        assert legacy_loaded["media_playback"] == {"text": "قدیمی بد", "quality": "bad"}
        assert legacy_loaded["facilitation_quality"] == {"text": "", "quality": None}

        report = client.patch(
            f"{path}/report",
            headers=write_headers(client),
            json={
                "title": "گزارش",
                "document": {
                    "blocks": [
                        {"type": "paragraph", "content": [{"text": "متن", "marks": ["highlight"]}]}
                    ]
                },
            },
        )
        assert report.status_code == 200, report.text
        video = client.patch(
            f"{path}/video",
            headers=write_headers(client),
            json={
                "url": "https://youtu.be/abcd",
                "duration_seconds": 90,
            },
        )
        assert video.status_code == 200, video.text
        related = client.post(
            f"{path}/related",
            headers=write_headers(client),
            json={
                "title": "مطالعه",
                "url": "https://example.org/article",
                "summary": "خلاصه",
            },
        )
        assert related.status_code == 201, related.text

        public = client.get(f"/api/public/events/{event_id}").json()["content"]
        assert public["report"]["document"]["blocks"][0]["content"][0]["marks"] == ["highlight"]
        assert public["video"]["url"] == "https://youtu.be/abcd"
        assert len(public["related"]) == 1

        cleared = client.patch(
            f"{path}/report",
            headers=write_headers(client),
            json={
                "title": "",
                "document": {"blocks": []},
            },
        )
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["document"] is None
        assert client.get(f"/api/public/events/{event_id}").json()["content"]["video"]["url"]

        removed = client.delete(
            f"{path}/related/{related.json()['id']}", headers=write_headers(client)
        )
        assert removed.status_code == 204, removed.text
        assert client.get(f"/api/public/events/{event_id}").json()["content"]["related"] == []

        assert client.patch(f"{path}/video", json={"title": "بدون CSRF"}).status_code == 403
        assert (
            client.patch(
                f"{path}/video",
                headers=write_headers(client),
                json={
                    "url": "javascript:alert(1)",
                },
            ).status_code
            == 422
        )

        outsider = client.post(
            "/api/admin/users",
            headers=write_headers(client),
            json={
                "username": "outsider",
                "full_name": "دبیر دیگر",
                "password": "outsider-password",
            },
        )
        assert outsider.status_code == 201
    with TestClient(create_app(settings), base_url=ORIGIN) as other_client:
        login(other_client, "outsider", "outsider-password")
        assert (
            other_client.patch(
                f"{path}/report",
                headers=write_headers(other_client),
                json={
                    "title": "تغییر غیرمجاز",
                },
            ).status_code
            == 403
        )


def test_event_content_images_upload_dedupe_and_delete(management_environment):  # noqa: F811
    engine, settings = management_environment
    with build_session_factory(engine)() as session:
        bootstrap_admin(session, username="boss", full_name="مدیر", password="boss-password-123")
    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        login(client, "boss", "boss-password-123")
        secretary = client.post("/api/admin/users", headers=write_headers(client), json={
            "username": "secretary", "full_name": "دبیر", "password": "secretary-password",
        })
        assert secretary.status_code == 201, secretary.text
        event = client.post(
            "/api/admin/events",
            headers=write_headers(client),
            json={
                "event_number": 1,
                "title": "هشتی تست",
                "secretary_ids": [secretary.json()["id"]],
            },
        )
        assert event.status_code == 201, event.text
        event_id = event.json()["id"]
        base = f"/api/admin/events/{event_id}/content"
        first = _png("red")
        second = _png("blue")
        files = [
            ("images", ("a.png", first, "image/png")),
            ("images", ("b.png", second, "image/png")),
        ]
        uploaded = client.post(f"{base}/gallery", headers=write_headers(client), files=files)
        assert uploaded.status_code == 200, uploaded.text
        assert len(uploaded.json()) == 2
        assert uploaded.json()[0]["id"] < uploaded.json()[1]["id"]
        repeated = client.post(f"{base}/gallery", headers=write_headers(client), files=files)
        assert repeated.status_code == 200, repeated.text
        assert repeated.json() == uploaded.json()
        image_id = uploaded.json()[0]["id"]
        public_url = f"/api/public/events/{event_id}/content/gallery/{image_id}"
        image = client.get(public_url)
        assert image.status_code == 200
        assert image.headers["content-type"] == "image/jpeg"
        invalid = client.post(
            f"{base}/gallery",
            headers=write_headers(client),
            files=[
                ("images", ("c.png", _png("green"), "image/png")),
                ("images", ("bad.png", b"not an image", "image/png")),
            ],
        )
        assert invalid.status_code == 422
        assert len(client.get(f"/api/public/events/{event_id}").json()["content"]["gallery"]) == 2
        removed = client.delete(f"{base}/gallery/{image_id}", headers=write_headers(client))
        assert removed.status_code == 204, removed.text
        assert client.get(public_url).status_code == 404

        video = client.post(
            f"{base}/video-image",
            headers=write_headers(client),
            files={
                "image": ("video.png", first, "image/png"),
            },
        )
        assert video.status_code == 200, video.text
        assert client.get(f"/api/public/events/{event_id}/content/video-image").status_code == 200
        assert (
            client.delete(f"{base}/video-image", headers=write_headers(client)).status_code == 204
        )
        assert client.get(f"/api/public/events/{event_id}/content/video-image").status_code == 404

        related = client.post(
            f"{base}/related",
            headers=write_headers(client),
            json={
                "title": "مطلب",
                "url": "https://example.org/article",
            },
        )
        assert related.status_code == 201, related.text
        item_id = related.json()["id"]
        related_image = client.post(
            f"{base}/related/{item_id}/image",
            headers=write_headers(client),
            files={"image": ("related.png", second, "image/png")},
        )
        assert related_image.status_code == 200, related_image.text
        related_url = f"/api/public/events/{event_id}/content/related/{item_id}/image"
        assert client.get(related_url).status_code == 200
        assert (
            client.delete(
                f"{base}/related/{item_id}/image", headers=write_headers(client)
            ).status_code
            == 204
        )
        assert client.get(related_url).status_code == 404
