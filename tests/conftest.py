from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from order_updates.config import TRACKING_TEMPLATES, Settings, normalize_database_url
from order_updates.main import create_app
from order_updates.models import Base
from order_updates.sentclient import (
    ChannelSnapshot,
    ChannelState,
    MessageSnapshot,
    SendRequest,
    SmsMarket,
)
from order_updates.state import AppState

PASSWORD = "correct horse battery"
WEBHOOK_KEY = b"test-webhook-key-0123456789abcdef"
WEBHOOK_SECRET = "whsec_" + base64.b64encode(WEBHOOK_KEY).decode()
SENT_TEMPLATES = (
    "sent_Order_Confirmed",
    "sent_Order_Shipped",
    "sent_Delivery_Update_3",
    "sent_Delivery_Update_4",
    "sent_Delivery_Confirmation_5",
    "sent_Order_Pick_Up_No_Cta_4",
)
BASE_URL = "https://shop.example.com"
PHONE = "+14155550132"


def all_approved() -> dict[str, str]:
    return dict.fromkeys((*SENT_TEMPLATES, *sorted(TRACKING_TEMPLATES)), "APPROVED")


@dataclass
class FakeGateway:
    sent: list[SendRequest] = field(default_factory=list)
    errors: list[Exception] = field(default_factory=list)
    statuses: dict[str, str] = field(default_factory=all_approved)
    snapshots: dict[str, MessageSnapshot] = field(default_factory=dict)
    status_calls: list[str] = field(default_factory=list)
    channel_snapshot: ChannelSnapshot | Exception = field(
        default_factory=lambda: ChannelSnapshot(
            [SmsMarket("US", "TEN_DLC", "ACTIVE", 1)],
            ChannelState(True, "WhatsApp is active."),
            ChannelState(False, "x"),
        )
    )

    def send(self, request: SendRequest) -> str:
        if self.errors:
            raise self.errors.pop(0)
        self.sent.append(request)
        return f"msg-{len(self.sent)}"

    def status(self, message_id: str) -> MessageSnapshot:
        self.status_calls.append(message_id)
        return self.snapshots.get(message_id, MessageSnapshot(status="queued"))

    def template_statuses(self) -> dict[str, str]:
        return self.statuses

    def channels(self) -> ChannelSnapshot:
        if isinstance(self.channel_snapshot, Exception):
            raise self.channel_snapshot
        return self.channel_snapshot


@dataclass
class Env:
    client: TestClient
    gateway: FakeGateway
    settings: Settings
    state: AppState

    def login(self, password: str | None = None) -> None:
        response = self.client.post("/api/admin/login", json={"password": password or self.settings.admin_password})
        assert response.status_code == 200, response.text

    def order(self, **fields: object) -> dict[str, object]:
        body = {
            "customerName": "Maria Lopez",
            "phone": PHONE,
            "summary": "Two pairs of running socks",
            "carrier": "UPS",
            "channelMode": "auto",
            **fields,
        }
        response = self.client.post("/api/admin/orders", json=body)
        assert response.status_code == 201, response.text
        created: dict[str, object] = response.json()
        return created

    def move(self, order_id: object, status: str, **fields: object) -> object:
        return self.client.post(f"/api/admin/orders/{order_id}/status", json={"status": status, **fields})

    def get(self, order_id: object) -> dict[str, object]:
        response = self.client.get(f"/api/admin/orders/{order_id}")
        assert response.status_code == 200, response.text
        detail: dict[str, object] = response.json()
        return detail

    def webhook(
        self,
        message_id: str,
        status: str,
        *,
        channel: str | None = "sms",
        at: str | None = None,
        reason_code: str | None = None,
        reason: str | None = None,
        body: str | None = None,
        webhook_id: str | None = None,
        timestamp: str | None = None,
        key: bytes = WEBHOOK_KEY,
        raw: str | None = None,
    ) -> object:
        payload: dict[str, object] = {"message_id": message_id, "message_status": status}
        for name, value in (
            ("channel", channel),
            ("updated_at", at),
            ("reason_code", reason_code),
            ("reason", reason),
            ("body", body),
        ):
            if value is not None:
                payload[name] = value
        document = (
            raw
            if raw is not None
            else json.dumps({"field": "message", "event": f"message.{status}", "payload": payload})
        )
        return self.post_signed(document, webhook_id=webhook_id, timestamp=timestamp, key=key)

    def post_signed(
        self,
        document: str,
        *,
        webhook_id: str | None = None,
        timestamp: str | None = None,
        key: bytes = WEBHOOK_KEY,
        prefix: str = "webhook-",
        event_id: str | None = None,
    ) -> object:
        identifier = webhook_id or f"evt_{uuid.uuid4().hex}"
        stamp = timestamp or str(int(time.time()))
        digest = hmac.new(key, f"{identifier}.{stamp}.{document}".encode(), hashlib.sha256).digest()
        headers = {
            f"{prefix}id": identifier,
            f"{prefix}timestamp": stamp,
            f"{prefix}signature": "v1," + base64.b64encode(digest).decode(),
            "content-type": "application/json",
        }
        if prefix == "x-webhook-":
            headers["x-webhook-event-id"] = event_id or f"evt_{uuid.uuid4().hex}"
        return self.client.post("/webhooks/sent", content=document, headers=headers)


def _reset(url: str) -> None:
    engine = create_engine(normalize_database_url(url))
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def make_env(tmp_path: Path) -> Iterator[Callable[..., Env]]:
    created: list[TestClient] = []
    urls: list[str] = []
    external = os.environ.get("TEST_DATABASE_URL", "")

    def build(**overrides: object) -> Env:
        url = external or f"sqlite:///{tmp_path}/orders-{uuid.uuid4().hex}.db"
        if external:
            _reset(url)
        urls.append(url)
        values: dict[str, object] = {
            "database_url": url,
            "admin_password": PASSWORD,
            "sent_dm_api_key": "test-key",
            "sent_dm_webhook_secret": WEBHOOK_SECRET,
            "public_base_url": BASE_URL,
            "business_name": "Maple Street Goods",
            "orders_per_hour_per_ip": 1000,
            **overrides,
        }
        settings = Settings(_env_file=None, **values)  # type: ignore[arg-type]
        gateway = FakeGateway()
        app = create_app(settings, gateway)
        client = TestClient(app, raise_server_exceptions=False)
        client.__enter__()
        created.append(client)
        env = Env(client=client, gateway=gateway, settings=settings, state=app.state.services)
        if settings.admin_password:
            env.login()
        return env

    yield build
    for client in created:
        client.__exit__(None, None, None)
    if external:
        for url in urls:
            _reset(url)


@pytest.fixture
def env(make_env: Callable[..., Env]) -> Env:
    return make_env()
