"""Which step a running plan is on, for the page that waits for it (Stephen, 2026-12-29: "like
which step it's on").

The page names its plan (`X-Plan-Id`) and asks GET /api/route/progress/{plan_id} while it waits.
The plan's own marks (`core.timing`) say where it is, and each new step is kept in the memcached
the api's workers share (`route_cache`), as a step's name under a keyed digest of the client's
address and the plan's id: no place, no address, gone in KEEP_S. With no shared cache, or one that
fails, nothing is kept, and the page says only that it is planning.
"""

from __future__ import annotations

import logging

from . import plan_cancel, route_cache

logger = logging.getLogger(__name__)

# Longer than any plan runs (`routing.LONGEST_PLAN_BUDGET_S`), within the 2 minutes a rider's
# plan may be kept.
KEEP_S = 110

# The steps, in order.
STEPS = ("route", "compare", "calm", "crossings", "answer")
# The step that begins as each mark or step of the plan (`timing.Timings`) ends.
_AFTER = {
    "route": "compare",
    "direct_fit": "calm",
    "steep": "crossings",
    "search": "answer",
}


def _name(request, plan: str) -> str:
    return f"plan-step:{plan_cancel._key(request, plan)}"


class Progress:
    """Keeps the step of one plan as its timings pass it. It never goes back: a plan made again
    inside the request (`routing.plan`'s rounds) stays at the step it had reached."""

    def __init__(self, shared, name: str) -> None:
        self._shared = shared
        self._name = name
        self._at = -1
        self._to("route")

    def passed(self, mark: str) -> None:
        step = _AFTER.get(mark)
        if step is not None:
            self._to(step)

    def _to(self, step: str) -> None:
        at = STEPS.index(step)
        if at <= self._at:
            return
        self._at = at
        try:
            # The shared cache keeps bytes only (`settings.BytesOnlySerde`).
            self._shared.set(self._name, step.encode(), KEEP_S)
        except Exception:  # noqa: BLE001 - the plan goes on; the page says only "planning"
            logger.info("a plan's step could not be kept", exc_info=True)


def begin(request) -> Progress | None:
    """The progress of a request that names its plan, where the workers share a cache."""
    plan = plan_cancel.plan_id(request.META.get(plan_cancel.PLAN_ID_HEADER))
    shared = route_cache._shared() if plan is not None else None
    return None if shared is None else Progress(shared, _name(request, plan))


def read(request, plan: str) -> str | None:
    """The step this client's plan is on, or None where none is known."""
    shared = route_cache._shared() if plan_cancel.plan_id(plan) is not None else None
    if shared is None:
        return None
    try:
        kept = shared.get(_name(request, plan.strip()))
        step = kept.decode() if kept else None
    except Exception:  # noqa: BLE001
        logger.info("a plan's step could not be read", exc_info=True)
        return None
    return step if step in STEPS else None
