from __future__ import annotations

import json
import time
from collections.abc import Callable

import pytest
from sqlalchemy import select

from order_updates.models import WebhookEvent
from tests.conftest import WEBHOOK_KEY, Env


def latest(env: Env, order_id: object) -> dict[str, object]:
    found: dict[str, object] = env.get(order_id)["latest"]  # type: ignore[assignment]
    return found


def result(response: object) -> str:
    return response.json()["result"]  # type: ignore[attr-defined,no-any-return]


def test_full_delivery_route_is_recorded(env: Env) -> None:
    order = env.order()
    for status in ("queued", "routed", "sent", "delivered"):
        assert result(env.webhook("msg-1", status, at=f"2026-12-01T10:00:0{len(status) % 9}Z")) == "processed"
    message = latest(env, order["id"])
    assert message["status"] == "delivered"
    assert message["finalChannel"] == "sms"
    assert message["rerouted"] is False


def test_body_of_the_final_channel_is_kept(env: Env) -> None:
    order = env.order()
    env.webhook("msg-1", "delivered", body="Hi Maria, we received your order MSG-10001.")
    assert latest(env, order["id"])["body"] == "Hi Maria, we received your order MSG-10001."


def test_a_reroute_is_visible_and_ends_on_the_second_channel(env: Env) -> None:
    order = env.order()
    steps = [
        ("queued", "whatsapp", "2026-12-01T10:00:00Z"),
        ("routed", "whatsapp", "2026-12-01T10:00:01Z"),
        ("failed", "whatsapp", "2026-12-01T10:00:02Z"),
        ("queued", "sms", "2026-12-01T10:00:03Z"),
        ("routed", "sms", "2026-12-01T10:00:04Z"),
        ("sent", "sms", "2026-12-01T10:00:05Z"),
        ("delivered", "sms", "2026-12-01T10:00:06Z"),
    ]
    for status, channel, at in steps:
        env.webhook("msg-1", status, channel=channel, at=at, reason_code="DELIVERY_007" if status == "failed" else None)
    message = latest(env, order["id"])
    assert message["status"] == "delivered"
    assert message["finalChannel"] == "sms"
    assert message["rerouted"] is True
    assert [a["channel"] + ":" + a["status"] for a in message["attempts"]][:3] == [  # type: ignore[attr-defined]
        "whatsapp:queued",
        "whatsapp:routed",
        "whatsapp:failed",
    ]


def test_late_events_do_not_move_a_delivered_message_backwards(env: Env) -> None:
    order = env.order()
    env.webhook("msg-1", "delivered", at="2026-12-01T10:00:05Z")
    env.webhook("msg-1", "sent", at="2026-12-01T10:00:09Z")
    env.webhook("msg-1", "queued", at="2026-12-01T10:00:10Z")
    assert latest(env, order["id"])["status"] == "delivered"


def test_read_follows_delivered(env: Env) -> None:
    order = env.order()
    env.webhook("msg-1", "delivered", at="2026-12-01T10:00:05Z")
    env.webhook("msg-1", "read", at="2026-12-01T10:00:20Z", channel="whatsapp")
    assert latest(env, order["id"])["status"] == "read"


def test_events_in_any_order_end_at_the_same_status(env: Env) -> None:
    order = env.order()
    events = [
        ("delivered", "2026-12-01T10:00:04Z"),
        ("queued", "2026-12-01T10:00:00Z"),
        ("sent", "2026-12-01T10:00:03Z"),
        ("routed", "2026-12-01T10:00:02Z"),
    ]
    for status, at in events:
        env.webhook("msg-1", status, at=at)
    assert latest(env, order["id"])["status"] == "delivered"


def test_failure_reasons_come_with_a_fix(env: Env) -> None:
    order = env.order()
    env.webhook("msg-1", "failed", reason_code="DELIVERY_003")
    message = latest(env, order["id"])
    assert message["status"] == "failed"
    assert message["reason"]["code"] == "DELIVERY_003"  # type: ignore[index]
    assert message["reason"]["fix"]  # type: ignore[index]


def test_unknown_error_codes_get_a_generic_fix(env: Env) -> None:
    order = env.order()
    env.webhook("msg-1", "failed", reason_code="SOMETHING_999", reason="odd")
    reason = latest(env, order["id"])["reason"]
    assert reason["fix"]  # type: ignore[index]


