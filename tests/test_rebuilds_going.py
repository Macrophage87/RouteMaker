"""`core.runs.rebuilds_going`: what makes `mark_stray_bits` and `spot_fix_routers` wait. No
database: `jobs_in_flight` is stood in for."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from core import router_fix, runs
from core.management.commands import mark_stray_bits

NOW = datetime(2026, 12, 28, 12, tzinfo=UTC)


def job(status: str, age: timedelta | None) -> SimpleNamespace:
    return SimpleNamespace(id=6665, status=status, last_event_at=None if age is None else NOW - age)


@pytest.mark.parametrize(
    "status, age, waits",
    [
        ("doing", timedelta(days=3), True),
        ("todo", timedelta(minutes=5), True),
        ("todo", None, True),
        ("todo", timedelta(days=3), False),
    ],
)
def test_a_rebuild_queued_long_ago_that_never_started_holds_nothing_up(
    monkeypatch, status, age, waits
) -> None:
    monkeypatch.setattr(runs, "jobs_in_flight", lambda task: [job(status, age)])
    assert bool(runs.rebuilds_going(NOW)) is waits


def test_the_spot_fix_and_the_stray_bits_get_past_one(monkeypatch) -> None:
    old = SimpleNamespace(
        id=6665, status="todo", last_event_at=datetime.now(UTC) - timedelta(days=9)
    )
    monkeypatch.setattr(runs, "jobs_in_flight", lambda task: [old])
    # The next thing each looks at.
    monkeypatch.setattr(router_fix.promotion, "interrupted_swap", lambda root: {"stage": "x"})
    monkeypatch.setattr(router_fix.promotion, "describe_interrupted_swap", lambda journal: "cut")
    with pytest.raises(router_fix.Refused, match="cut"):
        router_fix._served()
    monkeypatch.setattr(mark_stray_bits, "staging_segments", lambda schema: 0)
    with pytest.raises(mark_stray_bits.CommandError, match="no map waiting"):
        mark_stray_bits.Command().handle()
