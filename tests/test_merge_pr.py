"""scripts/merge_pr.py: what stops a pull request merging into a release branch."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("merge_pr", REPO / "scripts/merge_pr.py")
merge_pr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(merge_pr)

TEMPLATE = (REPO / ".github/pull_request_template.md").read_text(encoding="utf-8")
FILLED = """## What I tried, and what happened

Planned Bethesda to DC at 390 px; the note shows once.

## Where else this is used or described

Searched `laterLook`: Go, Plan, the connector and routing.html, all changed.
"""


def pull(**changes: object) -> dict:
    return {
        "state": "open",
        "mergeable": True,
        "base": {"ref": "release/v0.48.0"},
        "head": {"sha": "a" * 40},
        "labels": [],
        "body": FILLED,
        **changes,
    }


def refusals(pr: dict, release: dict | None = None, tags: tuple[str, ...] = (), **kw) -> str:
    return "\n".join(
        merge_pr.refusals(pr, release, list(tags), kw.get("head", "a" * 40), kw.get("dirty", False))
    )


def test_a_filled_in_pull_request_may_merge() -> None:
    assert refusals(pull(), tags=("v0.47.0",)) == ""


@pytest.mark.parametrize("body", [TEMPLATE, "", None, FILLED.replace("Planned Bethesda", "x")[:60]])
def test_a_blank_answer_stops_it(body: str | None) -> None:
    assert "Where else this is used or described" in refusals(pull(body=body))


def test_the_untouched_template_leaves_both_questions_blank() -> None:
    for question in merge_pr.QUESTIONS:
        assert f"## {question}" in TEMPLATE
        assert merge_pr.answer(TEMPLATE, question) == ""


def test_an_answer_ends_at_the_next_heading_and_leaves_out_comments() -> None:
    body = "## What I tried, and what happened\r\n<!-- hint -->\r\nRode it.\r\n## Next\r\nno"
    assert merge_pr.answer(body, merge_pr.QUESTIONS[0]) == "Rode it."


def test_a_tagged_release_takes_no_more() -> None:
    assert "already tagged" in refusals(pull(), tags=("v0.48.0",))


def test_a_frozen_branch_takes_only_review_fixes() -> None:
    release = {"number": 1900, "labels": [{"name": "in-review"}]}
    assert "frozen for review (#1900)" in refusals(pull(), release)
    assert refusals(pull(labels=[{"name": "review-fix"}]), release) == ""


def test_main_is_never_its_target() -> None:
    assert "release branches only" in refusals(pull(base={"ref": "main"}))


def test_it_checks_the_code_it_merges() -> None:
    assert "checkout is at" in refusals(pull(), head="b" * 40)
    assert "uncommitted" in refusals(pull(), dirty=True)


def test_the_front_end_runs_only_when_it_changed() -> None:
    assert not any("npm" in cmd for cmd in merge_pr.commands(["src/core/api.py"]))
    assert sum("npm" in cmd for cmd in merge_pr.commands(["frontend/src/App.tsx"])) == 3
