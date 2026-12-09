"""Kavenegar's documented wire contract, with no external requests."""

from urllib.parse import parse_qs

import httpx
import pytest

from app.services.kavenegar import KavenegarClient, KavenegarError


def _response(*, status=200, entries=None):
    return httpx.Response(status, json={
        "return": {"status": status, "message": "test"},
        "entries": entries if entries is not None else [],
    })


def test_send_uses_post_personal_message_localid_and_status_endpoints():
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.path.endswith("/send.json"):
            data = parse_qs(request.content.decode())
            assert data == {
                "receptor": ["09123456780"],
                "message": ["صورتحساب هشتی ۱: https://example.org"],
                "localid": ["42"],
                "sender": ["10004346"],
            }
            return _response(entries=[{"messageid": 88, "status": 1}])
        if request.url.path.endswith("/status.json"):
            assert parse_qs(request.content.decode()) == {"messageid": ["88"]}
            return _response(entries=[{"messageid": 88, "status": 10}])
        assert request.url.path.endswith("/statuslocalmessageid.json")
        assert parse_qs(request.content.decode()) == {"localid": ["42"]}
        return _response(entries=[{"localid": "42", "messageid": 88, "status": 4}])

    with KavenegarClient(
        api_key="fake-private-key", sender="10004346",
        transport=httpx.MockTransport(handler),
    ) as client:
        sent = client.send_sms(
            local_id=42, receptor="09123456780",
            message="صورتحساب هشتی ۱: https://example.org",
        )
        assert (sent.message_id, sent.provider_status) == ("88", 1)
        assert client.get_status(message_id="88").provider_status == 10
        assert client.get_status(local_id=42).provider_status == 4
    assert len(requests) == 3
    assert all(request.method == "POST" for request in requests)
    assert all(request.url.scheme == "https" for request in requests)


@pytest.mark.parametrize("code,uncertain", [(420, False), (418, False), (409, True)])
def test_provider_errors_are_codes_without_key_or_message_body(code, uncertain):
    with KavenegarClient(
        api_key="fake-private-key",
        transport=httpx.MockTransport(lambda request: _response(status=code)),
    ) as client:
        with pytest.raises(KavenegarError) as caught:
            client.send_sms(local_id=7, receptor="09123456780", message="https://test.org")
    assert caught.value.code == f"sms_api_{code}"
    assert caught.value.uncertain is uncertain
    assert "fake-private-key" not in str(caught.value)
    assert "https://test.org" not in str(caught.value)


def test_malformed_and_mismatched_results_never_claim_delivery():
    with KavenegarClient(
        api_key="fake-private-key",
        transport=httpx.MockTransport(lambda request: _response(
            entries=[{"messageid": 1, "status": 10}],
        )),
    ) as client:
        with pytest.raises(KavenegarError) as caught:
            client.get_status(message_id="2")
        assert caught.value.code == "sms_status_mismatch"
        with pytest.raises(KavenegarError) as caught:
            client.get_status(local_id=7)
        assert caught.value.code == "sms_local_id_mismatch"
    with KavenegarClient(
        api_key="fake-private-key",
        transport=httpx.MockTransport(lambda request: httpx.Response(200, text="oops")),
    ) as client:
        with pytest.raises(KavenegarError) as caught:
            client.send_sms(local_id=7, receptor="09123456780", message="test")
        assert caught.value.uncertain is True


def test_network_timeout_is_ambiguous_without_exposing_url():
    def timeout(_request):
        raise httpx.ReadTimeout("fake-private-key should remain secret")

    with KavenegarClient(
        api_key="fake-private-key", transport=httpx.MockTransport(timeout),
    ) as client:
        with pytest.raises(KavenegarError) as caught:
            client.send_sms(local_id=7, receptor="09123456780", message="test")
    assert caught.value.code == "sms_network_unknown"
    assert caught.value.uncertain is True
    assert "fake-private-key" not in str(caught.value)
