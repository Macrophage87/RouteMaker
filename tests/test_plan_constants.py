"""A flat table of `assert CONSTANT == <PLAN's figure>`.

Round 3's mutation panel found the same shape of gap in ten different places:
a test computes its boundary from the constant it is testing, so the constant
can move by two orders of magnitude and the suite stays green. It already cost
one of them for real - `IDLE_SESSION_LIFETIME` is 14 days in the code and 30 in
PLAN.md, and nothing noticed until a reviewer read the two side by side.

Every expected value below is typed in by hand from PLAN.md, with the line it
came from quoted in the docstring, rather than computed from the module under
test or from any other constant in this codebase. That is what makes deleting
or rescaling the constant a real failure here instead of a tautology: the
right-hand side of each `==` does not move when the left-hand side does.

What is deliberately *not* here, and why: PLAN.md narrates the swap's lock
timeout and bounded retry, the LTS mph and AADT thresholds, and the weekly
rebuild's and nightly backup's exact cron timing, but never states a number
for any of them - those are implementation-chosen or domain-tuned values with
no plan figure to pin against, so a table entry for them would have to invent
the "plan's figure" it claims to check. Pinning them is someone else's test to
write once a number exists to write it against; see this file's owning
agent's report for the full list.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from croniter import croniter
from django.utils import timezone

REPO = Path(__file__).resolve().parents[1]


# --- The calm search's span ---------------------------------------------------
# PLAN.md: "The search runs for ordinary rides of a start and an end up to 37 mi
# (60 km) apart inside the request's budget" (19 mi (30 km) until the backlog of
# 2026-11-12, "Long rides get the calm search"). The planner's note says the same
# span (review r3: it hard-coded its own 30,000 and said "18.6 mi (30.0 km)").

SUMMARY_TS = REPO / "frontend" / "src" / "lib" / "summary.ts"


def test_calm_search_span_matches_plan_and_the_planners_note() -> None:
    import re

    from core.refine import REFINE_MAX_SPAN_M

    assert REFINE_MAX_SPAN_M == 60_000
    found = re.findall(r"export const CALM_SEARCH_MAX_SPAN_M = ([0-9_]+);", SUMMARY_TS.read_text())
    assert [int(v.replace("_", "")) for v in found] == [60_000]
    assert "formatRoughDistance(CALM_SEARCH_MAX_SPAN_M)" in SUMMARY_TS.read_text()
    assert "up to 37 mi (60 km) apart" in (REPO / "PLAN.md").read_text()


# --- The target distance, the system weight, the loop, the routes to choose from -----
# OWNER-DECISIONS 256-271 (FOLLOWUP-LONG-CALM), typed by hand from PLAN.md's owner
# amendments of 2026-10-03; the front end repeats the ones it needs (dials.ts, loop.ts).

DIALS_TS = REPO / "frontend" / "src" / "lib" / "dials.ts"
LOOP_TS = REPO / "frontend" / "src" / "lib" / "loop.ts"


def _ts(path: Path, name: str) -> float:
    import re

    found = re.findall(rf"export const {name} = ([0-9_.]+);", path.read_text())
    assert len(found) == 1, name
    return float(found[0].replace("_", ""))


def test_the_target_distance_defaults_and_bounds() -> None:
    from core import presets

    # PLAN.md, item 256: "a sensible multiple of the direct route, e.g. 1.6x", at least a
    # mile more; item 268: "1.6x the baseline stays the ceiling".
    assert presets.DEFAULT_CEILING_RATIO == 1.6
    assert presets.DEFAULT_CEILING_EXTRA_M == 1609.344
    # Item 271 (the owner's brief for it): a hard ceiling of 1.25 times the target.
    assert presets.TARGET_CEILING_RATIO == 1.25
    assert (presets.TARGET_DISTANCE_MIN_M, presets.TARGET_DISTANCE_MAX_M) == (1_000, 1_000_000)
    assert _ts(DIALS_TS, "TARGET_MIN_M") == 1_000
    assert _ts(DIALS_TS, "TARGET_MAX_M") == 1_000_000
    assert _ts(DIALS_TS, "DEFAULT_CEILING_RATIO") == 1.6
    assert _ts(DIALS_TS, "TARGET_CEILING_RATIO") == 1.25
    # Novice and Nervous: no detour ceiling (Stephen 2026-12-11, "No cap"; v0.7.0's 1.4x gone).
    assert presets.PRESETS[presets.NOVICE].ceiling_ratio is None


def test_the_diminishing_returns() -> None:
    from core import refine

    # PLAN.md, item 268: "at least 1 mi of LTS 3 saved per 5 mi added"; item 271, a
    # stricter bar past the target.
    assert refine.WORTH_DEFAULT == 5.0
    assert refine.WORTH_OVER_TARGET == 2.5


def test_the_system_weight_range_and_defaults() -> None:
    from routemaker import effort

    # OWNER-DECISIONS 337, 352: 25 to 700 kg (55 to 1,543 lb; 450 kg until 352); default 90 kg.
    assert (effort.MASS_MIN_KG, effort.MASS_MAX_KG, effort.MASS_KG) == (25, 700, 90.0)
    assert effort.PASSENGERS_MASS_KG == 120.0
    assert _ts(DIALS_TS, "SYSTEM_WEIGHT_MIN_KG") == 25
    assert _ts(DIALS_TS, "SYSTEM_WEIGHT_MAX_KG") == 700
    assert _ts(DIALS_TS, "SYSTEM_WEIGHT_KG") == 90
    assert _ts(DIALS_TS, "PASSENGERS_WEIGHT_KG") == 120


def test_the_loop_thresholds() -> None:
    from core import refine, routing

    assert routing.LOOP_SAME_M == 50.0
    assert _ts(LOOP_TS, "LOOP_SAME_M") == 50
    assert refine.LOOP_OVERLAP_OK == 0.30 and refine.LOOP_OUT_AND_BACK == 0.90


def test_the_comparison_tolerances() -> None:
    from core import refine

    # PLAN.md, items 258-263: ties within about 50 ft of LTS 4 (15 m), a block (50 m), 50 m.
    assert refine.MAXCALM_STEPS == (15.0, 50.0, 50.0)


def test_the_routes_to_choose_from() -> None:
    from core import refine

    # PLAN.md, item 265: up to 4 routes; under 70% overlap (item 269) or 5 mi of different road.
    assert refine.ALT_MAX == 4 and refine.ALT_OVERLAP == 0.70
    assert refine.ALT_DIFFERENT_M == 8_000.0
    # Item 287(4), "Loosen a bit (Recommended)": about 500 ft and 0.5 mi, from 45 m / 300 m.
    assert (refine.ALT_TOP_BAND_M, refine.ALT_SECOND_BAND_M) == (150.0, 800.0)


def test_a_long_calm_plan_has_the_long_rides_budget() -> None:
    from core import routing

    # PLAN.md: "50 s in all for a confirmed long ride", under gunicorn's 60 s timeout.
    assert routing.LONG_PLAN_BUDGET_S == 50 and routing.PLAN_BUDGET_S == 40


# --- Sessions --------------------------------------------------------------
# PLAN.md: "**Sessions.** Django's server-side sessions, rows in Postgres
# referenced by an HttpOnly, Secure, SameSite=Lax cookie; 30 days idle, 90 days
# absolute."


def test_absolute_session_lifetime_matches_plan() -> None:
    from datetime import timedelta

    from core.revocation import ABSOLUTE_SESSION_LIFETIME

    assert ABSOLUTE_SESSION_LIFETIME == timedelta(days=90)


def test_idle_session_lifetime_matches_plan() -> None:
    from datetime import timedelta

    from core.revocation import IDLE_SESSION_LIFETIME

    assert IDLE_SESSION_LIFETIME == timedelta(days=30)


# --- Guild degradation and the membership cache -----------------------------
# PLAN.md: "the bot's gateway disconnected for 5 minutes ... raises the alert"
# and "Accidental loss ... marks the guild degraded and honors cached standing
# for a grace period, default 72 hours running from the alert" and "Deliberate
# removal of the bot from a guild ends that guild's standing within 15
# minutes" and "The maximum stale-grant window is 72 hours from the alert,
# everywhere, and that is the only number" (which states the row-age bound is
# the same figure) and "rows for people who have never signed in are purged
# after 30 days" and "A six-hourly worker sweep reconciles the cache".


def test_gateway_alert_after_matches_plan() -> None:
    from datetime import timedelta

    from core.revocation import GATEWAY_ALERT_AFTER

    assert GATEWAY_ALERT_AFTER == timedelta(minutes=5)


def test_degraded_window_matches_plan() -> None:
    from datetime import timedelta

    from core.revocation import DEGRADED_WINDOW

    assert DEGRADED_WINDOW == timedelta(hours=72)


def test_max_stale_grant_matches_plan() -> None:
    """ "... that is the only number." PLAN is explicit that this and the
    row-age bound below are the same 72 hours, not two numbers that happen to
    agree today."""
    from datetime import timedelta

    from core.standing import MAX_STALE_GRANT

    assert MAX_STALE_GRANT == timedelta(hours=72)


def test_max_row_age_matches_plan() -> None:
    from datetime import timedelta

    from core.standing import MAX_ROW_AGE

    assert MAX_ROW_AGE == timedelta(hours=72)


def test_guild_removal_grace_matches_plan() -> None:
    from datetime import timedelta

    from core.standing import GUILD_REMOVAL_GRACE

    assert GUILD_REMOVAL_GRACE == timedelta(minutes=15)


def test_purge_never_signed_in_after_matches_plan() -> None:
    from datetime import timedelta

    from core.membership import PURGE_NEVER_SIGNED_IN_AFTER

    assert PURGE_NEVER_SIGNED_IN_AFTER == timedelta(days=30)


def test_membership_sweep_runs_every_six_hours() -> None:
    """Checked by firing the cron forward twice and measuring the gap, not by
    comparing the cron string to another copy of itself, so a schedule that
    still reads 'six-hourly' in a comment but no longer is gets caught."""
    from datetime import timedelta

    from config.procrastinate import MEMBERSHIP_SWEEP_CRON

    base = timezone.now()
    iterator = croniter(MEMBERSHIP_SWEEP_CRON, base)
    first = iterator.get_next(type(base))
    second = iterator.get_next(type(base))
    assert second - first == timedelta(hours=6)


# --- The weekly rebuild -----------------------------------------------------
# PLAN.md: "retried with exponential backoff up to 5 times, with per-type
# timeouts (export 2 minutes, push 5 minutes, rebuild 8 hours by default per
# attempt ...)." - six hours until the owner's amendment of 2026-09-28 ("Yes, 8
# hours (Recommended)"), and a setting since OWNER-DECISIONS 459b
# (`REBUILD_TIMEOUT_S`, at most 23 hours). The plan's number is the default.


def test_rebuild_job_timeout_default_matches_plan() -> None:
    from django.conf import settings

    from config.procrastinate import REBUILD_TIMEOUT_S

    assert settings.REBUILD_TIMEOUT_DEFAULT_S == 8 * 60 * 60
    assert settings.REBUILD_TIMEOUT_MAX_S == 23 * 60 * 60
    assert REBUILD_TIMEOUT_S == settings.REBUILD_TIMEOUT_DEFAULT_S, "unset in the test env"


# --- Jurisdiction crossings --------------------------------------------------
# PLAN.md: "Crossings shorter than a configurable minimum, default 0.1 mile,
# are collapsed unless a control point lies inside them ..."


def test_default_min_crossing_matches_plan() -> None:
    """160.9344 m is 0.1 mile by the standard 1609.344 m/mile conversion,
    written out here rather than computed from `routemaker.geo.METRES_PER_MILE`
    so that constant moving cannot silently drag this one with it."""
    from pipeline.crossings import DEFAULT_MIN_CROSSING_M

    assert DEFAULT_MIN_CROSSING_M == pytest.approx(160.9344)


# --- Compose memory limits ---------------------------------------------------
# PLAN.md: "Compose memory limits: each Valhalla 2 GB, Photon 3 GB, PostGIS
# 4 GB, rebuild 8 GB, renderer 1 GB, bot 512 MB, API 2 GB, worker 2 GB, Caddy
# 256 MB, migrate 256 MB ..."

PLAN_MEMORY_LIMITS = {
    # "each Valhalla 2 GB" until Road Bike's weekend router (the owner, 2026-11-08, "New weekend
    # graph"): the four default routers at 1856M each keep the swap-time peak at 32.0G with it
    # (scripts/check_compose_limits.py; PLAN.md says so).
    "valhalla-standard": "1856M",
    "valhalla-no-trail": "1856M",
    "valhalla-ebike": "1856M",
    # The weekend graph's router too (owner, 2026-09-27).
    "valhalla-weekend": "1856M",
    # The off-road graph for Gravel and Mountain Goat (OWNER-DECISIONS 291(2)) and the
    # Mountain Bike graph (docs/MTB-TOPO-PLAN.md, slice 6): one worker each inside 768M,
    # the 1536M the off-road router had alone, which keeps the swap-time peak at 32.0G.
    "valhalla-offroad": "768M",
    "valhalla-mtb": "768M",
    # The Road Bike graph (2026-11-02), one worker in 768M too; the check holds at 32.0G because
    # it no longer counts the `unbuilt` services (scripts/check_compose_limits.py).
    "valhalla-paved": "768M",
    # Road Bike's weekend graph (2026-11-08, "New weekend graph"), one worker in 768M.
    "valhalla-paved-weekend": "768M",
    "photon": "3G",
    "postgis": "4G",
    "rebuild": "8G",
    "renderer": "1G",
    "bot": "512M",
    "api": "2G",
    "worker": "2G",
    "caddy": "256M",
    "migrate": "256M",
}


def _memory_mb(value: str) -> float:
    text = value.strip().upper()
    if text.endswith("G"):
        return float(text[:-1]) * 1024
    if text.endswith("M"):
        return float(text[:-1])
    raise ValueError(f"unrecognised memory limit: {value!r}")


@pytest.mark.parametrize("service", sorted(PLAN_MEMORY_LIMITS))
def test_compose_memory_limit_matches_plan(service: str) -> None:
    compose = yaml.safe_load((REPO / "compose.yaml").read_text())
    limits = compose["services"][service].get("deploy", {}).get("resources", {}).get("limits", {})
    assert "memory" in limits, f"{service} declares no memory limit"
    assert _memory_mb(limits["memory"]) == _memory_mb(PLAN_MEMORY_LIMITS[service]), (
        f"{service}: PLAN.md states {PLAN_MEMORY_LIMITS[service]}"
    )


def test_every_compose_memory_limit_is_covered_by_plan() -> None:
    """A service PLAN names but this table forgot would otherwise pass by
    omission rather than by being checked."""
    compose = yaml.safe_load((REPO / "compose.yaml").read_text())
    assert set(compose["services"]) == set(PLAN_MEMORY_LIMITS)
