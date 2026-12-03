from __future__ import annotations

import logging
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

import sent_dm

from .errors import MissingApiKeyError

log = logging.getLogger("order_updates")

TEMPLATE_CACHE_SECONDS = 5 * 60
REQUEST_TIMEOUT_SECONDS = 15.0
MAX_RETRIES = 2
MAX_TEMPLATES = 2000
DELIVERY_CHANNELS = frozenset({"sms", "mms", "whatsapp", "rcs"})


@dataclass(frozen=True)
class SendRequest:
    to: str
    template: str
    parameters: dict[str, str]
    idempotency_key: str
    channel: str | None = None
    scheduled_at: datetime | None = None


@dataclass(frozen=True)
class SnapshotEvent:
    status: str
    at: datetime
    reason_code: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class MessageSnapshot:
    status: str
    channel: str | None = None
    body: str | None = None
    reason_code: str | None = None
    reason: str | None = None
    events: list[SnapshotEvent] = field(default_factory=list)


@dataclass(frozen=True)
class SmsMarket:
    country: str
    number_type: str
    status: str
    active_numbers: int


@dataclass(frozen=True)
class ChannelState:
    ready: bool
    detail: str


@dataclass(frozen=True)
class ChannelSnapshot:
    sms_markets: list[SmsMarket]
    whatsapp: ChannelState
    rcs: ChannelState
    onboarded: bool | None = None


class SentGateway(Protocol):
    def send(self, request: SendRequest) -> str: ...

    def status(self, message_id: str) -> MessageSnapshot: ...

    def template_statuses(self) -> dict[str, str]: ...

    def channels(self) -> ChannelSnapshot: ...


def pick_template(candidates: Sequence[str], statuses: dict[str, str] | None) -> str:
    if statuses is None:
        return candidates[-1]
    for name in candidates:
        if statuses.get(name) == "APPROVED":
            return name
    return candidates[-1]


def resolve_template(gateway: SentGateway, candidates: Sequence[str]) -> str:
    if len(candidates) == 1:
        return candidates[0]
    try:
        statuses: dict[str, str] | None = gateway.template_statuses()
    except Exception:
        log.warning("Could not read template statuses from Sent. Using the last name in the list.", exc_info=True)
        statuses = None
    return pick_template(candidates, statuses)


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _channel_state(label: str, channel: object) -> ChannelState:
    if channel is None:
        return ChannelState(False, f"No {label} sender is set up on this Sent account.")
    status = getattr(channel, "status", None)
    if status in (None, "ACTIVE"):
        return ChannelState(True, f"{label} is active.")
    reason = getattr(channel, "reason", None)
    return ChannelState(False, str(reason) if reason else f"{label} is not active yet. Its status is {status}.")


class SentClient:
    def __init__(self, api_key: str, sandbox: bool = False, client: sent_dm.Sent | None = None) -> None:
        self._api_key = api_key
        self._sandbox = sandbox
        self._client = client
        self._lock = threading.Lock()
        self._templates: dict[str, str] = {}
        self._templates_at = 0.0

    def _sdk(self) -> sent_dm.Sent:
        if self._client is None:
            if not self._api_key:
                raise MissingApiKeyError
            self._client = sent_dm.Sent(api_key=self._api_key, timeout=REQUEST_TIMEOUT_SECONDS, max_retries=MAX_RETRIES)
        return self._client

    def send(self, request: SendRequest) -> str:
        response = self._sdk().messages.send(
            to=[request.to],
            template={"name": request.template, "parameters": request.parameters},
            channel=[request.channel] if request.channel else sent_dm.omit,
            scheduled_at=request.scheduled_at if request.scheduled_at else sent_dm.omit,
            sandbox=self._sandbox,
            idempotency_key=request.idempotency_key,
        )
        recipients = response.data.recipients if response.data else None
        message_id = recipients[0].message_id if recipients else None
        if not message_id:
            raise RuntimeError("Sent accepted the request without a message id.")
        return message_id

    def status(self, message_id: str) -> MessageSnapshot:
        data = self._sdk().messages.retrieve_status(message_id).data
        if data is None:
            raise RuntimeError("Sent returned no message data.")
        channel = (data.channel or "").lower()
        events = [
            SnapshotEvent(event.status.lower(), _as_utc(event.timestamp), event.reason_code, event.reason)
            for event in data.events or []
        ]
        return MessageSnapshot(
            status=(data.status or "").lower(),
            channel=channel if channel in DELIVERY_CHANNELS else None,
            body=data.message_body.content if data.message_body else None,
            reason_code=data.reason_code,
            reason=data.reason,
            events=events,
        )

    def template_statuses(self) -> dict[str, str]:
        with self._lock:
            if self._templates and time.monotonic() - self._templates_at < TEMPLATE_CACHE_SECONDS:
                return self._templates
        fresh: dict[str, str] = {}
        for index, template in enumerate(self._sdk().templates.list(page_size=100)):
            if index >= MAX_TEMPLATES:
                break
            if template.name:
                fresh[template.name] = template.status or ""
        with self._lock:
            self._templates = fresh
            self._templates_at = time.monotonic()
        return fresh

    def channels(self) -> ChannelSnapshot:
        state = self._sdk().channels.list().data
        markets = [
            SmsMarket(
                country=(market.country or "").upper(),
                number_type=(market.number_type or "").upper(),
                status=market.status or "",
                active_numbers=sum(1 for number in market.numbers or [] if number.status == "ACTIVE"),
            )
            for market in (state.sms if state and state.sms else [])
        ]
        return ChannelSnapshot(
            sms_markets=markets,
            whatsapp=_channel_state("WhatsApp", state.whatsapp if state else None),
            rcs=_channel_state("RCS", state.rcs if state else None),
        )
