"""The beta runs the nightly road facts check, which feeds its re-rate agent (the owner,
2026-12-22: agreed drafts go on the map that night; with the check off the agent had nothing to
rate), and turns the junction check off: junction re-rates run at home."""

from pathlib import Path

from config import procrastinate

ROOT = Path(__file__).resolve().parent.parent


def test_each_switch_reads_one(monkeypatch):
    for switch in ("RATED_FACTS_CHECK_OFF", "JUNCTION_FACTS_CHECK_OFF"):
        monkeypatch.delenv(switch, raising=False)
        assert procrastinate.facts_check_off(switch) is False
        monkeypatch.setenv(switch, "1")
        assert procrastinate.facts_check_off(switch) is True
        monkeypatch.setenv(switch, "0")
        assert procrastinate.facts_check_off(switch) is False
    monkeypatch.setenv("JUNCTION_FACTS_CHECK_OFF", "1")
    monkeypatch.delenv("RATED_FACTS_CHECK_OFF", raising=False)
    assert procrastinate.facts_check_off() is False


def _worker_block() -> list[str]:
    # The file uses compose's own tags, so it is read as text: the worker's block ends at the next
    # service (a line indented by exactly two spaces).
    lines = (ROOT / "compose.beta.yaml").read_text().split("\n  worker:", 1)[1].splitlines()[1:]
    block = []
    for line in lines:
        if line.startswith("  ") and not line.startswith("   ") and line.strip():
            break
        block.append(line.strip())
    return block


def test_the_beta_worker_runs_the_road_check_and_not_the_junction_check():
    block = _worker_block()
    assert 'JUNCTION_FACTS_CHECK_OFF: "1"' in block
    assert not any(line.startswith("RATED_FACTS_CHECK_OFF") for line in block)