def test_opt_out_event_marks_the_order(env: Env) -> None:
    order = env.order()
    env.webhook("msg-1", "blocked", reason_code="BUSINESS_004")
    assert env.get(order["id"])["optedOut"] is True


def test_duplicate_events_are_applied_once(env: Env) -> None:
    order = env.order()
    first = env.webhook("msg-1", "sent", webhook_id="evt_same", at="2026-12-01T10:00:00Z")
    again = env.webhook("msg-1", "sent", webhook_id="evt_same", at="2026-12-01T10:00:00Z")
    assert (result(first), result(again)) == ("processed", "duplicate")
    attempts = latest(env, order["id"])["attempts"]
    assert len(attempts) == 1  # type: ignore[arg-type]


def test_events_for_unknown_messages_are_acknowledged(env: Env) -> None:
    response = env.webhook("not-ours", "delivered")
    assert response.status_code == 200  # type: ignore[attr-defined]
    assert result(response) == "unknown_message"


def test_events_that_arrive_before_the_send_returns_are_replayed(env: Env) -> None:
    order = env.order()
    send = env.gateway.send

    def early(request: object) -> str:
        env.webhook("msg-2", "delivered", at="2026-12-01T10:00:09Z")
        return send(request)  # type: ignore[arg-type]

    env.gateway.send = early  # type: ignore[method-assign]
    env.move(order["id"], "shipped")
    assert len(env.gateway.sent) == 2
    shipped = env.get(order["id"])["messages"][1]  # type: ignore[index]
    assert shipped["status"] == "delivered"


def test_a_duplicate_message_id_from_sent_is_reported_not_crashed(env: Env) -> None:
    env.order()
    env.gateway.sent.clear()
    second = env.client.post(
        "/api/admin/orders",
        json={"customerName": "Maria Lopez", "phone": "+14155550132", "summary": "Socks", "carrier": "UPS"},
    )
    assert second.status_code == 201
    assert second.json()["latest"]["status"] == "error"
    assert "saving" in second.json()["latest"]["reason"]["message"]


@pytest.mark.parametrize(
    "document",
    [
        json.dumps({"field": "template", "event": "templates.approved", "payload": {"message_id": "x"}}),
        json.dumps({"field": "message", "event": "message.delivered", "payload": {}}),
        json.dumps({"field": "message", "event": "message.delivered"}),
        json.dumps({"field": "message", "event": "message.mystery", "payload": {"message_id": "msg-1"}}),
        json.dumps(["not", "an", "object"]),
        json.dumps({"field": "message", "event": "message.delivered", "payload": {"message_id": 5}}),
    ],
)
def test_irrelevant_events_are_ignored_without_error(env: Env, document: str) -> None:
    env.order()
    response = env.post_signed(document)
    assert response.status_code == 200  # type: ignore[attr-defined]
    assert result(response) == "ignored"


def test_invalid_json_is_a_400(env: Env) -> None:
    response = env.post_signed("{not json")
    assert response.status_code == 400  # type: ignore[attr-defined]
    assert response.json()["code"] == "bad_json"  # type: ignore[attr-defined]


def test_wrong_key_is_rejected(env: Env) -> None:
    env.order()
    response = env.webhook("msg-1", "delivered", key=b"another-key-another-key-another-key")
    assert response.status_code == 401  # type: ignore[attr-defined]
    assert response.json()["code"] == "bad_signature"  # type: ignore[attr-defined]


def test_stale_and_future_timestamps_are_rejected(env: Env) -> None:
    env.order()
    assert env.webhook("msg-1", "delivered", timestamp=str(int(time.time()) - 400)).status_code == 401  # type: ignore[attr-defined]
    assert env.webhook("msg-1", "delivered", timestamp=str(int(time.time()) + 400)).status_code == 401  # type: ignore[attr-defined]
    assert env.webhook("msg-1", "delivered", timestamp=str(int(time.time()) - 200)).status_code == 200  # type: ignore[attr-defined]


