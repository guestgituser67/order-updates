from __future__ import annotations

import json
import re
import stat
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path
from types import SimpleNamespace

import pytest

from order_updates import cli
from order_updates.config import NO_LINK_HINT, TRACKING_TEMPLATES, Settings, build_startup_warnings
from order_updates.sentclient import ChannelSnapshot, ChannelState, MessageSnapshot, SmsMarket, SnapshotEvent
from tests.conftest import Env

TEMPLATE_DIR = resources.files("order_updates").joinpath("templates")


def at(second: int) -> datetime:
    return datetime(2026, 12, 1, 10, 0, second, tzinfo=UTC)


@pytest.fixture
def polling(make_env: Callable[..., Env]) -> Env:
    return make_env(sent_dm_webhook_secret="")


def test_without_a_webhook_secret_the_app_polls_for_status(polling: Env) -> None:
    order = polling.order()
    polling.gateway.snapshots["msg-1"] = MessageSnapshot(
        status="delivered",
        channel="sms",
        body="Hi Maria",
        events=[SnapshotEvent("queued", at(0)), SnapshotEvent("sent", at(2)), SnapshotEvent("delivered", at(4))],
    )
    detail = polling.get(order["id"])
    assert detail["latest"]["status"] == "delivered"  # type: ignore[index]
    assert detail["latest"]["finalChannel"] == "sms"  # type: ignore[index]
    assert detail["latest"]["body"] == "Hi Maria"  # type: ignore[index]
    assert "msg-1" in polling.gateway.status_calls


def test_polling_a_failed_message_keeps_the_reason(polling: Env) -> None:
    order = polling.order()
    polling.gateway.snapshots["msg-1"] = MessageSnapshot(
        status="failed",
        channel="sms",
        reason_code="DELIVERY_003",
        events=[SnapshotEvent("failed", at(3), "DELIVERY_003")],
    )
    reason = polling.get(order["id"])["latest"]["reason"]  # type: ignore[index]
    assert reason["code"] == "DELIVERY_003"


def test_polling_failures_do_not_break_the_page(polling: Env) -> None:
    order = polling.order()

    def boom(message_id: str) -> MessageSnapshot:
        raise RuntimeError("sent is down")

    polling.gateway.status = boom  # type: ignore[method-assign]
    assert polling.client.get(f"/api/admin/orders/{order['id']}").status_code == 200
    assert polling.client.get("/api/admin/orders").status_code == 200


def test_with_a_webhook_secret_the_app_does_not_poll(env: Env) -> None:
    order = env.order()
    env.get(order["id"])
    env.client.get("/api/admin/orders")
    assert env.gateway.status_calls == []


def test_sandbox_mode_does_not_poll(make_env: Callable[..., Env]) -> None:
    env = make_env(sent_dm_webhook_secret="", sent_sandbox=True)
    order = env.order()
    env.get(order["id"])
    assert env.gateway.status_calls == []


def test_polling_is_rate_limited_per_message(polling: Env) -> None:
    order = polling.order()
    polling.get(order["id"])
    polling.get(order["id"])
    polling.get(order["id"])
    assert polling.gateway.status_calls.count("msg-1") == 1


def test_readiness_with_everything_set_up(env: Env) -> None:
    env.gateway.channel_snapshot = ChannelSnapshot(
        [SmsMarket("US", "TEN_DLC", "ACTIVE", 1)], ChannelState(True, "ok"), ChannelState(True, "ok"), True
    )
    view = env.client.get("/api/admin/readiness").json()
    assert [(c["name"], c["status"]) for c in view["channels"]] == [
        ("sms", "ready"),
        ("whatsapp", "ready"),
        ("rcs", "ready"),
    ]
    assert view["fallbackReady"] is True
    assert view["usSending"] == "ready"
    assert view["onboarded"] is True
    assert view["hints"] == []


def test_readiness_flags_missing_channels_and_us_registration(env: Env) -> None:
    env.gateway.channel_snapshot = ChannelSnapshot(
        [SmsMarket("DE", "ALPHANUMERIC", "ACTIVE", 1)], ChannelState(False, "no"), ChannelState(False, "no")
    )
    view = env.client.get("/api/admin/readiness").json()
    assert view["fallbackReady"] is False
    assert view["usSending"] == "needs_registration"
    assert any("10DLC" in hint for hint in view["hints"])


def test_readiness_survives_a_sent_outage(env: Env) -> None:
    env.gateway.channel_snapshot = RuntimeError("sent is down")
    response = env.client.get("/api/admin/readiness")
    assert response.status_code == 200
    assert response.json()["usSending"] == "unknown"
    assert response.json()["hints"][0].startswith("Could not read the channels from Sent.")


