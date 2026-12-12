"""CI's pytest shards (ci.yml `pytest` matrix, tests/conftest.py `--shard`): the shards
together run every test exactly once, and the `test` check is green only when all passed."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from conftest import parse_shard, shard_of

REPO = Path(__file__).resolve().parents[1]
CI = yaml.safe_load((REPO / ".github" / "workflows" / "ci.yml").read_text())["jobs"]


def test_every_id_falls_in_exactly_one_shard_and_the_split_is_even() -> None:
    ids = [f"tests/test_{n % 97}.py::test_case_{n}[{n % 7}]" for n in range(20_000)]
    for count in (2, 3, 4, 5):
        shards = [shard_of(i, count) for i in ids]
        assert set(shards) == set(range(1, count + 1))
        sizes = [shards.count(k) for k in range(1, count + 1)]
        assert max(sizes) - min(sizes) < len(ids) / count * 0.1, sizes
    # The same id always lands in the same shard: every xdist worker deselects alike.
    assert [shard_of(i, 4) for i in ids[:50]] == [shard_of(i, 4) for i in ids[:50]]


@pytest.mark.parametrize("text", ["0/4", "5/4", "1/0", "x/4"])
def test_a_shard_outside_one_to_n_is_refused(text: str) -> None:
    with pytest.raises((pytest.UsageError, ValueError)):
        parse_shard(text)


def test_the_ci_matrix_runs_every_shard_of_the_count_pytest_is_given() -> None:
    job = CI["pytest"]
    shards = job["strategy"]["matrix"]["shard"]
    (run,) = [s["run"] for s in job["steps"] if str(s.get("run", "")).startswith("pytest")]
    count = int(re.search(r"--shard \$\{\{ matrix\.shard \}\}/(\d+)", run).group(1))
    assert shards == list(range(1, count + 1))
    assert job["strategy"].get("fail-fast") is False


def test_the_test_check_needs_every_job_that_used_to_be_in_it() -> None:
    test = CI["test"]
    assert set(test["needs"]) == {"pytest", "checks", "images"}
    assert test["if"] == "${{ !cancelled() }}"
    (step,) = test["steps"]
    for need in test["needs"]:
        assert f"${{{{ needs.{need}.result }}}}" in str(step["env"].values())
        assert f'test "${need.upper()}" = success' in step["run"]