@pytest.mark.parametrize("stamp", ["abc", "nan", "inf", ""])
def test_nonsense_timestamps_are_rejected(env: Env, stamp: str) -> None:
    assert env.webhook("msg-1", "delivered", timestamp=stamp or None).status_code in (200, 401)  # type: ignore[attr-defined]
    if stamp:
        assert env.webhook("msg-1", "delivered", timestamp=stamp).status_code == 401  # type: ignore[attr-defined]


@pytest.mark.parametrize("missing", ["webhook-id", "webhook-timestamp", "webhook-signature"])
def test_missing_headers_are_rejected(env: Env, missing: str) -> None:
    body = json.dumps({"field": "message", "event": "message.delivered", "payload": {"message_id": "msg-1"}})
    headers = {"webhook-id": "evt_1", "webhook-timestamp": str(int(time.time())), "webhook-signature": "v1,abc"}
    del headers[missing]
    assert env.client.post("/webhooks/sent", content=body, headers=headers).status_code == 401


def test_a_tampered_body_is_rejected(env: Env) -> None:
    import base64
    import hashlib
    import hmac

    body = json.dumps({"field": "message", "event": "message.delivered", "payload": {"message_id": "msg-1"}})
    stamp = str(int(time.time()))
    digest = hmac.new(WEBHOOK_KEY, f"evt_1.{stamp}.{body}".encode(), hashlib.sha256).digest()
    headers = {
        "webhook-id": "evt_1",
        "webhook-timestamp": stamp,
        "webhook-signature": "v1," + base64.b64encode(digest).decode(),
    }
    assert env.client.post("/webhooks/sent", content=body.replace("msg-1", "msg-2"), headers=headers).status_code == 401
    assert env.client.post("/webhooks/sent", content=body, headers=headers).status_code == 200


def test_several_signatures_in_one_header_are_accepted(env: Env) -> None:
    import base64
    import hashlib
    import hmac

    body = json.dumps({"field": "message", "event": "message.delivered", "payload": {"message_id": "msg-1"}})
    stamp = str(int(time.time()))
    digest = hmac.new(WEBHOOK_KEY, f"evt_9.{stamp}.{body}".encode(), hashlib.sha256).digest()
    good = "v1," + base64.b64encode(digest).decode()
    headers = {"webhook-id": "evt_9", "webhook-timestamp": stamp, "webhook-signature": f"v1,bogus {good}"}
    assert env.client.post("/webhooks/sent", content=body, headers=headers).status_code == 200


def test_webhook_without_a_secret_is_a_503(make_env: Callable[..., Env]) -> None:
    env = make_env(sent_dm_webhook_secret="")
    response = env.client.post("/webhooks/sent", content="{}", headers={"webhook-id": "a"})
    assert response.status_code == 503
    assert response.json()["code"] == "no_secret"