def test_readiness_lists_pending_templates(env: Env) -> None:
    env.gateway.statuses["order_confirmed_tracking"] = "PENDING"
    hints = env.client.get("/api/admin/readiness").json()["hints"]
    assert any("order_confirmed_tracking is approved" in hint for hint in hints)


def test_readiness_warns_when_no_template_can_be_used(env: Env) -> None:
    env.gateway.statuses.clear()
    hints = env.client.get("/api/admin/readiness").json()["hints"]
    assert any("blocked until one is approved" in hint for hint in hints)


def test_readiness_says_when_the_tracking_link_is_off(make_env: Callable[..., Env]) -> None:
    hints = make_env(public_base_url="").client.get("/api/admin/readiness").json()["hints"]
    assert NO_LINK_HINT in hints


def test_startup_warnings() -> None:
    assert build_startup_warnings(has_api_key=True, has_webhook_secret=True, admin_length=12, sandbox=False) == []
    warnings = build_startup_warnings(has_api_key=False, has_webhook_secret=False, admin_length=0, sandbox=True)
    assert len(warnings) == 4
    short = build_startup_warnings(has_api_key=True, has_webhook_secret=True, admin_length=5, sandbox=False)
    assert "shorter than 10" in short[0]


def test_settings_proxy_hops() -> None:
    def hops(value: str) -> int:
        return Settings(_env_file=None, trust_proxy=value).proxy_hops

    assert [hops(v) for v in ("", "0", "false", "off", "true", "yes", "2", "3", "weird")] == [0, 0, 0, 0, 1, 1, 2, 3, 1]


def test_database_url_variants() -> None:
    assert Settings(_env_file=None).resolved_database_url == "sqlite:///./data/orders.db"
    assert Settings(_env_file=None, database_url="postgres://u:p@h/db").resolved_database_url == (
        "postgresql+psycopg://u:p@h/db"
    )
    assert Settings(_env_file=None, postgres_url="postgresql://u:p@h/db").resolved_database_url == (
        "postgresql+psycopg://u:p@h/db"
    )


