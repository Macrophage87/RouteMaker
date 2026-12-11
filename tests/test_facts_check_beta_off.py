"""The nightly facts checks feed Review, which lives at home only: the beta turns them off so
its re-rate agent never spends on roads nobody there reviews (v0.37.0 release review, ops)."""

from pathlib import Path

from config import procrastinate

ROOT = Path(__file__).resolve().parent.parent


def test_the_switch_reads_one(monkeypatch):
    monkeypatch.delenv("RATED_FACTS_CHECK_OFF", raising=False)
    assert procrastinate.facts_check_off() is False
    monkeypatch.setenv("RATED_FACTS_CHECK_OFF", "1")
    assert procrastinate.facts_check_off() is True
    monkeypatch.setenv("RATED_FACTS_CHECK_OFF", "0")
    assert procrastinate.facts_check_off() is False


def test_the_beta_worker_turns_the_checks_off():
    # The file uses compose's own tags, so it is read as text: the line sits in the worker's block,
    # which ends at the next service (a line indented by exactly two spaces).
    lines = (ROOT / "compose.beta.yaml").read_text().split("\n  worker:", 1)[1].splitlines()[1:]
    block = []
    for line in lines:
        if line.startswith("  ") and not line.startswith("   ") and line.strip():
            break
        block.append(line)
    assert any(line.strip() == 'RATED_FACTS_CHECK_OFF: "1"' for line in block)
