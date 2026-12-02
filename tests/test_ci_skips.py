"""Under CI a skip passes only with a reason tests/ci_skips.txt lists (tests/conftest.py)."""

from __future__ import annotations

import conftest
import pytest


class _Outcome:
    def __init__(self, report) -> None:
        self.report = report

    def get_result(self):
        return self.report


class _Report:
    def __init__(self, reason: str) -> None:
        self.skipped = True
        self.outcome = "skipped"
        self.longrepr = ("tests/test_x.py", 3, f"Skipped: {reason}")


def _after_the_hook(reason: str) -> _Report:
    report = _Report(reason)
    hook = conftest.pytest_runtest_makereport(None, None)
    next(hook)
    with pytest.raises(StopIteration):
        hook.send(_Outcome(report))
    return report


def test_a_skip_ci_does_not_list_fails_under_ci(monkeypatch) -> None:
    monkeypatch.setenv("CI", "true")
    report = _after_the_hook("shellcheck is not installed")
    assert report.outcome == "failed"
    assert "tests/ci_skips.txt does not list" in report.longrepr


def test_a_listed_skip_stays_a_skip_under_ci(monkeypatch) -> None:
    monkeypatch.setenv("CI", "true")
    reason = "no valhalla_build_tiles, valhalla_service, osmium on PATH; run scripts/x.sh"
    assert _after_the_hook(reason).outcome == "skipped"


def test_outside_ci_every_skip_stays_a_skip(monkeypatch) -> None:
    monkeypatch.delenv("CI", raising=False)
    assert _after_the_hook("anything at all").outcome == "skipped"


@pytest.mark.parametrize(
    "reason, allowed",
    [
        ("CI ran the front-end suite in its own step (frontend-build.sh)", True),
        ("install refuses root", True),
        ("needs a Docker daemon and caddy:2@sha256:abc already present", True),
        ("docker is not installed", False),
        ("needs bash", False),
        ("no PostgreSQL server to run against", False),
    ],
)
def test_the_list_names_only_what_ci_cannot_run(reason: str, allowed: bool) -> None:
    assert conftest.ci_skip_allowed(reason) is allowed
