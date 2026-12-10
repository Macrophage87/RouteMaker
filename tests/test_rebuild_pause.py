"""OWNER-DECISIONS 355: the weekly rebuild can be paused with WEEKLY_REBUILD_PAUSED.

Paused, the scheduled run logs and returns before it reads or writes anything; a
rebuild fired by hand (`run_rebuild_now`, which defers with `manual=True`) still runs.
No database: the first thing an unpaused run does is `jobs_in_flight`, which is stood
in for here by a sentinel that proves the run went on.
"""

from __future__ import annotations

import inspect
import logging
from pathlib import Path

import pytest

from config import procrastinate as tasks


class WentOn(Exception):
    """Raised by the stand-in for the first thing an unpaused rebuild does."""


@pytest.fixture
def went_on(monkeypatch):
    import core.runs

    def first_step(*args, **kwargs):
        raise WentOn

    monkeypatch.setattr(core.runs, "jobs_in_flight", first_step)
    monkeypatch.setattr(core.runs, "record", first_step)


@pytest.mark.django_db
def test_paused_the_scheduled_run_logs_writes_a_paused_row_and_builds_nothing(
    settings, went_on, caplog
) -> None:
    from core.models import ScheduledRun
    from core.runs import PAUSED_DETAIL

    settings.WEEKLY_REBUILD_PAUSED = True
    with caplog.at_level(logging.WARNING, logger="config.procrastinate"):
        assert tasks.weekly_rebuild(timestamp=0) is None
    assert "weekly rebuild paused (WEEKLY_REBUILD_PAUSED)" in caplog.text
    rows = list(ScheduledRun.objects.filter(task="weekly_rebuild"))
    assert [(r.succeeded, r.detail, r.finished_at is not None) for r in rows] == [
        (False, PAUSED_DETAIL, True)
    ]
    assert "paused" in str(rows[0])


@pytest.mark.django_db
def test_a_paused_rebuild_is_reported_paused_not_stale(settings, monkeypatch) -> None:
    """The release re-check's S-A probe: the last success nine days ago, then a paused
    tick. Not stale (no alert), and listed as paused; stale again eight days after the
    last paused tick."""
    from datetime import timedelta

    from django.utils import timezone
    from test_operations import deployment_up_since

    from core.models import ScheduledRun
    from core.runs import STALE_AFTER, paused_task_details, stale_tasks

    deployment_up_since(timedelta(days=90))
    now = timezone.now()
    for task in STALE_AFTER:
        ScheduledRun.objects.create(
            task=task, started_at=now - timedelta(minutes=1), finished_at=now, succeeded=True
        )
    ScheduledRun.objects.filter(task="weekly_rebuild").update(
        started_at=now - timedelta(days=9, hours=1), finished_at=now - timedelta(days=9)
    )
    assert "weekly_rebuild" in stale_tasks(), "the premise: nine days without a rebuild is stale"
    settings.WEEKLY_REBUILD_PAUSED = True
    tasks.weekly_rebuild(timestamp=0)  # the paused Tuesday tick
    assert "weekly_rebuild" not in stale_tasks()
    assert [p["task"] for p in paused_task_details()] == ["weekly_rebuild"]
    # A pause whose ticks stopped: still paused while the setting is set (the beta runs
    # no rebuild worker, so its ticks never run), stale again once it is cleared.
    later = now + timedelta(days=9)
    assert "weekly_rebuild" not in stale_tasks(later)
    assert [p["task"] for p in paused_task_details(later)] == ["weekly_rebuild"]
    settings.WEEKLY_REBUILD_PAUSED = False
    assert "weekly_rebuild" in stale_tasks(later)
    assert paused_task_details(later) == []