def test_env_file_writer_replaces_and_appends(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text("A=1\nSENT_DM_WEBHOOK_SECRET=old\nB=2")
    cli.set_env_value("SENT_DM_WEBHOOK_SECRET", "whsec_new", path)
    cli.set_env_value("C", "3", path)
    assert path.read_text() == "A=1\nSENT_DM_WEBHOOK_SECRET=whsec_new\nB=2\nC=3\n"


def test_env_file_is_private(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text("A=1\n")
    path.chmod(0o644)
    cli.set_env_value("B", "2", path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    fresh = tmp_path / "new.env"
    cli.set_env_value("A", "1", fresh)
    assert stat.S_IMODE(fresh.stat().st_mode) == 0o600


def test_env_values_with_special_characters_survive(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    cli.set_env_value("SECRET", r"a\1$b=c", path)
    cli.set_env_value("SECRET", r"x\2\g<0>", path)
    assert path.read_text() == "SECRET=x\\2\\g<0>\n"


def test_template_files_are_complete_and_consistent() -> None:
    files = sorted(entry for entry in TEMPLATE_DIR.iterdir() if entry.name.endswith(".json"))
    assert {entry.name.removesuffix(".json") for entry in files} == set(TRACKING_TEMPLATES)
    for entry in files:
        definition = json.loads(entry.read_text(encoding="utf-8"))
        assert definition["name"] == entry.name.removesuffix(".json")
        assert definition["category"] == "UTILITY"
        assert definition["submit_for_review"] is True
        body = definition["definition"]["body"]["multiChannel"]
        placeholders = re.findall(r"\{\{(\d+):variable\}\}", body["template"])
        variables = body["variables"]
        assert [int(p) for p in placeholders] == [v["id"] for v in variables] == list(range(len(variables)))
        assert "tracking_link" in [v["name"] for v in variables]
        assert not body["template"].lstrip().startswith("{{")
        assert not body["template"].rstrip().endswith("}}")


def test_template_variables_match_what_the_app_sends(env: Env) -> None:
    order = env.order()
    for status in ("shipped", "out_for_delivery", "ready_for_pickup", "delivered"):
        env.move(order["id"], status)
    by_name = {
        json.loads(entry.read_text(encoding="utf-8"))["name"]: json.loads(entry.read_text(encoding="utf-8"))
        for entry in TEMPLATE_DIR.iterdir()
        if entry.name.endswith(".json")
    }
    for request in env.gateway.sent:
        variables = {v["name"] for v in by_name[request.template]["definition"]["body"]["multiChannel"]["variables"]}
        assert variables == set(request.parameters), request.template


class FakeTemplates:
    def __init__(self) -> None:
        self.created: list[dict[str, object]] = []

    def create(self, **definition: object) -> SimpleNamespace:
        self.created.append(definition)
        return SimpleNamespace(data=SimpleNamespace(status="PENDING"))


def test_templates_command_creates_only_missing_templates(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    templates = FakeTemplates()
    monkeypatch.setattr(cli.sent_dm, "Sent", lambda **_: SimpleNamespace(templates=templates))
    existing = {"order_shipped_tracking": "APPROVED", "sent_Order_Confirmed": "APPROVED"}
    monkeypatch.setattr(cli, "SentClient", lambda *_a, **_k: SimpleNamespace(template_statuses=lambda: existing))
    cli.create_templates(Settings(_env_file=None, sent_dm_api_key="k"))
    names = sorted(str(created["name"]) for created in templates.created)
    assert names == sorted(TRACKING_TEMPLATES - {"order_shipped_tracking"})
    assert "order_shipped_tracking: already exists, skipped" in capsys.readouterr().out


def test_cli_usage_and_missing_key(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.chdir(Path(__file__).parent)
    assert cli.main([]) == 2
    assert cli.main(["webhook"]) == 2
    assert cli.main(["nonsense"]) == 2
    monkeypatch.setenv("SENT_DM_API_KEY", "")
    assert cli.main(["templates"]) == 1
    assert "SENT_DM_API_KEY is not set" in capsys.readouterr().err


def test_webhook_command_rejects_http_addresses(capsys: pytest.CaptureFixture[str]) -> None:
    settings = Settings(_env_file=None, sent_dm_api_key="k")
    assert cli.register_webhook(settings, "http://example.com") == 1
    assert "must start with https://" in capsys.readouterr().err


def test_webhook_command_saves_the_secret(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[dict[str, object]] = []

    def create(**kwargs: object) -> SimpleNamespace:
        calls.append(kwargs)
        return SimpleNamespace(
            data=SimpleNamespace(signing_secret="whsec_abc", endpoint_url="https://x.test/webhooks/sent")
        )

    monkeypatch.setattr(cli.sent_dm, "Sent", lambda **_: SimpleNamespace(webhooks=SimpleNamespace(create=create)))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "ENV_FILE", tmp_path / ".env")
    assert cli.register_webhook(Settings(_env_file=None, sent_dm_api_key="k"), "https://x.test/") == 0
    assert calls[0]["endpoint_url"] == "https://x.test/webhooks/sent"
    assert (tmp_path / ".env").read_text() == "SENT_DM_WEBHOOK_SECRET=whsec_abc\n"
    assert "whsec_abc" not in capsys.readouterr().out


def test_webhook_command_fails_without_a_secret(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    create = lambda **_: SimpleNamespace(data=SimpleNamespace(signing_secret=None, endpoint_url="x"))  # noqa: E731
    monkeypatch.setattr(cli.sent_dm, "Sent", lambda **_: SimpleNamespace(webhooks=SimpleNamespace(create=create)))
    assert cli.register_webhook(Settings(_env_file=None, sent_dm_api_key="k"), "https://x.test") == 1
    assert "did not return a signing secret" in capsys.readouterr().err


def test_phone_picker_handles_edge_cases() -> None:
    script = Path(__file__).parent.parent / "order_updates" / "static" / "js" / "phone.js"
    probe = f"""
import {{ normalizePhone as n, formatPhone as f, countryName as c }} from {json.dumps(script.as_uri())};
const cases = [
  ['415 555 0132', '+1'], ['1 (415) 555-0132', '+1'], ['+44 7911 123456', '+1'], ['0044 7911 123456', '+1'],
  ['07911 123456', '+44'], ['12345', '+44'], ['', '+1'], ['abc', '+1'], ['+0123456789', '+1'],
  ['415 555 013', '+1'], ['+1 415 555 013', '+44'], ['98765 43210', '+91'], ['098765 43210', '+91'],
];
const out = cases.map(([t, code]) => n(t, code));
const fmt = [f('+14155550132'), f('+442071234567'), f('+999123')];
const who = [c('+14155550132'), c('+999123')];
console.log(JSON.stringify({{ out, fmt, who }}));
"""
    try:
        completed = subprocess.run(
            ["node", "--input-type=module", "-e", probe], capture_output=True, text=True, check=True, timeout=30
        )
    except FileNotFoundError:
        pytest.skip("node is not installed")
    result = json.loads(completed.stdout.strip().splitlines()[-1])
    assert result["out"] == [
        "+14155550132",
        "+14155550132",
        "+447911123456",
        "+447911123456",
        "+447911123456",
        None,
        None,
        None,
        None,
        None,
        None,
        "+919876543210",
        "+919876543210",
    ]
    assert result["fmt"] == ["+1 415 555 0132", "+44 2071 234567", "+999123"]
    assert result["who"] == ["US / Canada", "International"]


def test_python_version_is_supported() -> None:
    assert sys.version_info >= (3, 12)