def test_processing_failure_releases_the_event_so_a_retry_works(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    order = env.order()
    import order_updates.webhooks as hooks

    calls = {"count": 0}
    real = hooks.ingest

    def flaky(*args: object, **kwargs: object) -> bool:
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("database hiccup")
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(hooks, "ingest", flaky)
    first = env.webhook("msg-1", "delivered", webhook_id="evt_retry")
    second = env.webhook("msg-1", "delivered", webhook_id="evt_retry")
    assert first.status_code == 500  # type: ignore[attr-defined]
    assert second.status_code == 200  # type: ignore[attr-defined]
    assert latest(env, order["id"])["status"] == "delivered"


def test_older_x_webhook_headers_are_accepted(env: Env) -> None:
    order = env.order()
    body = json.dumps(
        {"field": "message", "event": "message.delivered", "payload": {"message_id": "msg-1", "channel": "sms"}}
    )
    response = env.post_signed(body, prefix="x-webhook-")
    assert response.status_code == 200  # type: ignore[attr-defined]
    assert latest(env, order["id"])["status"] == "delivered"


def test_standard_headers_win_over_older_ones(env: Env) -> None:
    import base64
    import hashlib
    import hmac

    order = env.order()
    body = json.dumps(
        {"field": "message", "event": "message.delivered", "payload": {"message_id": "msg-1", "channel": "sms"}}
    )
    stamp = str(int(time.time()))
    digest = hmac.new(WEBHOOK_KEY, f"evt_std.{stamp}.{body}".encode(), hashlib.sha256).digest()
    headers = {
        "webhook-id": "evt_std",
        "webhook-timestamp": stamp,
        "webhook-signature": "v1," + base64.b64encode(digest).decode(),
        "x-webhook-id": "evt_other",
        "x-webhook-timestamp": "1",
        "x-webhook-signature": "v1,bogus",
    }
    assert env.client.post("/webhooks/sent", content=body, headers=headers).status_code == 200
    assert latest(env, order["id"])["status"] == "delivered"


def test_older_headers_with_a_wrong_signature_are_rejected(env: Env) -> None:
    env.order()
    body = json.dumps({"field": "message", "event": "message.delivered", "payload": {"message_id": "msg-1"}})
    response = env.post_signed(body, prefix="x-webhook-", key=b"another-key-another-key-another-key")
    assert response.status_code == 401  # type: ignore[attr-defined]


def _body(message_id: str, status: str) -> str:
    return json.dumps({"field": "message", "event": f"message.{status}", "payload": {"message_id": message_id}})


def test_v1_events_from_one_webhook_are_each_stored(env: Env) -> None:
    order = env.order()
    first = env.post_signed(_body("msg-1", "sent"), webhook_id="sub_constant", prefix="x-webhook-", event_id="evt_one")
    second = env.post_signed(
        _body("msg-1", "delivered"), webhook_id="sub_constant", prefix="x-webhook-", event_id="evt_two"
    )
    assert first.json()["result"] != "duplicate"  # type: ignore[attr-defined]
    assert second.json()["result"] != "duplicate"  # type: ignore[attr-defined]
    assert latest(env, order["id"])["status"] == "delivered"
    with env.state.db.session() as session:
        ids = set(session.scalars(select(WebhookEvent.id)))
    assert {"evt_one", "evt_two"} <= ids
    assert "sub_constant" not in ids


def test_v1_repeat_of_the_same_event_id_is_a_duplicate(env: Env) -> None:
    env.order()
    kwargs = {"webhook_id": "sub_constant", "prefix": "x-webhook-", "event_id": "evt_same"}
    first = env.post_signed(_body("msg-1", "delivered"), **kwargs)  # type: ignore[arg-type]
    second = env.post_signed(_body("msg-1", "delivered"), **kwargs)  # type: ignore[arg-type]
    assert first.json()["result"] != "duplicate"  # type: ignore[attr-defined]
    assert second.json()["result"] == "duplicate"  # type: ignore[attr-defined]


def test_v1_without_an_event_id_is_rejected(env: Env) -> None:
    import base64
    import hashlib
    import hmac

    env.order()
    body = _body("msg-1", "delivered")
    stamp = str(int(time.time()))
    digest = hmac.new(WEBHOOK_KEY, f"sub_constant.{stamp}.{body}".encode(), hashlib.sha256).digest()
    headers = {
        "x-webhook-id": "sub_constant",
        "x-webhook-timestamp": stamp,
        "x-webhook-signature": "v1," + base64.b64encode(digest).decode(),
    }
    response = env.client.post("/webhooks/sent", content=body, headers=headers)
    assert response.status_code == 401  # type: ignore[attr-defined]


def test_both_header_sets_use_v2_consistently(env: Env) -> None:
    import base64
    import hashlib
    import hmac

    env.order()
    body = _body("msg-1", "delivered")
    stamp = str(int(time.time()))
    digest = hmac.new(WEBHOOK_KEY, f"evt_v2.{stamp}.{body}".encode(), hashlib.sha256).digest()
    headers = {
        "webhook-id": "evt_v2",
        "webhook-timestamp": stamp,
        "webhook-signature": "v1," + base64.b64encode(digest).decode(),
        "x-webhook-id": "sub_constant",
        "x-webhook-event-id": "evt_v1",
        "x-webhook-timestamp": stamp,
        "x-webhook-signature": "v1,bogus",
    }
    assert env.client.post("/webhooks/sent", content=body, headers=headers).status_code == 200  # type: ignore[attr-defined]
    with env.state.db.session() as session:
        ids = set(session.scalars(select(WebhookEvent.id)))
    assert "evt_v2" in ids
    assert "evt_v1" not in ids
