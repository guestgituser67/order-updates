from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Literal

from .config import NO_LINK_HINT, Settings
from .errors import explain_exception
from .kinds import KIND_INFO, KINDS
from .schemas import ChannelReadiness, ReadinessView
from .sentclient import ChannelSnapshot, SentGateway, SmsMarket

log = logging.getLogger("order_updates")

TEN_DLC = frozenset({"TEN_DLC", "10DLC"})
ChannelName = Literal["sms", "whatsapp", "rcs"]


@dataclass(frozen=True)
class TemplateReport:
    kind: str
    label: str
    preferred: str
    using: str | None
    detail: str


def template_report(settings: Settings, statuses: dict[str, str]) -> list[TemplateReport]:
    report: list[TemplateReport] = []
    for kind in KINDS:
        candidates = settings.template_candidates(kind)
        if not candidates:
            continue
        label = KIND_INFO[kind].label
        approved = next((name for name in candidates if statuses.get(name) == "APPROVED"), None)
        if approved is None:
            states = ", ".join(f"{name} is {statuses.get(name, 'missing')}" for name in candidates)
            detail = f"No approved template ({states}). Texts for this update will be blocked until one is approved."
        elif approved != candidates[0]:
            detail = (
                f"Using {approved} until {candidates[0]} is approved. It is {statuses.get(candidates[0], 'missing')}."
            )
        else:
            detail = f"Using {approved}."
        report.append(TemplateReport(kind, label, candidates[0], approved, detail))
    return report


def _template_hints(gateway: SentGateway, settings: Settings) -> list[str]:
    hints = [] if settings.tracking_base else [NO_LINK_HINT]
    try:
        report = template_report(settings, gateway.template_statuses())
    except Exception as exc:
        log.warning("Could not read templates from Sent: %s", exc)
        return hints
    return [
        *hints,
        *(f"{item.label}: {item.detail}" for item in report if item.using is None or item.using != item.preferred),
    ]


def _sms_ready(market: SmsMarket) -> bool:
    return market.active_numbers > 0 or market.status == "ACTIVE"


def _sms_detail(markets: list[SmsMarket]) -> str:
    ready = [market for market in markets if _sms_ready(market)]
    if ready:
        countries = ", ".join(sorted({market.country for market in ready}))
        return f"SMS is active in {countries} with {sum(market.active_numbers for market in ready)} sending number(s)."
    if markets:
        waiting = ", ".join(f"{market.country} is {market.status or 'not active'}" for market in markets)
        return f"SMS is not active yet: {waiting}."
    return "No SMS sender is set up on this Sent account."


def _us_sending(markets: list[SmsMarket]) -> Literal["ready", "needs_registration"]:
    active = any(m.country == "US" and m.number_type in TEN_DLC and m.status == "ACTIVE" for m in markets)
    return "ready" if active else "needs_registration"


def _channel(name: ChannelName, ready: bool, detail: str) -> ChannelReadiness:
    return ChannelReadiness(name=name, status="ready" if ready else "missing", detail=detail)


def _hints(snapshot: ChannelSnapshot, sms: bool, rich: bool, us: str) -> list[str]:
    hints: list[str] = []
    if snapshot.onboarded is False:
        hints.append("Finish identity and business verification in the Sent dashboard so texts can go to any number.")
    if not sms:
        hints.append(
            "Add an SMS sender under Channels in the Sent dashboard. SMS is the route Sent falls back to when "
            "WhatsApp or RCS fails."
        )
    elif not rich:
        hints.append(
            "Add WhatsApp or RCS under Channels so Sent can try them first. Right now every update goes out as SMS."
        )
    if us == "needs_registration":
        hints.append(
            "Texts to US phones need a registered US sender. Finish 10DLC registration under Compliance in the "
            "Sent dashboard."
        )
    return hints


def build_readiness(gateway: SentGateway, settings: Settings) -> ReadinessView:
    try:
        snapshot = gateway.channels()
    except Exception as exc:
        log.warning("Could not read channels from Sent: %r", exc)
        explained = explain_exception(exc)
        detail = "Could not read this channel from Sent."
        return ReadinessView(
            onboarded=None,
            channels=[
                _channel("sms", False, detail),
                _channel("whatsapp", False, detail),
                _channel("rcs", False, detail),
            ],
            fallback_ready=False,
            us_sending="unknown",
            hints=[f"Could not read the channels from Sent. {explained.message}"],
        )

    sms = any(_sms_ready(market) for market in snapshot.sms_markets)
    whatsapp = snapshot.whatsapp.ready
    rcs = snapshot.rcs.ready
    us = _us_sending(snapshot.sms_markets)
    return ReadinessView(
        onboarded=snapshot.onboarded,
        channels=[
            _channel("sms", sms, _sms_detail(snapshot.sms_markets)),
            _channel("whatsapp", whatsapp, snapshot.whatsapp.detail),
            _channel("rcs", rcs, snapshot.rcs.detail),
        ],
        fallback_ready=sms and (whatsapp or rcs),
        us_sending=us,
        hints=[*_hints(snapshot, sms, whatsapp or rcs, us), *_template_hints(gateway, settings)],
    )
