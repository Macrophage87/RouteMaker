"""Under CI a skip passes only with a reason tests/ci_skips.txt lists (tests/conftest.py)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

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
        ("needs a Docker daemon and caddy:2@sha256:abc already present", False),
        ("docker is not installed", False),
        ("needs bash", False),
        ("no PostgreSQL server to run against", False),
    ],
)
def test_the_list_names_only_what_ci_cannot_run(reason: str, allowed: bool) -> None:
    assert conftest.ci_skip_allowed(reason) is allowed


def _run_module(tmp_path, ci: bool) -> subprocess.CompletedProcess:
    """A module that skips itself while it is collected, run with this conftest as a plugin."""
    (tmp_path / "test_mod.py").write_text(
        'import pytest\npytest.importorskip("no_such_module_here")\n\n\ndef test_x():\n    pass\n'
    )
    env = {k: v for k, v in os.environ.items() if k != "CI"}
    tests = Path(conftest.__file__).parent
    env["PYTHONPATH"] = os.pathsep.join([str(tests), str(tests.parent / "src")])
    if ci:
        env["CI"] = "true"
    return subprocess.run(
        [sys.executable, "-m", "pytest", "test_mod.py", "-p", "conftest", "-q"]
        + ["-p", "no:randomly", "-p", "no:cacheprovider", "-p", "no:xdist"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )


def test_a_module_skipped_while_collected_fails_under_ci(tmp_path) -> None:
    done = _run_module(tmp_path, ci=True)
    assert done.returncode != 0, done.stdout
    assert "tests/ci_skips.txt does not list" in done.stdout


def test_a_module_skipped_while_collected_stays_a_skip_outside_ci(tmp_path) -> None:
    done = _run_module(tmp_path, ci=False)
    assert done.returncode in (0, 5), done.stdout
    assert "1 skipped" in done.stdout
