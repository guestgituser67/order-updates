from __future__ import annotations

import json
import os
import re
import sys
from importlib import resources
from pathlib import Path

import sent_dm

from .config import NO_LINK_HINT, Settings
from .errors import explain_exception
from .readiness import template_report
from .sentclient import REQUEST_TIMEOUT_SECONDS, SentClient

ENV_FILE = Path(".env")
USAGE = "Usage:\n  python -m order_updates.cli templates\n  python -m order_updates.cli webhook https://your-address"


def set_env_value(key: str, value: str, path: Path = ENV_FILE) -> None:
    current = path.read_text(encoding="utf-8") if path.exists() else ""
    line = f"{key}={value}"
    pattern = re.compile(rf"^{re.escape(key)}=.*$", re.MULTILINE)
    if pattern.search(current):
        updated = pattern.sub(lambda _match: line, current, count=1)
    else:
        separator = "" if not current or current.endswith("\n") else "\n"
        updated = f"{current}{separator}{line}\n"
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(updated)
    path.chmod(0o600)


def create_templates(settings: Settings) -> None:
    client = sent_dm.Sent(api_key=settings.sent_dm_api_key, timeout=REQUEST_TIMEOUT_SECONDS)
    existing = SentClient(settings.sent_dm_api_key, settings.sent_sandbox).template_statuses()
    for entry in sorted(resources.files("order_updates").joinpath("templates").iterdir(), key=lambda p: p.name):
        if not entry.name.endswith(".json"):
            continue
        definition = json.loads(entry.read_text(encoding="utf-8"))
        if definition["name"] in existing:
            print(f"{definition['name']}: already exists, skipped")
            continue
        response = client.templates.create(**definition)
        print(f"{definition['name']}: created, status {response.data.status if response.data else 'unknown'}")


def show_templates(settings: Settings) -> int:
    statuses = SentClient(settings.sent_dm_api_key, settings.sent_sandbox).template_statuses()
    report = template_report(settings, statuses)
    for item in report:
        print(f"{item.label}: {item.using or 'none approved'}")
        print(f"  {item.detail}")
    if not settings.tracking_base:
        print(NO_LINK_HINT)
    return 0 if all(item.using for item in report) else 1


def register_webhook(settings: Settings, address: str) -> int:
    if not address.startswith("https://"):
        print("The webhook address must start with https://", file=sys.stderr)
        return 1
    client = sent_dm.Sent(api_key=settings.sent_dm_api_key, timeout=REQUEST_TIMEOUT_SECONDS)
    response = client.webhooks.create(
        display_name="Order updates",
        endpoint_url=f"{address.rstrip('/')}/webhooks/sent",
        event_types=["message"],
    )
    secret = response.data.signing_secret if response.data else None
    if not secret:
        print("Sent did not return a signing secret.", file=sys.stderr)
        return 1
    set_env_value("SENT_DM_WEBHOOK_SECRET", secret)
    endpoint = response.data.endpoint_url if response.data else address
    print(f"Webhook registered: {endpoint}\nThe signing secret was saved to .env as SENT_DM_WEBHOOK_SECRET.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    command = args[0] if args else ""
    if command not in {"templates", "webhook"} or (command == "webhook" and len(args) != 2):
        print(USAGE, file=sys.stderr)
        return 2

    settings = Settings()
    if not settings.sent_dm_api_key:
        print("SENT_DM_API_KEY is not set. Add it to .env first.", file=sys.stderr)
        return 1
    try:
        if command == "templates":
            create_templates(settings)
            return show_templates(settings)
        return register_webhook(settings, args[1])
    except Exception as exc:
        explained = explain_exception(exc)
        print(f"{explained.message} {explained.fix or ''}".strip(), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
