from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import math
import time

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload
from starlette.datastructures import Headers

from .lifecycle import event_from_payload, ingest
from .models import Message, WebhookEvent, utcnow
from .state import AppState, get_state

log = logging.getLogger("order_updates")

REPLAY_WINDOW_SECONDS = 300

router = APIRouter()


def _key(secret: str) -> bytes | None:
    try:
        encoded = secret.removeprefix("whsec_")
        return base64.b64decode(encoded + "=" * (-len(encoded) % 4), validate=True)
    except (binascii.Error, ValueError):
        return None


def verify_signature(
    raw_body: bytes,
    webhook_id: str,
    timestamp: str,
    signature: str,
    secret: str,
    now: float | None = None,
) -> bool:
    if not (secret and webhook_id and timestamp and signature):
        return False
    try:
        sent_at = float(timestamp)
    except ValueError:
        return False
    if not math.isfinite(sent_at) or abs((time.time() if now is None else now) - sent_at) > REPLAY_WINDOW_SECONDS:
        return False
    key = _key(secret)
    if key is None:
        return False
    signed = f"{webhook_id}.{timestamp}.".encode() + raw_body
    expected = "v1," + base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
    return any(hmac.compare_digest(candidate.encode(), expected.encode()) for candidate in signature.split())


def _reply(result: str, status: int = 200) -> JSONResponse:
    return JSONResponse({"ok": True, "result": result}, status_code=status)


def _claim(state: AppState, webhook_id: str, event: str, message_id: str, raw: str) -> bool:
    with state.db.session() as session:
        session.add(WebhookEvent(id=webhook_id, event=event, sent_message_id=message_id, payload=raw))
        try:
            session.commit()
        except IntegrityError:
            return False
    return True


def _release(state: AppState, webhook_id: str) -> None:
    with state.db.session() as session:
        session.execute(delete(WebhookEvent).where(WebhookEvent.id == webhook_id))
        session.commit()


def _apply(state: AppState, webhook_id: str, document: dict[str, object]) -> str:
    with state.db.session() as session:
        stored = session.get(WebhookEvent, webhook_id)
        data = event_from_payload(document, utcnow())
        message_id = stored.sent_message_id if stored else None
        if stored is None or data is None or message_id is None:
            return "ignored"
        message = session.scalar(
            select(Message).where(Message.sent_message_id == message_id).options(selectinload(Message.events))
        )
        if message is None:
            return "unknown_message"
        ingest(session, message, data)
        stored.applied = True
        session.commit()
        return "processed"


def handle(state: AppState, signed_id: str, event_id: str, timestamp: str, signature: str, raw: bytes) -> JSONResponse:
    secret = state.settings.sent_dm_webhook_secret
    if not secret:
        return JSONResponse({"error": "The webhook secret is not set on this server.", "code": "no_secret"}, 503)
    if not event_id or not verify_signature(raw, signed_id, timestamp, signature, secret):
        return JSONResponse({"error": "The webhook signature is not valid.", "code": "bad_signature"}, 401)

    try:
        document = json.loads(raw)
    except ValueError:
        return JSONResponse({"error": "The webhook body is not valid JSON.", "code": "bad_json"}, 400)
    if not isinstance(document, dict) or document.get("field") != "message":
        return _reply("ignored")
    payload = document.get("payload")
    message_id = payload.get("message_id") if isinstance(payload, dict) else None
    if not isinstance(message_id, str) or not message_id or event_from_payload(document, utcnow()) is None:
        return _reply("ignored")

    if not _claim(state, event_id, str(document.get("event") or ""), message_id, raw.decode("utf-8", "replace")):
        return _reply("duplicate")
    try:
        return _reply(_apply(state, event_id, document))
    except Exception:
        log.exception("Could not process webhook event %s.", event_id)
        _release(state, event_id)
        return JSONResponse({"error": "The event could not be processed. Try again.", "code": "processing_failed"}, 500)


def _delivery_ids(headers: Headers) -> tuple[str, str]:
    """Return (signed_id, event_id) from one header set, never a mix of both.

    v2 sends `webhook-id`, which is signed and unique per event. v1 sends the constant subscription id in
    `x-webhook-id` (signed) and the unique per-event id in `x-webhook-event-id` (used to deduplicate).
    """
    if "webhook-id" in headers:
        webhook_id = headers["webhook-id"]
        return webhook_id, webhook_id
    return headers.get("x-webhook-id", ""), headers.get("x-webhook-event-id", "")


def _stamp_and_signature(headers: Headers) -> tuple[str, str]:
    prefix = "webhook-" if "webhook-id" in headers else "x-webhook-"
    return headers.get(f"{prefix}timestamp", ""), headers.get(f"{prefix}signature", "")


@router.post("/webhooks/sent")
async def receive(request: Request) -> JSONResponse:
    raw = await request.body()
    headers = request.headers
    signed_id, event_id = _delivery_ids(headers)
    timestamp, signature = _stamp_and_signature(headers)
    return await run_in_threadpool(handle, get_state(request), signed_id, event_id, timestamp, signature, raw)