@pytest.mark.django_db
def test_paused_with_no_tick_ever_run_is_paused_not_stale(settings, monkeypatch) -> None:
    """OPS-2: the beta has no rebuild worker, so the queued tick never runs and writes no
    row. The setting alone reports the rebuild paused, and the disk check drops the
    rebuild's floor for a plain free-space check."""
    from datetime import timedelta

    from test_operations import deployment_up_since, fake_usage

    from core.runs import disk_headroom, paused_task_details, stale_tasks

    deployment_up_since(timedelta(days=90))
    settings.WEEKLY_REBUILD_PAUSED = False
    assert "weekly_rebuild" in stale_tasks(), "the premise: never rebuilt in 90 days"
    settings.REBUILD_MIN_FREE_BYTES = 20 * 1024**3
    settings.DISK_GATE_FRACTION = 0.8
    settings.TILES_DIR = str(Path(__file__).parent)
    usage = fake_usage(100 * 1024**3, 70 * 1024**3)
    assert disk_headroom(disk_usage=usage)["status"] == "short"

    settings.WEEKLY_REBUILD_PAUSED = True
    assert "weekly_rebuild" not in stale_tasks()
    [entry] = paused_task_details()
    assert entry["task"] == "weekly_rebuild" and entry["paused_at"] is None
    assert disk_headroom(disk_usage=usage)["status"] == "ok"
    full = fake_usage(100 * 1024**3, 81 * 1024**3)
    assert disk_headroom(disk_usage=full)["status"] == "short"


def test_paused_a_hand_fired_rebuild_still_runs(settings, went_on) -> None:
    settings.WEEKLY_REBUILD_PAUSED = True
    with pytest.raises(WentOn):
        tasks.weekly_rebuild(timestamp=0, manual=True)


def test_not_paused_the_scheduled_run_goes_on(settings, went_on, caplog) -> None:
    settings.WEEKLY_REBUILD_PAUSED = False
    with pytest.raises(WentOn):
        tasks.weekly_rebuild(timestamp=0)
    assert "paused" not in caplog.text


@pytest.mark.parametrize(
    ("value", "paused"),
    [
        ("1", True),
        ("true", True),
        ("TRUE", True),
        (" 1 ", True),
        ("", False),
        (None, False),
        ("0", False),
        ("false", False),
        ("yes", False),
    ],
)
def test_the_switch_reads_1_or_true(value, paused) -> None:
    """The parser itself, not a reload of config.settings: a reload replaced DATABASES
    with a dict pytest-django had not adjusted, and test_settings_security then failed
    in CI's order."""
    from config.flags import env_true

    assert env_true(value) is paused


def test_settings_reads_the_switch_through_the_parser() -> None:
    src = (Path(__file__).resolve().parents[1] / "src/config/settings.py").read_text()
    assert 'WEEKLY_REBUILD_PAUSED = env_true(os.environ.get("WEEKLY_REBUILD_PAUSED"))' in src


def test_run_rebuild_now_defers_a_manual_job_and_the_schedule_is_unchanged() -> None:
    from core.management.commands import run_rebuild_now

    assert "rebuild.defer(timestamp=int(time.time()), manual=True, **extra)" in inspect.getsource(
        run_rebuild_now
    )
    assert tasks.WEEKLY_REBUILD_CRON == "0 8 * * 2"


@pytest.mark.django_db
def test_a_stale_task_that_is_not_paused_shows_its_age(settings) -> None:
    """The ops confirm review: the pause check had taken the success branch's `else`, so a
    stale, unpaused task with a success read "( s ago)". It carries its age."""
    from datetime import timedelta

    from django.utils import timezone
    from test_operations import deployment_up_since

    from core.models import ScheduledRun
    from core.runs import STALE_AFTER, stale_task_details

    deployment_up_since(timedelta(days=90))
    now = timezone.now()
    for task in STALE_AFTER:
        ScheduledRun.objects.create(
            task=task, started_at=now - timedelta(minutes=1), finished_at=now, succeeded=True
        )
    ScheduledRun.objects.filter(task="weekly_rebuild").update(
        started_at=now - timedelta(days=9), finished_at=now - timedelta(days=9)
    )
    settings.WEEKLY_REBUILD_PAUSED = False
    [entry] = [e for e in stale_task_details(now) if e["task"] == "weekly_rebuild"]
    assert entry["last_success_at"] is not None
    assert entry["age_s"] == pytest.approx(9 * 24 * 3600, abs=60)
