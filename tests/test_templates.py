from __future__ import annotations

import pytest

from order_updates.sentclient import pick_template, resolve_template
from tests.conftest import FakeGateway

CANDIDATES = ["own_template", "sent_template"]


def test_first_approved_candidate_wins() -> None:
    assert pick_template(CANDIDATES, {"own_template": "APPROVED", "sent_template": "APPROVED"}) == "own_template"
    assert pick_template(CANDIDATES, {"own_template": "PENDING", "sent_template": "APPROVED"}) == "sent_template"


@pytest.mark.parametrize(
    "statuses",
    [
        {"own_template": "PENDING", "sent_template": "PENDING"},
        {"own_template": "REJECTED"},
        {},
    ],
)
def test_when_none_is_approved_the_last_candidate_is_used(statuses: dict[str, str]) -> None:
    assert pick_template(CANDIDATES, statuses) == "sent_template"


def test_unreadable_statuses_use_the_last_candidate() -> None:
    assert pick_template(CANDIDATES, None) == "sent_template"


def test_a_single_candidate_is_used_without_asking_sent() -> None:
    gateway = FakeGateway()

    def boom() -> dict[str, str]:
        raise RuntimeError("down")

    gateway.template_statuses = boom  # type: ignore[method-assign]
    assert resolve_template(gateway, ["only_one"]) == "only_one"


def test_a_failing_status_lookup_uses_the_last_candidate() -> None:
    gateway = FakeGateway()

    def boom() -> dict[str, str]:
        raise RuntimeError("down")

    gateway.template_statuses = boom  # type: ignore[method-assign]
    assert resolve_template(gateway, CANDIDATES) == "sent_template"


def test_both_fallback_paths_agree() -> None:
    gateway = FakeGateway()
    gateway.statuses = {}
    assert resolve_template(gateway, CANDIDATES) == pick_template(CANDIDATES, None)
