"""The beta's release agent (OWNER-DECISIONS 431): scripts/beta/auto-release.sh and the
decisions it acts on, scripts/beta/cd_logic.py (docs/BETA-RUNBOOK.md, "Continuous deployment").

The logic is tested directly: the strict semver picker, the GitHub check-run verdict, the gate
(what may deploy by itself and what needs the owner), and the rollback plan. The shell agent is
run against a throwaway git origin with stub docker, curl, compose and smoke-test, so nothing
here touches a stack, a server, GitHub or the network.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
BETA = REPO / "scripts" / "beta"
AGENT = BETA / "auto-release.sh"
sys.path.insert(0, str(BETA))
import cd_logic  # noqa: E402

needs_git = pytest.mark.skipif(
    shutil.which("git") is None or shutil.which("bash") is None, reason="needs git and bash"
)


# --- the semver picker ---


@pytest.mark.parametrize(
    "tag, expected",
    [
        ("v0.1.0", (0, 1, 0)),
        ("v1.20.300", (1, 20, 300)),
        ("v10.0.0", (10, 0, 0)),
        ("0.1.0", None),
        ("v0.1", None),
        ("v0.1.0.1", None),
        ("v01.1.0", None),
        ("v0.01.0", None),
        ("v1.2.3-rc1", None),
        ("v1.2.3+build", None),
        ("V1.2.3", None),
        ("v1.2.3\n", None),
        (" v1.2.3", None),
        ("v1.2.x", None),
        ("release-1.2.3", None),
        ("v1.2.3.", None),
    ],
)
def test_only_a_strict_vxyz_is_a_release(tag: str, expected) -> None:
    assert cd_logic.parse_semver(tag) == expected


def test_the_highest_newer_release_is_picked_numerically_not_by_text() -> None:
    tags = ["v0.1.0", "v0.2.0", "v0.10.0", "v0.9.9", "v1.0.0-rc1", "v01.0.0", "junk"]
    assert cd_logic.pick_release(tags, "v0.1.0") == "v0.10.0"
    assert cd_logic.pick_release(tags, "v0.10.0") is None
    assert cd_logic.pick_release(["v0.1.0"], "v0.1.0") is None
    # an older tag is never offered, whatever else is there
    assert cd_logic.pick_release(["v0.0.9", "v0.1.0"], "v0.2.0") is None


def test_a_deployed_tag_that_is_not_strict_is_refused() -> None:
    with pytest.raises(ValueError):
        cd_logic.pick_release(["v0.2.0"], "v0.1")


# --- the GitHub check run ---

SHA = "a" * 40


def run_(**fields) -> dict:
    base = {
        "id": 1,
        "name": "test",
        "head_sha": SHA,
        "status": "completed",
        "conclusion": "success",
        "app": {"slug": "github-actions"},
    }
    base.update(fields)
    return base


@pytest.mark.parametrize(
    "runs, verdict",
    [
        ([run_()], "green"),
        ([run_(conclusion="failure")], "red"),
        ([run_(conclusion="cancelled")], "red"),
        ([run_(conclusion="skipped")], "red"),
        ([run_(status="in_progress", conclusion=None)], "pending"),
        ([run_(status="queued", conclusion=None)], "pending"),
        ([], "pending"),
        # not this check, not this commit, not GitHub Actions: none of them count
        ([run_(name="lint")], "pending"),
        ([run_(head_sha="b" * 40)], "pending"),
        ([run_(app={"slug": "someone-else"})], "pending"),
        # a re-run supersedes the earlier result, both ways
        ([run_(id=1, conclusion="failure"), run_(id=2)], "green"),
        ([run_(id=2, conclusion="failure"), run_(id=1)], "red"),
        ([run_(id=1), run_(id=2, status="in_progress", conclusion=None)], "pending"),
    ],
)
def test_the_ci_verdict(runs: list, verdict: str) -> None:
    assert cd_logic.ci_verdict({"check_runs": runs}, SHA) == verdict


@pytest.mark.parametrize(
    "a11y, verdict",
    [
        ({}, "green"),
        ({"conclusion": "failure"}, "red"),
        ({"status": "in_progress", "conclusion": None}, "pending"),
    ],
)
def test_a_release_needs_the_a11y_check_green_too(a11y: dict, verdict: str) -> None:
    runs = [run_(), run_(id=2, name="a11y", **a11y)]
    assert cd_logic.ci_verdicts({"check_runs": runs}, SHA) == verdict
    # No a11y run at all is not green: it has not run yet.
    assert cd_logic.ci_verdicts({"check_runs": [run_()]}, SHA) == "pending"
    # A red test run is red whatever the a11y run says.
    runs = [run_(conclusion="failure"), run_(id=2, name="a11y", status="queued", conclusion=None)]
    assert cd_logic.ci_verdicts({"check_runs": runs}, SHA) == "red"


def test_a_malformed_check_run_answer_is_pending_not_green() -> None:
    assert cd_logic.ci_verdict({}, SHA) == "pending"
    assert cd_logic.ci_verdict({"check_runs": None}, SHA) == "pending"
    done = subprocess.run(
        [sys.executable, str(BETA / "cd_logic.py"), "ci-verdict", "--sha", SHA],
        input="not json",
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.stdout.strip() == "pending"


def test_none_only_when_no_run_of_either_check_is_on_the_commit() -> None:
    # Before: no run and a queued run were both "pending", so a merged pull request's green head
    # stood in for a commit whose own run was still going (or whose a11y was red, test queued).
    none = {"check_runs": [run_(name="lint"), run_(app={"slug": "someone-else"})]}
    assert cd_logic.ci_verdicts(none, SHA, none=True) == "none"
    assert cd_logic.ci_verdicts(none, SHA) == "pending"
    queued = {"check_runs": [run_(status="queued", conclusion=None)]}
    assert cd_logic.ci_verdicts(queued, SHA, none=True) == "pending"
    red = {"check_runs": [run_(name="a11y", conclusion="failure")]}
    assert cd_logic.ci_verdicts(red, SHA, none=True) == "red"
    done = subprocess.run(
        [sys.executable, str(BETA / "cd_logic.py"), "ci-verdict", "--sha", SHA, "--none"],
        input="not json",
        capture_output=True,
        text=True,
        check=True,
    )
    assert done.stdout.strip() == "none"


HEAD = "b" * 40


def pull_(**fields) -> dict:
    """One entry of GET /commits/{sha}/pulls: the release pull request, squash-merged as SHA."""
    base = {
        "number": 12,
        "state": "closed",
        "merged_at": "2026-11-28T12:00:00Z",
        "merge_commit_sha": SHA,
        "head": {"sha": HEAD},
        "base": {"ref": "main"},
    }
    base.update(fields)
    return base


@pytest.mark.parametrize(
    "pulls, found",
    [
        ([pull_()], (12, HEAD)),
        # the same pull request twice is still one
        ([pull_(), pull_()], (12, HEAD)),
        # one that only contains the commit, or was closed unmerged, or merged elsewhere, is no
        # evidence; the merged one beside it still is
        ([pull_(number=3, merge_commit_sha="c" * 40), pull_()], (12, HEAD)),
        ([pull_(merged_at=None)], None),
        ([pull_(base={"ref": "release/v0.32.0"})], None),
        ([], None),
        # two that disagree: no verdict from either (it errs closed)
        ([pull_(), pull_(number=13, head={"sha": "c" * 40})], None),
        # not what GitHub sends
        ([pull_(number="12")], None),
        ([pull_(number=True)], None),
        ([pull_(head={"sha": "B" * 40})], None),
        ([pull_(head=None)], None),
        ({"message": "API rate limit exceeded"}, None),
        (None, None),
    ],
)
def test_the_pull_request_merged_as_a_commit(pulls, found) -> None:
    assert cd_logic.merged_pr(pulls, SHA) == found


def test_the_merged_pull_request_from_the_command_line() -> None:
    def run(text: str) -> str:
        return subprocess.run(
            [sys.executable, str(BETA / "cd_logic.py"), "merged-pr", "--sha", SHA],
            input=text,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    assert run(json.dumps([pull_()])) == f"12 {HEAD}"
    assert run("not json") == "" and run("") == ""


# --- the front end's lockfile ---

LOCK = {
    "name": "routemaker-frontend",
    "version": "0.12.2",
    "lockfileVersion": 3,
    "requires": True,
    "packages": {
        "": {"name": "routemaker-frontend", "version": "0.12.2", "dependencies": {"a": "^1"}},
        "node_modules/a": {"version": "1.0.0", "resolved": "https://example.org/a-1.0.0.tgz"},
    },
}


def _lock(version: str = "0.12.2", dep: str = "1.0.0", lockfile: int = 3) -> str:
    lock = json.loads(json.dumps(LOCK))
    lock["version"] = lock["packages"][""]["version"] = version
    lock["packages"]["node_modules/a"]["version"] = dep
    lock["lockfileVersion"] = lockfile
    return json.dumps(lock, indent=2) + "\n"


def test_the_lockfile_hash_ignores_the_release_version() -> None:
    before = cd_logic.lock_hash(_lock())
    # The release procedure bumps both version fields: the same node_modules still fits.
    assert cd_logic.lock_hash(_lock(version="0.12.3")) == before
    # So does a reformat npm might make.
    assert cd_logic.lock_hash(json.dumps(json.loads(_lock()))) == before
    # A dependency's version is not the release's: a new hash.
    assert cd_logic.lock_hash(_lock(dep="1.0.1")) != before
    assert cd_logic.lock_hash(_lock(lockfile=2)) != before


def test_the_lockfile_hash_from_the_command_line_and_of_text_that_is_not_json() -> None:
    done = subprocess.run(
        [sys.executable, str(BETA / "cd_logic.py"), "lock-hash"],
        input=_lock(),
        capture_output=True,
        text=True,
        check=True,
    )
    assert done.stdout.strip() == cd_logic.lock_hash(_lock())
    assert cd_logic.lock_hash("not json") == hashlib.sha256(b"not json").hexdigest()


def test_the_runbook_sends_node_modules_under_the_agent_s_hash() -> None:
    runbook = (REPO / "docs" / "BETA-RUNBOOK.md").read_text()
    assert "scripts/beta/cd_logic.py lock-hash < frontend/package-lock.json" in runbook
    assert "sha256sum frontend/package-lock.json" not in runbook


# --- the gate ---

VALHALLA = {
    "mjolnir": {"max_cache_size": 100, "hierarchy": True, "tile_extract": "/data/x.tar"},
    "logging": {"type": "std_out", "color": False},
    "service_limits": {"bicycle": {"max_distance": 500000}},
    "additional_data": {"elevation": "/data/elevation"},
}


def _vjson(**changes) -> str:
    data = json.loads(json.dumps(VALHALLA))
    for dotted, value in changes.items():
        node = data
        *parents, leaf = dotted.split("__")
        for key in parents:
            node = node[key]
        node[leaf] = value
    return json.dumps(data)


@pytest.mark.parametrize(
    "changes, kind",
    [
        ({}, "none"),
        ({"logging__color": True}, "runtime"),
        ({"service_limits__bicycle__max_distance": 1}, "runtime"),
        ({"mjolnir__max_cache_size": 200}, "runtime"),
        ({"mjolnir__hierarchy": False}, "build"),
        ({"mjolnir__tile_extract": "/data/y.tar"}, "build"),
        ({"additional_data__elevation": "/data/z"}, "build"),
        ({"mjolnir__max_cache_size": 200, "mjolnir__hierarchy": False}, "build"),
        ({"brand_new_section": {"a": 1}}, "build"),
    ],
)
def test_a_valhalla_config_change_is_runtime_only_when_every_key_is(changes, kind) -> None:
    assert cd_logic.valhalla_change(_vjson(), _vjson(**changes))[0] == kind


def test_a_valhalla_config_added_removed_or_broken_is_a_build_change() -> None:
    assert cd_logic.valhalla_change(None, _vjson())[0] == "build"
    assert cd_logic.valhalla_change(_vjson(), None)[0] == "build"
    assert cd_logic.valhalla_change(_vjson(), "{")[0] == "build"


def _gate(files: dict[str, tuple[str | None, str | None]], compose_diff: str = "") -> dict:
    changes = [("M", path) for path in files]
    return cd_logic.gate(
        changes, lambda side, path: files[path][0 if side == "old" else 1], compose_diff
    )


def test_a_code_only_release_deploys_with_no_optional_steps() -> None:
    result = _gate({"src/core/api.py": ("a", "b"), "docs/BETA-RUNBOOK.md": ("a", "b")})
    assert result["verdict"] == "deploy" and result["reasons"] == []
    assert not any(result[k] for k in ("frontend", "migrations", "routers_restart"))
    assert result["changed_files"] == 1  # the doc does not count


def test_documentation_ci_and_the_phone_app_alone_change_nothing_on_the_server() -> None:
    result = _gate(
        {
            "PLAN.md": ("a", "b"),
            ".github/workflows/ci.yml": ("a", "b"),
            "mobile/android/app/src/main/assets/routemaker-compat.js": ("a", "b"),
        }
    )
    assert result["verdict"] == "deploy" and result["changed_files"] == 0


@pytest.mark.parametrize(
    "path",
    [
        "deploy/beta/nginx-routemaker.conf.template",
        "deploy/beta/401.html",
        "deploy/beta/502.html",
        "deploy/beta/a-file-added-later.conf",
        "scripts/prepare_data_root.sh",
        "lua/graph.lua",
        "lua/routemaker_remap.lua",
        "valhalla/vendor/VERSION",
        "src/pipeline/schema.py",
        "src/pipeline/variants.py",
        "src/pipeline/tiles.py",
        "docker/api.Dockerfile",
        "docker/requirements.txt",
        "docker/requirements-api.txt",
        "docker/api-entrypoint.sh",
    ],
)
def test_a_release_that_needs_the_owner_stops(path: str) -> None:
    result = _gate({path: ("a", "b")})
    assert result["verdict"] == "stop"
    assert any(path in reason for reason in result["reasons"])


def test_an_env_template_change_is_a_note_not_a_stop() -> None:
    # Before: v0.31.0's commented ANTHROPIC_* lines in the template held the release for a hand
    # ship. After: the report says to compare .env with it, and the release deploys.
    result = _gate({"deploy/beta/env.beta.template": ("A=1\n", "A=1\n# B=\n")})
    assert result["verdict"] == "deploy" and result["reasons"] == []
    assert result["notes"] == [
        "deploy/beta/env.beta.template: the env template changed: compare .env with it"
    ]
    # The nginx site beside it still stops.
    result = _gate(
        {
            "deploy/beta/env.beta.template": ("A=1\n", "A=2\n"),
            "deploy/beta/nginx-routemaker.conf.template": ("a", "b"),
        }
    )
    assert result["verdict"] == "stop"
    assert [r.split(":")[0] for r in result["reasons"]] == [
        "deploy/beta/nginx-routemaker.conf.template"
    ]
    assert (REPO / cd_logic.ENV_TEMPLATE).is_file()


def test_every_stop_prefix_names_a_path_that_exists() -> None:
    """A prefix naming nothing in the repository guards nothing (review sec-infra-6)."""
    root = Path(__file__).resolve().parents[1]
    files = subprocess.run(
        ["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    for prefix, _why in cd_logic.STOP_PREFIXES:
        assert any(f == prefix or f.startswith(prefix) for f in files), prefix


@pytest.mark.parametrize(
    "path",
    [
        "deploy/nginx é.conf",
        "lua/a\\b.lua",
        'src/core/a"b.py',
        "src/core/tab\there.py",
        "src/core/a b.py",
        "docs/notes é.md",  # an odd name stops even where a plain one is ignored
        "src/core/\udcff.py",  # not UTF-8 (git's bytes, read with surrogateescape)
    ],
)
def test_an_odd_file_name_stops_the_release(path: str) -> None:
    result = _gate({path: ("a", "b")})
    assert result["verdict"] == "stop" and result["changed_files"] == 1
    assert len(result["reasons"]) == 1 and "file name" in result["reasons"][0]
    assert all(" " <= c <= "~" for c in result["reasons"][0])  # printable for the report


def test_git_s_nul_separated_name_status_is_read_exactly() -> None:
    assert cd_logic.parse_name_status_z("M\0src/a.py\0A\0lua/a\\b.lua\0") == [
        ("M", "src/a.py"),
        ("A", "lua/a\\b.lua"),
    ]
    assert cd_logic.parse_name_status_z("") == []
    for bad in ("M\0a\0A\0", "R100\0a\0", "M\0\0", 'M\tsrc/a.py\n"x"'):
        with pytest.raises(SystemExit):
            cd_logic.parse_name_status_z(bad)


@pytest.mark.parametrize("path", ["src/core/stress_tiles.py", "src/core/mass_tiles.py"])
def test_a_new_tile_format_deploys_and_asks_for_the_predraw(path: str) -> None:
    old = "X = 1\nFORMAT_VERSION = 5\n"
    bumped = _gate({path: (old, old.replace("5", "6"))})
    assert bumped["verdict"] == "deploy" and bumped["predraw"]
    assert any("FORMAT_VERSION changed (5 to 6)" in note for note in bumped["notes"])
    other = _gate({path: (old, old + "Y = 2\n")})
    assert other["verdict"] == "deploy" and not other["predraw"]


def test_the_predraw_flag_is_off_for_anything_else() -> None:
    result = _gate({"src/core/api.py": ("a", "b"), "src/core/tile_cache.py": ("a", "b")})
    assert result["verdict"] == "deploy" and not result["predraw"]


@pytest.mark.parametrize("router", ["offroad", "mtb"])
def test_a_trail_router_config_restarts_the_routers(router: str) -> None:
    # The trail routers run on the beta once their tiles are there (the owner, 2026-10-20).
    path = f"valhalla/valhalla-{router}.json"
    runtime = _gate({path: (_vjson(), _vjson(logging__color=True))})
    assert runtime["verdict"] == "deploy" and runtime["routers_restart"]
    build = _gate({path: (_vjson(), _vjson(mjolnir__hierarchy=False))})
    assert build["verdict"] == "stop"


def test_valhalla_runtime_settings_restart_the_routers_and_build_settings_stop() -> None:
    path = "valhalla/valhalla-standard.json"
    runtime = _gate({path: (_vjson(), _vjson(logging__color=True))})
    assert runtime["verdict"] == "deploy" and runtime["routers_restart"]
    build = _gate({path: (_vjson(), _vjson(mjolnir__hierarchy=False))})
    assert build["verdict"] == "stop" and not build["routers_restart"]


def test_migrations_run_unless_they_name_the_live_schema_or_one_is_removed() -> None:
    path = "src/core/migrations/0010_x.py"
    plain = _gate({path: (None, "operations = [AddField('a', 'b')]\n")})
    assert plain["verdict"] == "deploy" and plain["migrations"]
    live = _gate({path: (None, "RunSQL('alter table live.segment add x int')\n")})
    assert live["verdict"] == "stop"
    removed = _gate({path: ("operations = []\n", None)})
    assert removed["verdict"] == "stop"


def test_a_front_end_change_asks_for_a_build_and_notes_a_new_lockfile() -> None:
    plain = _gate({"frontend/src/App.svelte": ("a", "b")})
    assert plain["verdict"] == "deploy" and plain["frontend"] and not plain["lockfile_changed"]
    lock = _gate({"frontend/package-lock.json": ("a", "b")})
    assert lock["frontend"] and lock["lockfile_changed"]


@pytest.mark.parametrize(
    "diff, stops",
    [
        (
            "-    image: ghcr.io/valhalla/valhalla:3.5.1\n"
            "+    image: ghcr.io/valhalla/valhalla:3.6.0\n",
            True,
        ),
        ("+      - ${DATA_ROOT}/newthing:/data/newthing\n", True),
        ("-      - ${DATA_ROOT}/old:/data/old\n", False),
        ("-        limits: { memory: 1450M }\n+        limits: { memory: 1400M }\n", False),
        ("--- a/compose.yaml\n+++ b/compose.yaml\n", False),
    ],
)
def test_compose_image_changes_and_new_data_paths_stop(diff: str, stops: bool) -> None:
    result = _gate({"compose.beta.yaml": ("a", "b")}, diff)
    assert result["compose_changed"]
    assert (result["verdict"] == "stop") is stops


@pytest.mark.parametrize(
    "path",
    [
        "scripts/beta/auto-release.sh",
        "scripts/beta/cd_logic.py",
        "scripts/beta/receive-data.sh",
        "scripts/beta/frontend-build.sh",
        "scripts/beta/alert.sh",
    ],
)
def test_a_change_to_the_agent_itself_is_noted(path: str) -> None:
    assert _gate({path: ("a", "b")})["agent_changed"]
    assert not _gate({"scripts/beta/smoke-test.sh": ("a", "b")})["agent_changed"]


def test_every_file_the_agent_installs_is_an_agent_file() -> None:
    agent = AGENT.read_text()
    installed = set(re.findall(r'install -m [0-7]+ "\$here/([^"]+)" "\$cd_dir/bin/', agent))
    installed.add("auto-release.sh")  # installed as "$self"
    assert installed == {Path(f).name for f in cd_logic.AGENT_FILES}
    bin_line = next(line for line in agent.splitlines() if line.startswith("AGENT_BIN="))
    assert {e.split(":")[0] for e in bin_line.split('"')[1].split()} == installed


# --- the rollback plan ---


@pytest.mark.parametrize(
    "done, plan",
    [
        ([], []),
        (["stopped"], ["stop-app", "start-app", "smoke"]),
        (["stopped", "snapshot", "index_saved"], ["stop-app", "start-app", "smoke"]),
        (
            ["stopped", "snapshot", "index_saved", "checkout", "tag_set"],
            ["stop-app", "checkout-old", "tag-old", "gate", "start-app", "smoke"],
        ),
        (
            ["stopped", "snapshot", "index_saved", "checkout", "tag_set", "migrate"],
            [
                "stop-app",
                "checkout-old",
                "tag-old",
                "gate",
                "restore-db",
                "start-app",
                "predraw",
                "smoke",
            ],
        ),
        (
            ["stopped", "snapshot", "index_saved", "checkout", "tag_set", "frontend", "started"],
            [
                "stop-app",
                "checkout-old",
                "tag-old",
                "gate",
                "restore-index",
                "start-app",
                "smoke",
            ],
        ),
        (
            ["stopped", "snapshot", "checkout", "tag_set", "started", "routers"],
            [
                "stop-app",
                "checkout-old",
                "tag-old",
                "gate",
                "start-app",
                "restart-routers",
                "smoke",
            ],
        ),
        (
            ["stopped", "snapshot", "checkout", "tag_set", "started", "services"],
            [
                "stop-app",
                "checkout-old",
                "tag-old",
                "gate",
                "start-app",
                "recreate-services",
                "restart-routers",
                "smoke",
            ],
        ),
        # Without a migration the api and worker are never stopped: once swapped onto the new
        # image ("started") they are swapped back, and smoke-tested.
        (["index_saved", "checkout", "tag_set"], ["checkout-old", "tag-old", "gate"]),
        (
            ["index_saved", "checkout", "tag_set", "frontend", "started"],
            ["checkout-old", "tag-old", "gate", "restore-index", "start-app", "smoke"],
        ),
    ],
)
def test_the_rollback_plan(done: list, plan: list) -> None:
    assert cd_logic.rollback_plan(done) == plan


def test_the_database_is_restored_only_when_a_migration_ran() -> None:
    every = [s for s in cd_logic.STEPS if s != "migrate"]
    assert "restore-db" not in cd_logic.rollback_plan(every)
    assert "restore-db" in cd_logic.rollback_plan([*every, "migrate"])


def test_a_migration_without_a_snapshot_or_an_unknown_step_is_refused() -> None:
    with pytest.raises(ValueError):
        cd_logic.rollback_plan(["stopped", "migrate"])
    with pytest.raises(ValueError):
        cd_logic.rollback_plan(["stopped", "made-up"])


# --- the gate over real git history ---


def git(cwd: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    done = subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True, env=env, check=True
    )
    return done.stdout.strip()


def commit(repo: Path, files: dict[str, str], message: str = "change") -> str:
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        if name.endswith(".sh"):
            path.chmod(0o755)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


@needs_git
def test_the_gate_reads_git_history(tmp_path: Path) -> None:
    repo = tmp_path / "r"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    old = commit(repo, {"src/core/a.py": "x\n", "valhalla/valhalla-standard.json": _vjson()})
    new = commit(repo, {"valhalla/valhalla-standard.json": _vjson(logging__color=True)})
    result = cd_logic.git_gate(str(repo), old, new)
    assert result["verdict"] == "deploy" and result["routers_restart"]
    newer = commit(repo, {"deploy/beta/401.html": "<p>x</p>\n"})
    assert cd_logic.git_gate(str(repo), old, newer)["verdict"] == "stop"


@needs_git
def test_the_gate_sees_a_path_git_would_quote_and_stops(tmp_path: Path) -> None:
    # Without -z, git prints these quoted ("deploy/nginx \303\251.conf"), and no prefix matched.
    repo = tmp_path / "r"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    old = commit(repo, {"src/core/a.py": "x\n"})
    names = ["deploy/nginx é.conf", "lua/a\\b.lua", "src/core/tab\there.py"]
    new = commit(repo, {name: "x\n" for name in names})
    result = cd_logic.git_gate(str(repo), old, new)
    assert result["verdict"] == "stop" and result["changed_files"] == 3
    assert len(result["reasons"]) == 3
    assert all("file name" in reason for reason in result["reasons"])


@needs_git
def test_a_failed_compose_diff_fails_the_gate_closed(tmp_path: Path, monkeypatch) -> None:
    repo = tmp_path / "r"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    old = commit(repo, {"src/core/a.py": "x\n"})
    new = commit(repo, {"compose.beta.yaml": "services: {}\n"})
    real = cd_logic._git

    def fake(where: str, *args: str) -> subprocess.CompletedProcess:
        if "-U0" in args:
            return subprocess.CompletedProcess(args, 128, "", "fatal: boom")
        return real(where, *args)

    monkeypatch.setattr(cd_logic, "_git", fake)
    with pytest.raises(SystemExit):
        cd_logic.git_gate(str(repo), old, new)


# --- the agent, end to end against stubs ---

STUB_COMPOSE = """#!/bin/sh
# a stand-in for beta-compose.sh: records its arguments, starts nothing. With STUB_RUNNING=postgis
# it answers what receive-data.sh asks of a healthy postgis; STUB_PENDING=1 makes one migration
# pending until `migrate --noinput` has run. STUB_SYNC_RC: sync_upstreams' exit status.
echo "$*" >> "$STUB_LOG"
case "$*" in
  "ps --status running --services") [ -n "${STUB_RUNNING:-}" ] && printf '%s\\n' $STUB_RUNNING ;;
  # STUB_PAVED_UP=1: valhalla-paved is running; STUB_IDS: this project's container ids
  "ps -q --status running valhalla-paved") [ -n "${STUB_PAVED_UP:-}" ] && echo paved1 ;;
  # STUB_ROUTER_ENTRYPOINT: every router has a container, started with it
  "--profile offroad ps -a -q valhalla-"*) [ -n "${STUB_ROUTER_ENTRYPOINT:-}" ] && echo router1 ;;
  # STUB_ROUTERS_UP=1: every other router is running
  "ps -q --status running valhalla-"*) [ -n "${STUB_ROUTERS_UP:-}" ] && echo router1 ;;
  # STUB_LONG_UP=1: the very long trips' planner is running
  "ps -q --status running longtrips") [ -n "${STUB_LONG_UP:-}" ] && echo long1 ;;
  "up -d longtrips") exit "${STUB_LONG_RC:-0}" ;;
  # a router's container id: old-NAME, and new-NAME once `up -d photon ...` has run for each
  # router named in STUB_RECREATED (the ones whose compose settings changed)
  "ps -q valhalla-"*) r=${*##* }
    if grep -q "^up -d photon" "$STUB_LOG"; then
      case " ${STUB_RECREATED:-} " in *" $r "*) echo "new-$r"; exit 0 ;; esac
    fi
    echo "old-$r" ;;
  # STUB_LIVE_OLD=1: the last map update left live_old
  *"from pg_namespace where nspname = 'live_old'"*) echo "${STUB_LIVE_OLD:-0}" ;;
  # STUB_JUNCTION_OLD: the mark on the rated junctions the last switch set aside
  *"select obj_description(to_regnamespace('junction_old')"*) echo "${STUB_JUNCTION_OLD:-}" ;;
  # STUB_MISFIT: the rated table a release changed since; STUB_LIVE_OID: the served map's id
  *"select junction_old.misfit()"*) echo "${STUB_MISFIT:-}" ;;
  *"select to_regclass('live.segment')::oid"*) echo "${STUB_LIVE_OID:-}" ;;
  # STUB_TRADE_RC: the map tables' transaction fails
  *"ALTER SCHEMA live RENAME TO live_swap"*) exit "${STUB_TRADE_RC:-0}" ;;
  "ps -q") [ -n "${STUB_IDS:-}" ] && printf '%s\\n' $STUB_IDS ;;
  *"--format {{.Health}}"*) echo healthy ;;
  # STUB_DBS: the database names postgis lists
  *"select datname from pg_database"*) [ -n "${STUB_DBS:-}" ] && printf '%s\\n' $STUB_DBS ;;
  *pg_dump*) echo "PGDMP a fake dump" ;;
  *django_migrations*) echo t ;;
  *pg_stat_activity*) echo 0 ;;
  *"migrate --check"*) [ -n "${STUB_PENDING:-}" ] && [ ! -f "$STUB_MIGRATED" ] && exit 1 ;;
  *"migrate --noinput"*) touch "$STUB_MIGRATED"
    [ -n "${STUB_SLEEP_AT_MIGRATE:-}" ] && sleep "$STUB_SLEEP_AT_MIGRATE"
    # STUB_KILL_AT_*: the whole process group is signalled, as systemd stops a unit's cgroup
    [ -n "${STUB_KILL_AT_MIGRATE:-}" ] && kill -"$STUB_KILL_AT_MIGRATE" 0 ;;
  *sync_upstreams*) exit "${STUB_SYNC_RC:-0}" ;;
  # STUB_INDEX_RC: ensure_live_indexes fails
  *ensure_live_indexes*) exit "${STUB_INDEX_RC:-0}" ;;
  # the smoke test's one tile, warmed before it on a tile-format release
  *"predraw_stress_tiles --tile"*) ;;
  *predraw_stress_tiles*) [ -n "${STUB_KILL_AT_PREDRAW:-}" ] && kill -"$STUB_KILL_AT_PREDRAW" 0
    exit "${STUB_PREDRAW_RC:-0}" ;;
esac
exit 0
"""
STUB_SMOKE = """#!/bin/sh
echo "smoke $*" >> "$STUB_LOG"
echo "PASS  healthz (200)"
"""
STUB_SMOKE_FAILS = """#!/bin/sh
echo "smoke-new $*" >> "$STUB_LOG"
echo "FAIL  a route: expected 200, got 500"
exit 1
"""
STUB_CHECKER = """import os, sys
# STUB_GATE_FAIL=<a TAG>: the compose gate fails while .env's TAG is that one (and only then, so
# the rollback's gate on the previous release still passes)
tag = ""
for line in open(sys.argv[sys.argv.index("--env-file") + 1]):
    if line.startswith("TAG="):
        tag = line.strip()[4:]
if tag and tag == os.environ.get("STUB_GATE_FAIL"):
    print("beta compose: FAILED (stub)")
    sys.exit(1)
print("beta compose: ok")
"""
STUB_DOCKER = """#!/bin/sh
# a stand-in for docker: records its arguments. `run` acts out the three containers the agent
# runs: the front-end build (writes /out), the install (/src into /dest) and the restore
# (/saved into /dest).
echo "docker $*" >> "$STUB_LOG"
case "$*" in
  "image inspect"*) [ -n "${STUB_HAS_IMAGES:-}" ] && exit 0
    # on the host once `docker tag` has named it
    grep -q "^docker tag .* ${*##* }\\$" "$STUB_LOG" && exit 0; exit 1 ;;
  # STUB_PULL_RC: every pull fails
  pull*) exit "${STUB_PULL_RC:-0}" ;;
  # the front end's image, created and never started: `cp` copies STUB_FRONTEND_FILES out of it
  create*) echo cid1; exit 0 ;;
  "cp cid1:/frontend/. "*) cp -R "${STUB_FRONTEND_FILES:-/nonexistent}/." "${*##* }"; exit ;;
  "image ls"*) [ -n "${STUB_IMAGE_TAGS:-}" ] && printf '%s\n' $STUB_IMAGE_TAGS; exit 0 ;;
  build*)
    if [ -n "${STUB_BUILD_FAIL_ONCE:-}" ] && [ ! -f "$STUB_BUILD_FAIL_ONCE" ]; then
      : > "$STUB_BUILD_FAIL_ONCE"; exit 1
    fi
    exit "${STUB_BUILD_RC:-0}" ;;
  info*) [ -n "${STUB_DOCKER_ROOT:-}" ] && echo "$STUB_DOCKER_ROOT"; exit 0 ;;
  # STUB_STATS: MemUsage lines, "|" between them; STUB_STATS_RC: docker stats fails
  stats*) [ -n "${STUB_STATS_RC:-}" ] && exit "$STUB_STATS_RC"
    printf '%s\n' "${STUB_STATS:-}" | tr '|' '\n'; exit 0 ;;
  *Config.Entrypoint*) echo "${STUB_ROUTER_ENTRYPOINT:-}"; exit 0 ;;
  inspect*) echo "stub/postgis:16"; exit 0 ;;
  run*)
    out=""; src=""; dest=""; saved=""; tiles=""; prev=""
    for a in "$@"; do
      if [ "$prev" = "-v" ]; then
        case "$a" in
          *:/out) out=${a%:/out} ;;
          *:/src:ro) src=${a%:/src:ro} ;;
          *:/dest) dest=${a%:/dest} ;;
          *:/saved:ro) saved=${a%:/saved:ro} ;;
          *:/tiles) tiles=${a%:/tiles} ;;
        esac
      fi
      prev=$a
    done
    if [ -n "$tiles" ]; then
      # the link move: its script, run against the host directory mounted as /tiles
      seen=0
      while [ $# -gt 0 ]; do
        if [ "$seen" = 1 ]; then script=$1; shift; break; fi
        [ "$1" = -c ] && seen=1; shift
      done
      script=$(printf '%s' "$script" | sed "s|/tiles|$tiles|g")
      exec sh -c "$script" "$@"
    fi
    if [ -n "$out" ]; then
      [ -n "${STUB_FRONTEND_RC:-}" ] && exit "$STUB_FRONTEND_RC"
      mkdir -p "$out/assets"; echo x > "$out/assets/app-1.js"
      echo "<html>new</html>" > "$out/index.html"
    elif [ -n "$dest" ] && [ -n "$src" ]; then cp -R "$src/." "$dest/"
    elif [ -n "$dest" ] && [ -n "$saved" ]; then cp -R "$saved/." "$dest/"
    fi
    exit 0 ;;
esac
exit 0
"""
STUB_CURL = """#!/bin/sh
# GitHub's check-runs answer from $STUB_CI (a JSON file) with code $STUB_CI_CODE; 200 otherwise
out=""; url=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) out=$2; shift 2 ;;
    -w|-H|--max-time) shift 2 ;;
    -*) shift ;;
    *) url=$1; shift ;;
  esac
done
echo "curl $url" >> "$STUB_LOG"
case "$url" in
  # the image's attestations: $STUB_ATTEST (a JSON file) with code $STUB_ATTEST_CODE [200]
  https://api.github.com/*/attestations/*)
    [ -n "$out" ] && cat "${STUB_ATTEST:-/dev/null}" > "$out"
    printf '%s' "${STUB_ATTEST_CODE:-200}" ;;
  # the pull requests merged as a commit: $STUB_PULLS (JSON, [] unset), $STUB_PULLS_CODE [200]
  https://api.github.com/*/pulls*)
    if [ -n "$out" ]; then
      if [ -n "${STUB_PULLS:-}" ]; then cat "$STUB_PULLS" > "$out"; else echo "[]" > "$out"; fi
    fi
    printf '%s' "${STUB_PULLS_CODE:-200}" ;;
  https://api.github.com/*)
    [ -n "$out" ] && cat "$STUB_CI" > "$out"
    printf '%s' "${STUB_CI_CODE:-200}" ;;
  *) [ -n "$out" ] && [ "$out" != /dev/null ] && echo ok > "$out"; printf 200 ;;
esac
"""


STUB_DATE = """#!/bin/sh
# the hour from STUB_HOUR, for the deploy window; the UTC time of day from STUB_UTC (noon
# unless set, so no test lands in the backup slot by the clock); anything else from the real date
# (read in Washington's zone: asked in any other, it answers an hour no window holds)
if [ "$1" = "+%H" ] && [ -n "${STUB_HOUR:-}" ]; then
  [ "${TZ:-}" = America/New_York ] && echo "$STUB_HOUR" || echo 99; exit 0
fi
if [ "$1" = -u ] && [ "$2" = "+%H%M" ]; then echo "${STUB_UTC:-1200}"; exit 0; fi
# the zone's abbreviation: what a host without tzdata answers (the bare name) under STUB_NO_TZDATA
if [ "$1" = "+%Z" ]; then [ -n "${STUB_NO_TZDATA:-}" ] && echo America || echo EDT; exit 0; fi
exec REAL_DATE "$@"
"""
GITHUB = "https://github.com/Macrophage87/RouteMaker.git"
API = "ghcr.io/macrophage87/routemaker-api"
ROUTERS = "valhalla-standard valhalla-no-trail valhalla-ebike valhalla-weekend"
# A migration file: a release carrying one is deployed with the stop and the snapshot; any other
# release keeps the api and worker running and swaps them onto the new image.
MIG = {"src/core/migrations/0002_two.py": "from django.db import migrations\n"}


class Beta:
    """A throwaway origin, a beta checkout of it at v0.1.0, and a state directory."""

    def __init__(self, tmp: Path, extra: dict[str, str] | None = None) -> None:
        self.tmp = tmp
        self.origin = tmp / "origin"
        self.origin.mkdir()
        git(self.origin, "init", "-q", "-b", "main")
        self.v1 = commit(
            self.origin,
            {
                "scripts/beta/beta-compose.sh": STUB_COMPOSE,
                "scripts/beta/smoke-test.sh": STUB_SMOKE,
                "scripts/check_beta_compose.py": STUB_CHECKER,
                "src/core/a.py": "x = 1\n",
                "src/core/stress_tiles.py": "FORMAT_VERSION = 7\n",
                "src/core/mass_tiles.py": "FORMAT_VERSION = 2\n",
                "frontend/package-lock.json": "{}\n",
                "valhalla/valhalla-standard.json": _vjson(),
                "valhalla/valhalla-offroad.json": _vjson(),
                **(extra or {}),
            },
        )
        self.tag("v0.1.0")
        self.src = tmp / "src"
        git(tmp, "clone", "-q", str(self.origin), str(self.src))
        git(self.src, "checkout", "-q", "--detach", "v0.1.0")
        # The origin a real beta has (the agent checks it), fetched from the throwaway one.
        git(self.src, "remote", "set-url", "origin", GITHUB)
        git(self.src, "config", f"url.{self.origin}.insteadOf", GITHUB)
        self.data = tmp / "data"
        (self.data / "frontend").mkdir(parents=True)
        (self.data / "frontend" / "index.html").write_text("<html>old</html>\n")
        (self.data / "frontend" / "beta-build.txt").write_text(
            "VITE_BETA=1\nVITE_BETA_REPORT_URL=\ngit=old\n"
        )
        (self.src / ".env").write_text(
            f"COMPOSE_PROJECT_NAME=routemaker-beta\nDATA_ROOT={self.data}\nTAG={self.v1[:12]}\n"
            "RM_BETA_HOST=beta.example.org\n"
        )
        (self.src / ".git" / "info" / "exclude").write_text(".env\n")
        self.state = tmp / "state"
        self.cd = self.state / "cd"
        (self.cd / "bin").mkdir(parents=True)
        for name in ("cd_logic.py", "receive-data.sh", "frontend-build.sh"):
            shutil.copy2(BETA / name, self.cd / "bin" / name)
        (self.cd / "deployed-tag").write_text("v0.1.0\n")
        (self.cd / "deployed-sha").write_text(self.v1 + "\n")
        (self.cd / "report-url").write_text("\n")
        self.vars = self.state / "vars.sh"
        self.vars.write_text(
            f"export RM_STATE={self.state}\nexport RM_SRC={self.src}\n"
            f"export RM_DATA={self.data}\nexport RM_PY={sys.executable}\n"
        )
        self.vars.chmod(0o600)
        self.bin = tmp / "bin"
        self.bin.mkdir()
        real_date = shutil.which("date") or "/bin/date"
        stubs = (
            ("docker", STUB_DOCKER),
            ("curl", STUB_CURL),
            ("date", STUB_DATE.replace("REAL_DATE", real_date)),
            # records the call; STUB_SUDO_RC: its exit status (1: the password was not given)
            ("sudo", '#!/bin/sh\necho "sudo $*" >> "$STUB_LOG"\nexit "${STUB_SUDO_RC:-0}"\n'),
        )
        for name, text in stubs:
            (self.bin / name).write_text(text)
            (self.bin / name).chmod(0o755)
        self.log = tmp / "calls.log"
        self.ci = tmp / "ci.json"
        self.green()

    def tag(self, name: str, annotated: bool = True) -> None:
        if annotated:
            git(self.origin, "tag", "-a", name, "-m", name)
        else:
            git(self.origin, "tag", name)

    def release(self, name: str, files: dict[str, str], annotated: bool = True) -> str:
        sha = commit(self.origin, files)
        self.tag(name, annotated)
        self.sha = sha
        self.green()
        return sha

    def green(
        self, conclusion: str = "success", status: str = "completed", a11y: str = "success"
    ) -> None:
        sha = getattr(self, "sha", self.v1)
        runs = [
            {
                "id": 7,
                "name": "test",
                "head_sha": sha,
                "status": status,
                "conclusion": conclusion,
                "app": {"slug": "github-actions"},
            },
            {
                "id": 8,
                "name": "a11y",
                "head_sha": sha,
                "status": "completed",
                "conclusion": a11y,
                "app": {"slug": "github-actions"},
            },
        ]
        self.ci.write_text(json.dumps({"check_runs": runs}))

    def agent(self, *args: str, session: bool = False, **env: str) -> subprocess.CompletedProcess:
        # session: a process group of its own, so a stub can signal the whole pass (as systemd does)
        return subprocess.run(
            ["bash", str(AGENT), *args],
            capture_output=True,
            text=True,
            env=self.env(**env),
            check=False,
            start_new_session=session,
        )

    def env(self, **env: str) -> dict[str, str]:
        return {
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "HOME": str(self.tmp),
            "RM_VARS": str(self.vars),
            "STUB_LOG": str(self.log),
            "STUB_CI": str(self.ci),
            "STUB_MIGRATED": str(self.tmp / "migrated"),
            "RM_CD_SMOKE_RETRY_S": "0",
            "RM_CD_BUILD_RETRY_S": "0",
            "TMPDIR": str(self.tmp),
            "DOCKER": str(self.bin / "docker"),
            "CURL": str(self.bin / "curl"),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            **env,
        }

    def status(self) -> str:
        return (self.cd / "status").read_text()

    def calls(self) -> str:
        return self.log.read_text() if self.log.exists() else ""

    def node_modules(self, lockfile: bytes = b"{}\n") -> Path:
        path = self.cd / "node_modules" / cd_logic.lock_hash(lockfile.decode()) / "node_modules"
        path.mkdir(parents=True)
        return path

    def head(self) -> str:
        return git(self.src, "rev-parse", "HEAD")


@pytest.fixture
def beta(tmp_path: Path) -> Beta:
    if shutil.which("git") is None or shutil.which("flock") is None:
        pytest.skip("needs git and flock")
    return Beta(tmp_path)


def test_nothing_newer_is_up_to_date(beta: Beta) -> None:
    done = beta.agent("run")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "up-to-date: v0.1.0" in beta.status()
    assert "api.github.com" not in beta.calls()


def test_a_green_code_release_would_deploy_and_a_dry_run_changes_nothing(beta: Beta) -> None:
    sha = beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", "--dry-run")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "would deploy v0.2.0" in done.stdout
    assert f"/commits/{sha}/check-runs" in beta.calls()
    assert not (beta.cd / "status").exists()
    assert git(beta.src, "rev-parse", "HEAD") == beta.v1
    assert "stop api worker" not in beta.calls()


def test_the_highest_release_is_the_candidate(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    beta.release("v0.10.0", {"src/core/a.py": "x = 10\n"})
    assert "candidate: v0.10.0" in beta.agent("run", "--dry-run").stdout


def test_a_lightweight_tag_on_the_release_commit_is_a_release(beta: Beta) -> None:
    commit(beta.origin, {"src/core/a.py": "x = 2\n"}, "Release v0.2.0 (#12)")
    beta.tag("v0.2.0", annotated=False)
    beta.sha = git(beta.origin, "rev-parse", "HEAD")
    beta.green()
    assert "would deploy v0.2.0" in beta.agent("run", "--dry-run").stdout
    # Not on another release's commit, nor one that only starts with the name.
    commit(beta.origin, {"src/core/a.py": "x = 3\n"}, "Release v0.3.00")
    beta.tag("v0.3.0", annotated=False)
    beta.agent("run")
    assert "held" in beta.status() and "git tag -a" in beta.status()


def test_a_lightweight_tag_is_held_and_not_retried(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"}, annotated=False)
    beta.agent("run")
    assert "held" in beta.status() and "git tag -a" in beta.status()
    assert (beta.cd / "hold" / "v0.2.0").exists()
    beta.log.unlink(missing_ok=True)
    beta.agent("run")
    assert "held" in beta.status()
    assert "api.github.com" not in beta.calls()
    assert "may be tried again" in beta.agent("retry", "v0.2.0").stdout
    assert not (beta.cd / "hold" / "v0.2.0").exists()


def test_a_tag_off_main_is_held(beta: Beta) -> None:
    git(beta.origin, "checkout", "-q", "-b", "side")
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    git(beta.origin, "checkout", "-q", "main")
    beta.agent("run")
    assert "not on main" in beta.status()


def test_ci_pending_or_rate_limited_waits_and_red_holds(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    beta.green(status="in_progress", conclusion="")
    beta.agent("run")
    assert "waiting" in beta.status() and not (beta.cd / "hold" / "v0.2.0").exists()
    beta.green()
    beta.agent("run", STUB_CI_CODE="403")
    assert "waiting" in beta.status() and "rate limit" in beta.status()
    beta.green(conclusion="failure")
    beta.agent("run")
    assert "held" in beta.status() and (beta.cd / "hold" / "v0.2.0").exists()


def test_a_red_a11y_check_holds_the_release(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    beta.green(a11y="failure")
    beta.agent("run")
    assert "held" in beta.status() and "a11y" in beta.status()
    assert (beta.cd / "hold" / "v0.2.0").exists()


def _pull_request(beta: Beta, number: int, tree_of: str) -> tuple[Path, str]:
    """A pull request in the origin merged as beta.sha, whose head has `tree_of`'s tree, with
    `test` and `a11y` green on that head and no run on beta.sha itself."""
    head = git(beta.origin, "commit-tree", f"{tree_of}^{{tree}}", "-p", beta.v1, "-m", "head")
    git(beta.origin, "update-ref", f"refs/pull/{number}/head", head)
    sha = beta.sha
    beta.sha = head
    beta.green()
    beta.sha = sha
    pulls = beta.tmp / "pulls.json"
    entry = {
        "number": number,
        "merged_at": "2026-11-28T12:00:00Z",
        "merge_commit_sha": sha,
        "head": {"sha": head},
        "base": {"ref": "main"},
    }
    pulls.write_text(json.dumps([entry]))
    return pulls, head


def test_ci_on_the_merged_pull_request_s_head_counts_when_the_tree_is_the_same(beta: Beta) -> None:
    sha = beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    pulls, head = _pull_request(beta, 12, sha)
    done = beta.agent("run", "--dry-run", STUB_PULLS=str(pulls))
    assert "would deploy v0.2.0" in done.stdout, done.stdout + done.stderr
    calls = beta.calls()
    assert f"/commits/{sha}/check-runs" in calls and f"/commits/{sha}/pulls" in calls
    assert f"/commits/{head}/check-runs" in calls


def test_a_run_of_main_s_own_decides_over_the_pull_request_s_head(beta: Beta) -> None:
    sha = beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    pulls, head = _pull_request(beta, 12, sha)
    runs = json.loads(beta.ci.read_text())["check_runs"]
    for status, conclusion, word in (
        ("queued", None, "has not finished"),
        ("completed", "failure", ""),
    ):
        own = [
            dict(r, id=r["id"] + 10, head_sha=sha, status=status, conclusion=conclusion)
            for r in runs
        ]
        beta.ci.write_text(json.dumps({"check_runs": runs + own}))
        done = beta.agent("run", "--dry-run", STUB_PULLS=str(pulls))
        assert "would deploy" not in done.stdout, done.stdout
        assert word in done.stdout and f"/commits/{head}/check-runs" not in beta.calls()


def test_ci_on_a_pull_request_head_with_another_tree_is_not_green(beta: Beta) -> None:
    # Before/after: the same pull request and green runs, but its head's tree is not the tag's.
    sha = beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    pulls, head = _pull_request(beta, 12, beta.v1)
    done = beta.agent("run", "--dry-run", STUB_PULLS=str(pulls))
    assert "would deploy" not in done.stdout
    assert "not the same tree" in done.stdout and "run CI on main" in done.stdout
    assert f"/commits/{head}/check-runs" not in beta.calls()
    beta.agent("run", STUB_PULLS=str(pulls))
    assert "waiting" in beta.status() and not (beta.cd / "hold" / "v0.2.0").exists()
    # CI run by hand on main's commit is then green on its own.
    beta.green()
    assert "would deploy v0.2.0" in beta.agent("run", "--dry-run", STUB_PULLS=str(pulls)).stdout
    # ship-held reads it the same way: no green on the tag's commit or a same-tree head, no ship.
    beta.ci.write_text(json.dumps({"check_runs": []}))
    held = beta.agent("ship-held", "v0.2.0", "--dry-run", STUB_PULLS=str(pulls), **UP)
    assert held.returncode != 0 and "not the same tree" in held.stdout + held.stderr
    assert sha == beta.sha


def test_no_single_merged_pull_request_or_an_api_error_waits(beta: Beta) -> None:
    sha = beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    pulls, _head = _pull_request(beta, 12, sha)
    entries = json.loads(pulls.read_text())
    other = dict(entries[0], number=13, head={"sha": beta.v1})
    two = beta.tmp / "two.json"
    two.write_text(json.dumps([entries[0], other]))
    for env in ({"STUB_PULLS": str(two)}, {"STUB_PULLS": str(pulls), "STUB_PULLS_CODE": "502"}, {}):
        beta.agent("run", **env)
        assert "waiting" in beta.status(), env
        assert not (beta.cd / "hold" / "v0.2.0").exists()
    assert (
        "HTTP 502"
        in beta.agent("run", "--dry-run", STUB_PULLS=str(pulls), STUB_PULLS_CODE="502").stdout
    )


def test_ci_runs_once_per_release_on_the_pull_request_not_again_on_main() -> None:
    import yaml

    ci = yaml.safe_load((REPO / ".github" / "workflows" / "ci.yml").read_text())
    on = ci[True]  # YAML 1.1 reads the bare key `on` as true
    assert set(on) == {"pull_request", "workflow_dispatch"}
    assert on["pull_request"]["branches"] == ["main"]
    release = (REPO / ".github" / "workflows" / "release.yml").read_text()
    assert "merged-pr --sha" in release and 'rev-parse --verify "$head^{tree}"' in release


def test_a_release_needing_the_owner_is_held_with_the_reason(beta: Beta) -> None:
    beta.release("v0.2.0", {"deploy/beta/nginx-routemaker.conf.template": "server {}\n"})
    beta.agent("run")
    assert "held" in beta.status()
    held = (beta.cd / "hold" / "v0.2.0").read_text()
    assert "deploy/beta/nginx-routemaker.conf.template" in held
    assert "auto-release.sh ship-held v0.2.0" in held
    assert "stop api worker" not in beta.calls()


def test_a_front_end_change_waits_for_the_node_image_or_node_modules(beta: Beta) -> None:
    beta.release("v0.2.0", {"frontend/src/x.ts": "export {}\n"})
    beta.agent("run")
    assert "waiting" in beta.status() and "node image" in beta.status()
    beta.agent("run", STUB_HAS_IMAGES="1")
    assert "waiting" in beta.status() and "node_modules" in beta.status()


def test_paused_does_nothing_and_resume_undoes_it(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    beta.agent("pause", "owner", "is", "shipping")
    beta.agent("run")
    assert "paused" in beta.status() and "shipping" in beta.status()
    assert "api.github.com" not in beta.calls()
    assert "PAUSED:" in beta.agent("status").stdout
    beta.agent("resume")
    assert "PAUSED:" not in beta.agent("status").stdout
    assert "would deploy v0.2.0" in beta.agent("run", "--dry-run").stdout


def test_a_checkout_changed_by_hand_stops_the_agent(beta: Beta) -> None:
    (beta.src / "src" / "core" / "a.py").write_text("edited by hand\n")
    beta.agent("run")
    assert "drift" in beta.status()


def test_a_build_that_keeps_failing_is_tried_three_times_and_leaves_the_beta_running(
    beta: Beta,
) -> None:
    # The build runs before the stop (review 2026-10-29), so a failed one touches nothing.
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", STUB_BUILD_RC="1")
    assert done.returncode == 1
    assert "failed" in beta.status() and "not touched" in beta.status(), done.stdout
    assert (beta.cd / "failed" / "v0.2.0").exists()
    assert beta.head() == beta.v1
    calls = beta.calls()
    assert calls.count("docker build -f") == 3
    assert "stop api worker" not in calls and "pg_dump" not in calls
    assert not (beta.cd / "in-progress").exists()


def test_a_pass_stopped_during_the_build_has_nothing_to_roll_back(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    # What a pass killed in the build leaves: the record, with no step.
    (beta.cd / "in-progress").write_text(
        f"tag=v0.2.0\nnew={beta.sha}\nold={beta.v1}\nold_tag=v0.1.0\nsteps=\npid=1\n"
    )
    done = beta.agent("run", STUB_RUNNING="postgis")
    assert done.returncode == 0, done.stdout
    assert "had not touched the stack" in done.stdout
    assert "deployed: v0.2.0" in beta.status()


def test_a_build_that_fails_once_is_tried_again_and_deploys(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", STUB_RUNNING="postgis", STUB_BUILD_FAIL_ONCE=str(beta.tmp / "once"))
    assert done.returncode == 0, done.stdout
    assert "deployed: v0.2.0" in beta.status()
    assert beta.calls().count("docker build -f") == 2
    assert "try 2 of 3" in done.stdout


def _long_trips(beta: Beta, limit_rc: int = 0, flag: str = "1") -> None:
    (beta.src / ".env").open("a").write(f"LONG_TRIPS={flag}\n")
    beta.release(
        "v0.2.0",
        {
            "src/core/a.py": "x = 2\n",
            "scripts/beta/router-limit.sh": f"#!/bin/sh\nexit {limit_rc}\n",
            "compose.beta.yaml": "services:\n  longtrips:\n    command: [x]\n",
            **MIG,
        },
    )


DEPLOYS = {"STUB_HAS_IMAGES": "1", "STUB_RUNNING": "postgis", "STUB_PENDING": "1"}


def test_the_long_trips_planner_stops_and_starts_with_the_api_and_worker(beta: Beta) -> None:
    _long_trips(beta)
    done = beta.agent("run", STUB_LONG_UP="1", **DEPLOYS)
    assert "deployed: v0.2.0" in beta.status(), done.stdout + done.stderr
    _order(
        beta.calls(), "stop api worker longtrips", "pg_dump", "up -d api worker", "up -d longtrips"
    )


@pytest.mark.parametrize("rolled_back", [False, True])
def test_the_long_trips_planner_starts_after_the_routers(beta: Beta, rolled_back: bool) -> None:
    """A search under way when its router is recreated or restarted is lost."""
    _long_trips(beta)
    beta.agent("run", **DEPLOYS)
    assert "deployed: v0.2.0" in beta.status()
    before = len(beta.calls())
    beta.release(
        "v0.3.0",
        {
            "compose.yaml": "services: {valhalla-standard: {mem_limit: 1g}}\n",
            "valhalla/valhalla-standard.json": _vjson(logging__color=True),
            **({"scripts/beta/smoke-test.sh": STUB_SMOKE_FAILS} if rolled_back else {}),
        },
    )
    done = beta.agent("run", **DEPLOYS)
    assert ("rolled-back" if rolled_back else "deployed: v0.3.0") in beta.status(), done.stdout
    routers = ("up -d photon", "restart valhalla")
    passes = beta.calls()[before:].split("up -d api worker\n")[1:]
    assert len(passes) == 1 + rolled_back
    for calls in passes:
        for call in routers:
            assert calls.rindex(call) < calls.index("up -d longtrips")


@pytest.mark.parametrize(("flag", "limit_rc"), [("", 0), ("0", 0), ("1", 1)])
def test_the_long_trips_planner_is_not_started_without_the_flag_or_the_shared_limit(
    beta: Beta, flag: str, limit_rc: int
) -> None:
    _long_trips(beta, limit_rc, flag)
    done = beta.agent("run", **DEPLOYS)
    assert "deployed: v0.2.0" in beta.status(), done.stdout + done.stderr
    assert "up -d longtrips" not in beta.calls()
    assert ("WARNING: LONG_TRIPS=1" in done.stdout) == (flag == "1")


def test_a_long_trips_planner_that_does_not_start_is_a_warning(beta: Beta) -> None:
    _long_trips(beta)
    done = beta.agent("run", STUB_LONG_RC="1", **DEPLOYS)
    assert "deployed: v0.2.0" in beta.status(), done.stdout + done.stderr
    assert "WARNING: longtrips did not start" in done.stdout


def test_a_failure_after_the_stop_rolls_back_and_starts_the_old_release(beta: Beta) -> None:
    # The image is "there", so the deploy goes on to stop the app; the snapshot then fails
    # (the stub compose reports no postgis running) and the agent rolls back.
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n", **MIG})
    done = beta.agent("run", STUB_HAS_IMAGES="1")
    assert done.returncode == 1, done.stdout
    assert "rolled-back" in beta.status(), done.stdout
    calls = beta.calls()
    assert calls.index("stop api worker") < calls.index("up -d api worker")
    assert "smoke --local" in calls
    # Review round 2, S1: the smoke tests use the health check's host, from .env here.
    assert "smoke --local --host beta.example.org" in calls
    assert "restore-dump" not in calls and "migrate" not in calls
    assert git(beta.src, "rev-parse", "HEAD") == beta.v1
    assert (beta.cd / "deployed-tag").read_text().strip() == "v0.1.0"
    assert (beta.cd / "failed" / "v0.2.0").exists()


def _order(calls: str, *needles: str) -> None:
    at = [calls.index(n) for n in needles]
    assert at == sorted(at), list(zip(needles, at, strict=True))


def test_a_green_code_release_is_deployed_by_the_runbooks_steps(beta: Beta) -> None:
    sha = beta.release("v0.2.0", {"src/core/a.py": "x = 2\n", **MIG})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis", STUB_PENDING="1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status(), done.stdout
    assert git(beta.src, "rev-parse", "HEAD") == sha
    assert f"TAG={sha[:12]}\n" in (beta.src / ".env").read_text()
    assert (beta.cd / "deployed-tag").read_text().strip() == "v0.2.0"
    assert (beta.cd / "previous-tag").read_text().strip() == "v0.1.0"
    assert len(list((beta.cd / "backups").glob("pre-release-*.dump"))) == 1
    saved = list((beta.cd / "backups").glob("frontend.pre-release-*"))
    assert len(saved) == 1
    assert (saved[0] / "index.html").read_text() == "<html>old</html>\n"
    assert "git=old" in (saved[0] / "beta-build.txt").read_text()
    assert not (beta.cd / "in-progress").exists()
    _order(
        beta.calls(),
        "stop api worker",
        "pg_dump",
        "migrate ./manage.py migrate --check",
        "migrate ./manage.py migrate --noinput",
        "up -d api worker",
        "exec -T api ./manage.py collectstatic --noinput",
        "smoke --local",
    )
    assert "restart valhalla" not in beta.calls()
    beta.agent("run")
    assert "up-to-date: v0.2.0" in beta.status()
    # the deploy's report outlives the idle pass after it
    assert "result: deployed: v0.2.0" in (beta.cd / "last-release-report.txt").read_text()


def test_a_release_without_a_migration_never_stops_the_api_or_snapshots(beta: Beta) -> None:
    # Backlog 2026-11-12, area 09 item 3: no "Router unavailable" gap for a plain code release.
    sha = beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status(), done.stdout
    calls = beta.calls()
    assert "stop api worker" not in calls and "pg_dump" not in calls
    assert not list((beta.cd / "backups").glob("pre-release-*.dump"))
    assert "swap the api and worker onto the new image" in done.stdout
    _order(
        calls,
        "migrate ./manage.py migrate --check",
        "up -d api worker",
        "exec -T api ./manage.py migrate --check",
        "smoke --local",
    )
    assert beta.head() == sha and f"TAG={sha[:12]}\n" in (beta.src / ".env").read_text()


def test_a_quick_deploy_that_fails_swaps_back_to_the_old_release(beta: Beta) -> None:
    beta.release(
        "v0.2.0", {"src/core/a.py": "x = 2\n", "scripts/beta/smoke-test.sh": STUB_SMOKE_FAILS}
    )
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert done.returncode == 1
    assert "rolled-back" in beta.status(), done.stdout
    calls = beta.calls()
    assert "stop api worker" not in calls and "pg_restore" not in calls
    assert calls.count("up -d api worker") == 2
    assert calls.index("smoke-new --local") < calls.rindex("up -d api worker")
    assert calls.rindex("up -d api worker") < calls.index("smoke --local")
    assert beta.head() == beta.v1 and f"TAG={beta.v1[:12]}\n" in (beta.src / ".env").read_text()


def test_a_pending_migration_without_a_migration_file_fails_before_the_api_moves(
    beta: Beta,
) -> None:
    # Never a migration without its snapshot: the deploy stops before `up -d` and puts the
    # checkout and TAG back; the running api was never touched.
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis", STUB_PENDING="1")
    assert done.returncode == 1
    assert "a migration is pending although the release carries no migration file" in done.stdout
    assert "rolled-back" in beta.status()
    calls = beta.calls()
    assert "migrate --noinput" not in calls and "up -d api worker" not in calls
    assert "stop api worker" not in calls
    assert beta.head() == beta.v1 and f"TAG={beta.v1[:12]}\n" in (beta.src / ".env").read_text()


def test_always_stop_keeps_the_stop_and_snapshot_for_every_release(beta: Beta) -> None:
    with beta.vars.open("a") as f:
        f.write("export RM_CD_ALWAYS_STOP=1\n")
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert done.returncode == 0, done.stdout + done.stderr
    _order(beta.calls(), "stop api worker", "pg_dump", "up -d api worker", "smoke --local")


def test_a_release_that_changes_the_agent_reinstalls_it_after_the_deploy(beta: Beta) -> None:
    newer = (BETA / "cd_logic.py").read_text() + "\n# a newer agent\n"
    beta.release("v0.2.0", {"scripts/beta/cd_logic.py": newer})
    before = (beta.cd / "bin" / "frontend-build.sh").read_text()
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    assert (beta.cd / "bin" / "cd_logic.py").read_text() == newer
    assert (beta.cd / "bin" / "FROM").read_text().strip() == beta.sha
    assert (beta.cd / "bin" / "frontend-build.sh").read_text() == before
    assert not list((beta.cd / "bin").glob(".*.new"))


def test_a_release_that_fails_does_not_reinstall_the_agent(beta: Beta) -> None:
    installed = (beta.cd / "bin" / "cd_logic.py").read_text()
    beta.release("v0.2.0", {"scripts/beta/cd_logic.py": installed + "# newer\n"})
    beta.agent("run", STUB_BUILD_RC="1")
    assert "failed" in beta.status()
    assert (beta.cd / "bin" / "cd_logic.py").read_text() == installed


def test_a_deploy_prunes_old_images_and_node_modules_but_not_the_previous(beta: Beta) -> None:
    older = beta.release("v0.1.5", {"src/core/a.py": "x = 0\n"})
    sha = beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    stale = beta.cd / "node_modules" / ("0" * 64)
    stale.mkdir(parents=True)
    os.utime(stale, (time.time() - 40 * 86400,) * 2)
    fresh = beta.cd / "node_modules" / ("1" * 64)
    fresh.mkdir()
    current = beta.node_modules(b"{}\n")
    later = "f" * 12  # an image loaded from home for a release still to come
    # the front ends' images, frontend-<commit>, are kept and removed as the api's are
    shorts = [beta.v1[:12], sha[:12], older[:12], later]
    tags = " ".join([*shorts, *(f"frontend-{short}" for short in shorts), "latest"])
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis", STUB_IMAGE_TAGS=tags)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    removed = [line for line in beta.calls().splitlines() if line.startswith("docker image rm")]
    assert removed == [
        f"docker image rm {API}:{older[:12]}",
        f"docker image rm {API}:frontend-{older[:12]}",
    ]
    assert "docker builder prune -f --filter until=168h" in beta.calls()
    assert not stale.exists() and fresh.exists() and current.exists()


def test_a_deployed_release_s_files_are_readable_by_the_containers(beta: Beta) -> None:
    """The pass runs under umask 077; the v0.8.1 deploy checked out an owner-only manage.py,
    which the migrate container could not read."""
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n", "src/core/b.py": "y = 1\n", **MIG})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis", STUB_PENDING="1")
    assert "deployed: v0.2.0" in beta.status(), done.stdout + done.stderr
    for name in ("src/core/a.py", "src/core/b.py"):
        assert (beta.src / name).stat().st_mode & 0o044 == 0o044, name


@pytest.mark.parametrize(
    "path, text",
    [
        ("src/core/stress_tiles.py", "FORMAT_VERSION = 8\n"),
        ("src/core/mass_tiles.py", "FORMAT_VERSION = 3\n"),
    ],
)
def test_a_tile_format_release_deploys_and_then_runs_the_predraw(
    beta: Beta, path: str, text: str
) -> None:
    sha = beta.release("v0.2.0", {path: text})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status(), done.stdout
    assert not (beta.cd / "hold" / "v0.2.0").exists()
    assert git(beta.src, "rev-parse", "HEAD") == sha
    # v0.46.0's deploy rolled back: its smoke test's tile was cold under the new format and
    # answered 503. That one tile is drawn before the smoke test, the rest after it.
    _order(
        beta.calls(),
        "up -d api worker",
        "exec -T worker ./manage.py predraw_stress_tiles --tile 12/1171/1566\n",
        "smoke --local",
        "exec -T worker ./manage.py predraw_stress_tiles\n",
    )
    assert beta.calls().count("predraw_stress_tiles\n") == 1
    assert "predraw exit 0" in (beta.state / "predraw.log").read_text()


def test_a_release_with_predraw_sh_runs_the_predraw_through_it(beta: Beta) -> None:
    # predraw.sh raises the worker's cap for the pre-draw (2026-12-19's OOM kill at 512M); the
    # stub compose names no worker container, so it runs at the worker's own cap here.
    real = (BETA / "predraw.sh").read_text()
    files = {"src/core/stress_tiles.py": "FORMAT_VERSION = 8\n", "scripts/beta/predraw.sh": real}
    beta.release("v0.2.0", files)
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis", STUB_PREDRAW_RC="1")
    assert done.returncode == 0, done.stdout + done.stderr
    log = (beta.state / "predraw.log").read_text()
    assert "predraw: no running worker found" in log and "predraw exit 1" in log
    assert beta.calls().count("predraw_stress_tiles\n") == 1


# --- predraw.sh: the worker's cap raised for the pre-draw ---

PREDRAW_COMPOSE = """#!/bin/sh
echo "compose $*" >> "$STUB_LOG"
case "$*" in
  "ps -q worker") [ -e "$STUB_DIR/recreated" ] && echo w2 || echo "${STUB_WORKER:-}" ;;
  *predraw_stress_tiles*) [ -n "${STUB_RECREATE:-}" ] && : > "$STUB_DIR/recreated"
    exit "${STUB_PREDRAW_RC:-0}" ;;
esac
"""
PREDRAW_DOCKER = """#!/bin/sh
echo "docker $*" >> "$STUB_LOG"
case "$1" in
  inspect) echo "${STUB_MEM:-536870912} ${STUB_SWAP:-536870912}" ;;
  update) exit "${STUB_UPDATE_RC:-0}" ;;
esac
"""


def _predraw(tmp_path: Path, **env: str) -> tuple[subprocess.CompletedProcess, list[str]]:
    for name, body in (("compose", PREDRAW_COMPOSE), ("docker", PREDRAW_DOCKER)):
        (tmp_path / name).write_text(body)
        (tmp_path / name).chmod(0o755)
    log = tmp_path / "log"
    done = subprocess.run(
        ["bash", str(BETA / "predraw.sh")],
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "RM_PREDRAW_COMPOSE": str(tmp_path / "compose"),
            "DOCKER": str(tmp_path / "docker"),
            "STUB_LOG": str(log),
            "STUB_DIR": str(tmp_path),
            "STUB_WORKER": "w1",
            **env,
        },
        check=False,
    )
    return done, log.read_text().splitlines() if log.exists() else []


def test_predraw_raises_the_workers_cap_for_its_run_and_puts_it_back(tmp_path: Path) -> None:
    done, calls = _predraw(tmp_path, STUB_PREDRAW_RC="3")
    assert done.returncode == 3, done.stdout + done.stderr
    raised = "docker update --memory 1073741824 --memory-swap 1073741824 w1"
    back = "docker update --memory 536870912 --memory-swap 536870912 w1"
    exec_ = "compose exec -T worker ./manage.py predraw_stress_tiles"
    assert calls.index(raised) < calls.index(exec_) < calls.index(back), calls
    assert calls.count(back) == 1
    assert "1.0G for the pre-draw (was 512M)" in done.stdout and "back to 512M" in done.stdout


def test_predraw_takes_its_cap_from_the_environment(tmp_path: Path) -> None:
    done, calls = _predraw(tmp_path, RM_PREDRAW_WORKER_MEM="1536M")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "docker update --memory 1610612736 --memory-swap 1610612736 w1" in calls


@pytest.mark.parametrize("mem", ["1073741824", "1610612736", "0"])
def test_predraw_never_lowers_a_cap(tmp_path: Path, mem: str) -> None:
    done, calls = _predraw(tmp_path, STUB_MEM=mem, STUB_SWAP=mem)
    assert done.returncode == 0, done.stdout + done.stderr
    assert not [c for c in calls if c.startswith("docker update")], calls
    assert "compose exec -T worker ./manage.py predraw_stress_tiles" in calls


def test_predraw_leaves_a_recreated_worker_alone(tmp_path: Path) -> None:
    done, calls = _predraw(tmp_path, STUB_RECREATE="1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert [c for c in calls if c.startswith("docker update")] == [
        "docker update --memory 1073741824 --memory-swap 1073741824 w1"
    ]
    assert "recreated meanwhile" in done.stdout


def test_predraw_runs_at_the_workers_own_cap_when_it_cannot_raise_it(tmp_path: Path) -> None:
    done, calls = _predraw(tmp_path, STUB_UPDATE_RC="1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "could not raise" in done.stdout
    assert len([c for c in calls if c.startswith("docker update")]) == 1, "nothing to put back"
    assert "compose exec -T worker ./manage.py predraw_stress_tiles" in calls


def test_a_predraw_that_fails_after_a_tile_format_deploy_warns_and_does_not_roll_back(
    beta: Beta,
) -> None:
    sha = beta.release("v0.2.0", {"src/core/stress_tiles.py": "FORMAT_VERSION = 8\n"})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis", STUB_PREDRAW_RC="1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    assert git(beta.src, "rev-parse", "HEAD") == sha
    assert not (beta.cd / "failed" / "v0.2.0").exists()
    assert "WARNING: the pre-draw did not finish cleanly" in done.stdout
    assert "predraw exit 1" in (beta.state / "predraw.log").read_text()
    assert beta.calls().count("up -d api worker") == 1  # no rollback restart


def test_a_code_release_runs_no_predraw(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert "deployed: v0.2.0" in beta.status()
    assert "predraw" not in beta.calls()


def test_a_failed_smoke_test_after_a_migration_restores_the_snapshot(beta: Beta) -> None:
    beta.release(
        "v0.2.0",
        {"src/core/a.py": "x = 2\n", "scripts/beta/smoke-test.sh": STUB_SMOKE_FAILS, **MIG},
    )
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis", STUB_PENDING="1")
    assert done.returncode == 1
    assert "rolled-back" in beta.status(), done.stdout
    calls = beta.calls()
    _order(
        calls,
        "migrate ./manage.py migrate --noinput",
        "smoke-new --local",
        "pg_restore",
        "predraw_stress_tiles",
        "smoke --local",
    )
    assert calls.count("up -d api worker") == 2
    assert git(beta.src, "rev-parse", "HEAD") == beta.v1
    assert f"TAG={beta.v1[:12]}\n" in (beta.src / ".env").read_text()
    assert (beta.cd / "deployed-tag").read_text().strip() == "v0.1.0"
    failed = (beta.cd / "failed" / "v0.2.0").read_text()
    assert "rollback: restore-db" in failed and "FAIL  a route" in failed
    assert "predraw exit 0" in (beta.state / "predraw.log").read_text()


def test_a_failure_without_a_migration_leaves_the_database_alone(beta: Beta) -> None:
    beta.release(
        "v0.2.0", {"src/core/a.py": "x = 2\n", "scripts/beta/smoke-test.sh": STUB_SMOKE_FAILS}
    )
    beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert "rolled-back" in beta.status()
    calls = beta.calls()
    assert "pg_restore" not in calls and "migrate --noinput" not in calls
    assert "predraw" not in calls


def _db_stamp(hours_ago: float) -> str:
    return time.strftime("%Y%m%d%H%M%S", time.gmtime(time.time() - hours_ago * 3600))


def test_rollback_copies_older_than_six_and_a_half_days_are_dropped_newer_and_live_kept(
    beta: Beta,
) -> None:
    """restore-dump's <db>_before_<utc> databases are whole copies; the privacy page says copies
    taken before an update stay under a week, so every pass drops them at 6.5 days and says so."""
    aged = [f"routemaker_before_{_db_stamp(24 * 9)}", f"routemaker_before_{_db_stamp(158)}"]
    young = f"routemaker_before_{_db_stamp(150)}"
    others = [
        "routemaker",
        "routemaker_restore",
        f"other_before_{_db_stamp(24 * 30)}",
        "routemaker_before_2026",
        "routemaker_before_20261301000000",
    ]
    done = beta.agent("run", STUB_DBS=" ".join([*aged, young, *others]))
    assert done.returncode == 0, done.stdout + done.stderr
    dropped = re.findall(r'drop database if exists "([^"]+)"', beta.calls())
    assert sorted(dropped) == sorted(aged)
    for name in aged:
        assert f"dropped the kept database {name}" in done.stdout
    assert young not in done.stdout
    # A dry run drops nothing.
    beta.log.unlink()
    beta.agent("run", "--dry-run", STUB_DBS=" ".join(aged))
    assert "drop database" not in beta.calls()


def test_a_paused_or_broken_agent_still_drops_old_kept_databases_but_the_newest(
    beta: Beta,
) -> None:
    """While the owner has the agent paused or BROKEN, the newest kept <db>_before_ copy may be
    the one they restore from, so it is spared and reported once it is past 6.5 days; every older
    one past 6.5 days is still dropped, so the week the privacy page promises holds."""
    oldest = f"routemaker_before_{_db_stamp(24 * 20)}"
    older = f"routemaker_before_{_db_stamp(24 * 12)}"
    newest = f"routemaker_before_{_db_stamp(24 * 9)}"
    for flag in ("PAUSED", "BROKEN"):
        (beta.cd / flag).write_text("2026-11-04T21:00:00Z held by hand\n")
        if beta.log.exists():
            beta.log.unlink()
        done = beta.agent("run", STUB_DBS=f"{newest} {oldest} {older}")
        dropped = re.findall(r'drop database if exists "([^"]+)"', beta.calls())
        assert sorted(dropped) == sorted([oldest, older]), done.stdout
        assert f"WARNING: the kept database {newest} is over 6.5 days old" in done.stdout
        # A young newest copy is spared with no warning.
        beta.log.unlink()
        young = f"routemaker_before_{_db_stamp(2)}"
        done = beta.agent("run", STUB_DBS=f"{newest} {young}")
        dropped = re.findall(r'drop database if exists "([^"]+)"', beta.calls())
        assert dropped == [newest], done.stdout
        assert "WARNING: the kept database" not in done.stdout
        (beta.cd / flag).unlink()
    beta.log.unlink()
    beta.agent("run", STUB_DBS=newest)
    assert f'drop database if exists "{newest}"' in beta.calls()


def test_mark_deployed_records_a_release_shipped_by_hand(beta: Beta) -> None:
    sha = beta.release("v0.2.0", {"deploy/beta/401.html": "<p>x</p>\n"})
    beta.agent("run")
    assert (beta.cd / "hold" / "v0.2.0").exists()
    git(beta.src, "checkout", "-q", "--detach", sha)
    env = (beta.src / ".env").read_text().replace(beta.v1[:12], sha[:12])
    (beta.src / ".env").write_text(env)
    # the hand ship's front end carried another report link
    (beta.data / "frontend" / "beta-build.txt").write_text(
        f"VITE_BETA=1\nVITE_BETA_REPORT_URL=https://example.invalid/report\ngit={sha}\n"
    )
    done = beta.agent("mark-deployed", "v0.2.0")
    assert done.returncode == 0, done.stderr
    assert (beta.cd / "deployed-tag").read_text().strip() == "v0.2.0"
    assert (beta.cd / "report-url").read_text().strip() == "https://example.invalid/report"
    assert "report link: https://example.invalid/report" in done.stdout
    assert not (beta.cd / "hold" / "v0.2.0").exists()
    beta.agent("run")
    assert "up-to-date: v0.2.0" in beta.status()


def test_a_tag_held_by_hand_is_not_deployed_until_retried(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    assert beta.agent("hold", "v0.2.0", "rolled", "back").returncode == 0
    beta.agent("run")
    assert "held" in beta.status() and "rolled back" in beta.status()
    beta.agent("retry", "v0.2.0")
    assert "would deploy v0.2.0" in beta.agent("run", "--dry-run").stdout


def test_mark_deployed_refuses_a_tag_the_checkout_is_not_at(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    beta.agent("run", "--dry-run")
    done = beta.agent("mark-deployed", "v0.2.0")
    assert done.returncode != 0 and "not v0.2.0" in done.stderr


def test_the_logs_carry_no_secret_from_dot_env(beta: Beta) -> None:
    secret = "f" * 48
    with (beta.src / ".env").open("a") as env:
        env.write(f"PGPASSWORD={secret}\nDJANGO_SECRET_KEY={secret}\n")
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    beta.agent("run", STUB_HAS_IMAGES="1")
    for path in beta.cd.rglob("*"):
        if path.is_file() and path.suffix != ".py" and path.name != "receive-data.sh":
            assert secret not in path.read_text(errors="replace"), path


def test_a_world_writable_vars_file_is_refused(beta: Beta) -> None:
    beta.vars.chmod(0o666)
    done = beta.agent("status")
    assert done.returncode == 2 and "writable by others" in done.stderr


# --- receive-data.sh's no-sudo backups directory ---


def _receive(tmp: Path, *args: str) -> subprocess.CompletedProcess:
    data = tmp / "data"
    data.mkdir(exist_ok=True)
    env_file = tmp / ".env"
    env_file.write_text(f"COMPOSE_PROJECT_NAME=routemaker-beta\nDATA_ROOT={data}\n")
    # A docker that fails, so the one that gets past its checks stops at "postgis is not
    # running" without asking a real engine anything.
    env = {**os.environ, "DOCKER": shutil.which("false") or "/bin/false"}
    return subprocess.run(
        ["bash", str(BETA / "receive-data.sh"), "--env-file", str(env_file), *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


@needs_git
def test_receive_data_backups_dir_must_be_private_absolute_and_outside_data_root(
    tmp_path: Path,
) -> None:
    private = tmp_path / "backups"
    private.mkdir(mode=0o700)
    shared = tmp_path / "shared"
    shared.mkdir()
    shared.chmod(0o777)
    inside = tmp_path / "data" / "mine"
    inside.mkdir(parents=True)
    cases = [
        (["--backups-dir", "relative", "snapshot-db", "--label", "x"], "not absolute"),
        (["--backups-dir", str(tmp_path / "nope"), "snapshot-db", "--label", "x"], "not a dir"),
        (["--backups-dir", str(shared), "snapshot-db", "--label", "x"], "writable by others"),
        (["--backups-dir", str(inside), "snapshot-db", "--label", "x"], "inside DATA_ROOT"),
        (["--backups-dir", str(private), "--bundle", str(tmp_path), "verify"], "is for"),
    ]
    for args, message in cases:
        done = _receive(tmp_path, *args)
        assert done.returncode == 2 and message in done.stderr, (args, done.stderr)
    # A good one gets past its own checks (and stops at the missing postgis).
    done = _receive(tmp_path, "--backups-dir", str(private), "snapshot-db", "--label", "x")
    assert done.returncode == 2 and "postgis is not running" in done.stderr, done.stderr


@needs_git
def test_receive_data_keeps_the_newest_safety_dumps_of_each_kind(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "scripts" / "beta").mkdir(parents=True)
    (repo / "scripts" / "beta" / "beta-compose.sh").write_text(STUB_COMPOSE)
    (repo / "scripts" / "beta" / "beta-compose.sh").chmod(0o755)
    backups = tmp_path / "data" / "backups"
    backups.mkdir(parents=True)
    old = []
    for i in range(4):
        # Named hours ago, so that the count is what drops them and not their age.
        dump = backups / f"pre-update-{_utc_stamp(hours_ago=10 - i)}.dump"
        dump.write_text("old")
        os.utime(dump, (time.time() - (10 - i) * 3600,) * 2)
        old.append(dump)
    other = backups / f"pre-restore-{_utc_stamp(hours_ago=30)}.dump"
    other.write_text("old")
    os.utime(other, (time.time() - 30 * 3600,) * 2)
    env_file = tmp_path / ".env"
    env_file.write_text(f"COMPOSE_PROJECT_NAME=routemaker-beta\nDATA_ROOT={tmp_path / 'data'}\n")
    env = {
        **os.environ,
        "RECEIVE_DATA_REPO": str(repo),
        "STUB_LOG": str(tmp_path / "calls.log"),
        "STUB_RUNNING": "postgis",
    }
    done = subprocess.run(
        ["bash", str(BETA / "receive-data.sh"), "--env-file", str(env_file)]
        + ["snapshot-db", "--label", "update"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    new = Path(done.stdout.strip())
    assert new.exists() and new.parent == backups
    # The new one and the two newest before it stay; other kinds are not touched.
    assert [d.exists() for d in old] == [False, False, True, True]
    assert other.exists()


def _utc_stamp(hours_ago: float) -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(time.time() - hours_ago * 3600))


@needs_git
def test_receive_data_drops_safety_dumps_older_than_six_and_a_half_days(tmp_path: Path) -> None:
    """They stay plain, for an on-server rollback, so they are kept no longer than the
    encrypted nightly dumps: of any label, by the instant in the name, whatever the count."""
    repo = tmp_path / "repo"
    (repo / "scripts" / "beta").mkdir(parents=True)
    (repo / "scripts" / "beta" / "beta-compose.sh").write_text(STUB_COMPOSE)
    (repo / "scripts" / "beta" / "beta-compose.sh").chmod(0o755)
    backups = tmp_path / "data" / "backups"
    backups.mkdir(parents=True)
    aged = [
        backups / f"pre-update-{_utc_stamp(hours_ago=160)}.dump",
        backups / f"pre-rollback-{_utc_stamp(hours_ago=24 * 9)}.dump",
    ]
    recent = backups / f"pre-rollback-{_utc_stamp(hours_ago=150)}.dump"
    nightly = backups / "routemaker-20260101T070000Z.dump.age"
    for dump in [*aged, recent, nightly]:
        dump.write_text("old")
    env_file = tmp_path / ".env"
    env_file.write_text(f"COMPOSE_PROJECT_NAME=routemaker-beta\nDATA_ROOT={tmp_path / 'data'}\n")
    env = {
        **os.environ,
        "RECEIVE_DATA_REPO": str(repo),
        "STUB_LOG": str(tmp_path / "calls.log"),
        "STUB_RUNNING": "postgis",
    }
    done = subprocess.run(
        ["bash", str(BETA / "receive-data.sh"), "--env-file", str(env_file)]
        + ["snapshot-db", "--label", "update"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert Path(done.stdout.strip()).exists(), "the one just written stays"
    assert [dump.exists() for dump in aged] == [False, False]
    assert recent.exists(), "under six and a half days old"
    assert nightly.exists(), "the nightly dumps are the worker's to prune"


# --- the runbook ---


def test_the_runbook_documents_continuous_deployment() -> None:
    text = (REPO / "docs" / "BETA-RUNBOOK.md").read_text()
    section = text.split("## Continuous deployment", 1)[1].split("\n## ", 1)[0]
    for needle in (
        "auto-release.sh install",
        "enable-linger",
        '"$A" pause',
        '"$A" status',
        '"$A" mark-deployed',
        '"$A" hold',
        "git tag -a",
        "restore-dump",
        "OWNER-DECISIONS 431",
        '"$A" rollback',
        '"$A" rollback-map',
        '"$A" ship-held',
        "RM_CD_ALWAYS_STOP=1",
        ".github/workflows/release.yml",
        "no required reviewer",
    ):
        assert needle in section, needle


# --- revision 3: routers, gates, the front end, interruptions, pause, settings ---


def _restarts(calls: str) -> list[str]:
    return [line for line in calls.splitlines() if line.startswith("restart ")]


def test_a_valhalla_runtime_change_restarts_exactly_the_four_routers(beta: Beta) -> None:
    beta.release("v0.2.0", {"valhalla/valhalla-standard.json": _vjson(logging__color=True)})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    calls = beta.calls()
    assert _restarts(calls) == [f"restart {ROUTERS}"]
    assert "offroad" not in calls
    _order(calls, "up -d api worker", f"restart {ROUTERS}", "smoke --local")


# A stand-in for scripts/beta/warm-routers.sh in the release: logs its call, then exits with
# STUB_WARM_RC (a warm step that fails, or one that never answers, may not fail the deploy).
STUB_WARM = """#!/bin/sh
echo "warm $*" >> "$STUB_LOG"
echo "warm-routers: WARNING: stub warning"
exit "${STUB_WARM_RC:-0}"
"""


@pytest.mark.parametrize("warm_rc", ["0", "1"])
def test_restarted_routers_are_warmed_before_the_smoke_tests_and_never_fail_it(
    beta: Beta, warm_rc: str
) -> None:
    beta.release(
        "v0.2.0",
        {
            "valhalla/valhalla-standard.json": _vjson(logging__color=True),
            "scripts/beta/warm-routers.sh": STUB_WARM,
        },
    )
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis", STUB_WARM_RC=warm_rc)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    calls = beta.calls()
    _order(calls, f"restart {ROUTERS}", f"warm --data {beta.data} {ROUTERS}", "smoke --local")
    # its warnings are notes in the report, never a failure
    assert "note: warm-routers: WARNING: stub warning" in done.stdout


def test_a_compose_change_warms_only_the_routers_it_recreated(beta: Beta) -> None:
    """`up -d` recreates only the routers whose compose settings changed: only those (a new
    container id) are warmed, so a change to one router never reads every router's tiles."""
    beta.release(
        "v0.2.0", {"compose.beta.yaml": "services: {}\n", "scripts/beta/warm-routers.sh": STUB_WARM}
    )
    done = beta.agent(
        "run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis", STUB_RECREATED="valhalla-ebike"
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    calls = beta.calls()
    _order(calls, f"up -d photon {ROUTERS}", f"warm --data {beta.data} valhalla-ebike\n")
    assert [line for line in calls.splitlines() if line.startswith("warm ")] == [
        f"warm --data {beta.data} valhalla-ebike"
    ]


def test_a_compose_change_that_recreates_no_router_warms_none(beta: Beta) -> None:
    beta.release(
        "v0.2.0", {"compose.beta.yaml": "services: {}\n", "scripts/beta/warm-routers.sh": STUB_WARM}
    )
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    assert "warm " not in beta.calls()


def test_a_code_release_that_restarts_no_router_warms_none(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n", "scripts/beta/warm-routers.sh": STUB_WARM})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    assert "warm " not in beta.calls()


def test_a_release_without_the_warm_step_restarts_and_deploys(beta: Beta) -> None:
    beta.release("v0.2.0", {"valhalla/valhalla-standard.json": _vjson(logging__color=True)})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    assert "the routers are not warmed" in done.stdout


def test_a_trail_router_without_its_tiles_is_never_named(beta: Beta) -> None:
    beta.release("v0.2.0", {"valhalla/valhalla-offroad.json": _vjson(logging__color=True)})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    assert _restarts(beta.calls()) == [f"restart {ROUTERS}"]
    assert "valhalla-offroad" not in beta.calls() and "valhalla-mtb" not in beta.calls()


def test_a_trail_router_with_its_tiles_restarts_beside_the_four(beta: Beta) -> None:
    # A promoted build on the host (`tiles/<variant>/current`) is what lets a trail router run.
    (beta.data / "tiles" / "offroad" / "b1").mkdir(parents=True)
    (beta.data / "tiles" / "offroad" / "current").symlink_to("b1")
    beta.release("v0.2.0", {"valhalla/valhalla-offroad.json": _vjson(logging__color=True)})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    assert _restarts(beta.calls()) == [f"restart {ROUTERS} valhalla-offroad"]
    assert "valhalla-mtb" not in beta.calls()


def test_a_trail_router_with_its_tiles_is_started_on_every_deploy(beta: Beta) -> None:
    # Only a compose or router-setting change named them before: a beta whose trail tiles came
    # with a map swap planned Mountain Bike on the standard graph release after release.
    (beta.data / "tiles" / "mtb" / "b1").mkdir(parents=True)
    (beta.data / "tiles" / "mtb" / "current").symlink_to("b1")
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    calls = beta.calls()
    assert "up -d valhalla-mtb" in calls.splitlines()
    assert "valhalla-offroad" not in calls and _restarts(calls) == []
    _order(
        calls,
        "up -d api worker",
        "up -d valhalla-mtb",
        "exec -T api ./manage.py sync_upstreams",
        "smoke --local",
    )


def _paved_tiles(beta: Beta) -> None:
    (beta.data / "tiles" / "paved" / "b1").mkdir(parents=True)
    (beta.data / "tiles" / "paved" / "current").symlink_to("b1")


# What this project's containers hold, in the units `docker stats` mixes: 1536 + 1228.8 + 300 +
# 0.5 MiB = 3065 MiB.
_HELD = "1.5GiB / 2GiB|1.2GiB / 2GiB|300MiB / 1GiB|512KiB / 64MiB"


def _paved_host(beta: Beta, available_mib: int, **env: str) -> dict[str, str]:
    _paved_tiles(beta)
    meminfo = beta.tmp / "meminfo"
    meminfo.write_text(f"MemTotal: 16000000 kB\nMemAvailable: {available_mib * 1024} kB\n")
    return {
        "STUB_HAS_IMAGES": "1",
        "STUB_RUNNING": "postgis",
        "RM_CD_MEMINFO": str(meminfo),
        "STUB_IDS": "c1 c2 c3 c4",
        "STUB_STATS": _HELD,
        **env,
    }


def _paved_started(calls: str) -> bool:
    return any(
        "valhalla-paved" in line and line.startswith(("up -d", "restart "))
        for line in calls.splitlines()
    )


def test_road_bike_s_router_starts_where_available_plus_held_memory_reaches_the_threshold(
    beta: Beta,
) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", **_paved_host(beta, 7471))  # 7471 + 3065 = 10536
    assert done.returncode == 0, done.stdout + done.stderr
    assert "up -d valhalla-paved" in beta.calls().splitlines()
    assert "left stopped" not in done.stdout


def test_a_host_short_of_memory_leaves_road_bike_s_router_stopped_and_still_deploys(
    beta: Beta,
) -> None:
    """2026-11-03: the agent started valhalla-paved with no memory check; the deploy now leaves
    it stopped with a warning where available plus held memory is under the threshold."""
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", **_paved_host(beta, 7470))  # 10535
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    assert "valhalla-paved left stopped: 10535 MiB of the 10536" in done.stdout
    assert not _paved_started(beta.calls())


def _paved_weekend_tiles(beta: Beta) -> None:
    (beta.data / "tiles" / "paved-weekend" / "b1").mkdir(parents=True)
    (beta.data / "tiles" / "paved-weekend" / "current").symlink_to("b1")


def _paved_weekend_started(calls: str) -> bool:
    return any(
        "valhalla-paved-weekend" in line and line.startswith(("up -d", "restart "))
        for line in calls.splitlines()
    )


def test_road_bike_s_weekend_router_starts_with_its_tiles_and_the_memory(beta: Beta) -> None:
    """The owner, 2026-11-08, "New weekend graph": valhalla-paved-weekend is a trail router,
    started once its tiles are on the host, and measured against the same threshold (the
    startup peak with it, 10136 MiB since v0.57.0, plus the 0.39 GiB margin: 10536 MiB)."""
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    _paved_weekend_tiles(beta)
    done = beta.agent("run", **_paved_host(beta, 7471))
    assert done.returncode == 0, done.stdout + done.stderr
    assert "up -d valhalla-paved valhalla-paved-weekend" in beta.calls().splitlines()
    assert "left stopped" not in done.stdout


def test_a_host_short_of_memory_leaves_road_bike_s_weekend_router_stopped(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    _paved_weekend_tiles(beta)
    done = beta.agent("run", **_paved_host(beta, 7470))
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    assert "valhalla-paved-weekend left stopped: 10535 MiB of the 10536" in done.stdout
    assert "a weekend Road Bike ride is planned on the paved graph" in done.stdout
    assert not _paved_weekend_started(beta.calls())


def test_a_failed_memory_reading_leaves_road_bike_s_router_stopped(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", **_paved_host(beta, 9000, STUB_STATS_RC="1"))
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    assert "valhalla-paved left stopped: unknown MiB" in done.stdout
    assert not _paved_started(beta.calls())


def test_a_compose_change_on_a_short_host_recreates_the_routers_but_not_road_bike_s(
    beta: Beta,
) -> None:
    beta.release("v0.2.0", {"compose.beta.yaml": "services: {}\n"})
    done = beta.agent("run", **_paved_host(beta, 1000))
    assert "deployed: v0.2.0" in beta.status(), done.stdout
    assert f"up -d photon {ROUTERS}\n" in beta.calls()
    assert not _paved_started(beta.calls())


def test_a_router_config_change_on_a_short_host_never_restarts_a_stopped_road_bike_router(
    beta: Beta,
) -> None:
    beta.release("v0.2.0", {"valhalla/valhalla-standard.json": _vjson(logging__color=True)})
    done = beta.agent("run", **_paved_host(beta, 1000))
    assert done.returncode == 0, done.stdout + done.stderr
    assert _restarts(beta.calls()) == [f"restart {ROUTERS}"]


def test_a_running_road_bike_router_is_restarted_with_the_others_and_never_measured(
    beta: Beta,
) -> None:
    beta.release("v0.2.0", {"valhalla/valhalla-standard.json": _vjson(logging__color=True)})
    done = beta.agent("run", **_paved_host(beta, 1000, STUB_PAVED_UP="1"))
    assert done.returncode == 0, done.stdout + done.stderr
    assert "left stopped" not in done.stdout
    assert _restarts(beta.calls()) == [f"restart {ROUTERS} valhalla-paved"]
    assert "docker stats" not in beta.calls()


def test_a_threshold_that_is_not_a_number_stops_the_agent(beta: Beta) -> None:
    beta.vars.write_text(beta.vars.read_text() + "export RM_CD_PAVED_MIN_MIB=8.8G\n")
    done = beta.agent("run")
    assert done.returncode == 2
    assert "RM_CD_PAVED_MIN_MIB must be a whole number" in done.stderr


def test_a_failing_row_sync_is_a_warning_not_a_rollback(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis", STUB_SYNC_RC="1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    assert "WARNING: sync_upstreams failed" in done.stdout
    _order(
        beta.calls(), "up -d api worker", "exec -T api ./manage.py sync_upstreams", "smoke --local"
    )


def test_the_live_maps_missing_indexes_are_built_once_the_release_is_live(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis", STUB_INDEX_RC="1")
    # A failure is a warning, never a rollback.
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    assert "WARNING: ensure_live_indexes failed" in done.stdout
    _order(
        beta.calls(),
        "up -d api worker",
        "smoke --local",
        "run --rm --no-deps migrate ./manage.py ensure_live_indexes",
    )


def test_a_rollback_syncs_the_rows_again_after_the_restore(beta: Beta) -> None:
    # The pre-release snapshot carries the rows as they were; the tile links are the truth.
    beta.release(
        "v0.2.0", {"src/core/a.py": "x = 2\n", "scripts/beta/smoke-test.sh": STUB_SMOKE_FAILS}
    )
    beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert "rolled-back" in beta.status()
    assert beta.calls().count("exec -T api ./manage.py sync_upstreams") == 2


def test_a_rollback_after_a_router_restart_restarts_the_same_four(beta: Beta) -> None:
    beta.release(
        "v0.2.0",
        {
            "valhalla/valhalla-standard.json": _vjson(logging__color=True),
            "scripts/beta/smoke-test.sh": STUB_SMOKE_FAILS,
        },
    )
    beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert "rolled-back" in beta.status()
    # no trail router has tiles here or runs: the rollback asks, and names none
    assert _restarts(beta.calls()) == [f"restart {ROUTERS}", f"restart {ROUTERS}"]
    assert "up -d valhalla-offroad" not in beta.calls()


def test_a_rollback_restarts_every_router_the_deploy_restarted(beta: Beta) -> None:
    # The deploy restarted the trail routers on the new config; the rollback restarts them too,
    # so none keeps the undone release's config.
    for variant in ("offroad", "mtb"):
        (beta.data / "tiles" / variant / "b1").mkdir(parents=True)
        (beta.data / "tiles" / variant / "current").symlink_to("b1")
    beta.release(
        "v0.2.0",
        {
            "valhalla/valhalla-standard.json": _vjson(logging__color=True),
            "scripts/beta/smoke-test.sh": STUB_SMOKE_FAILS,
        },
    )
    up = {"STUB_ROUTERS_UP": "1", "STUB_PAVED_UP": "1"}  # every router is running
    beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis", **up)
    assert "rolled-back" in beta.status()
    every = f"{ROUTERS} valhalla-offroad valhalla-mtb valhalla-paved valhalla-paved-weekend"
    restarts = _restarts(beta.calls())
    assert restarts[0] == f"restart {ROUTERS} valhalla-offroad valhalla-mtb"
    assert restarts[1] == f"restart {every}"


def test_a_compose_change_recreates_photon_and_the_four_routers(beta: Beta) -> None:
    beta.release("v0.2.0", {"compose.beta.yaml": "services: {}\n"})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert "deployed: v0.2.0" in beta.status(), done.stdout
    assert f"up -d photon {ROUTERS}\n" in beta.calls()
    assert "offroad" not in beta.calls()


@pytest.mark.parametrize("limit_set_up", [False, True])
def test_a_rollback_takes_every_router_out_of_the_shared_limit(
    beta: Beta, tmp_path: Path, limit_set_up: bool
) -> None:
    """The larger caps are only safe together, inside the one limit (router-limit.sh): where it is
    set up, a rollback makes the running trail routers again beside the four."""
    units = tmp_path / "units"
    units.mkdir()
    if limit_set_up:
        (units / "system-rmrouters.slice").write_text("")
    beta.release(
        "v0.2.0",
        {
            "compose.beta.routers.yaml": "services: {}\n",
            "scripts/beta/smoke-test.sh": STUB_SMOKE_FAILS,
        },
    )
    up = {"STUB_ROUTERS_UP": "1", "STUB_PAVED_UP": "1", "RM_LIMIT_UNITS": str(units)}
    beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis", **up)
    assert "rolled-back" in beta.status()
    ups = [c for c in beta.calls().splitlines() if c.startswith("up -d photon")]
    assert len(ups) == 2  # the release's own (the new file is a compose file), then the rollback's
    every = {*ROUTERS.split(), "valhalla-offroad", "valhalla-mtb", "valhalla-paved"}
    every.add("valhalla-paved-weekend")
    assert set(ups[1].split()[3:]) == (every if limit_set_up else set(ROUTERS.split()))


def test_a_tag_older_than_the_deployed_release_does_not_descend_and_is_held(beta: Beta) -> None:
    # v0.1.1 (a later commit) is deployed; v0.2.0 is then put on v0.1.0's commit, an ancestor.
    later = beta.release("v0.1.1", {"src/core/a.py": "x = 1.1\n"})
    git(beta.src, "fetch", "-q", "--tags", "origin")
    git(beta.src, "checkout", "-q", "--detach", later)
    env = (beta.src / ".env").read_text().replace(beta.v1[:12], later[:12])
    (beta.src / ".env").write_text(env)
    (beta.cd / "deployed-tag").write_text("v0.1.1\n")
    (beta.cd / "deployed-sha").write_text(later + "\n")
    git(beta.origin, "tag", "-a", "v0.2.0", "-m", "v0.2.0", beta.v1)
    beta.sha = beta.v1
    beta.green()
    beta.agent("run")
    assert "held" in beta.status() and "does not descend from the deployed release" in beta.status()
    assert (beta.cd / "hold" / "v0.2.0").exists()
    assert "stop api worker" not in beta.calls()


def test_a_new_lockfile_waits_even_when_the_old_one_has_node_modules(beta: Beta) -> None:
    beta.node_modules(b"{}\n")  # v0.1.0's lockfile
    new_lock = '{"lockfileVersion": 3}\n'
    beta.release("v0.2.0", {"frontend/package-lock.json": new_lock})
    done = beta.agent("run", STUB_HAS_IMAGES="1")
    assert "waiting" in beta.status() and "node_modules" in beta.status()
    assert cd_logic.lock_hash(new_lock) in beta.status()
    assert "the front end's package files changed" in done.stdout
    assert "stop api worker" not in beta.calls()


def test_a_front_end_release_is_built_before_the_stop_and_installed(beta: Beta) -> None:
    beta.node_modules(b"{}\n")
    sha = beta.release("v0.2.0", {"frontend/src/x.ts": "export {}\n", **MIG})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    front = beta.data / "frontend"
    assert (front / "index.html").read_text() == "<html>new</html>\n"
    assert (front / "assets" / "app-1.js").exists()
    built = (front / "beta-build.txt").read_text()
    assert "VITE_BETA=1\n" in built and f"git={sha}\n" in built
    calls = beta.calls()
    build = next(line for line in calls.splitlines() if "/out" in line)
    for flag in ("--pull never", "--network none", "--memory=1536m", "--oom-score-adj=1000"):
        assert flag in build, flag
    # frontend-build.sh's mounts: the whole exported tree, for tests that read beside frontend/
    assert ":/repo:ro" in build and "-w /repo/frontend" in build
    _order(calls, build, "stop api worker", "pg_dump", "up -d api worker", "smoke --local")


def test_a_front_end_rollback_puts_back_the_page_and_its_build_record(beta: Beta) -> None:
    beta.node_modules(b"{}\n")
    beta.release(
        "v0.2.0",
        {"frontend/src/x.ts": "export {}\n", "scripts/beta/smoke-test.sh": STUB_SMOKE_FAILS},
    )
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert "rolled-back" in beta.status(), done.stdout
    front = beta.data / "frontend"
    assert (front / "index.html").read_text() == "<html>old</html>\n"
    assert "git=old" in (front / "beta-build.txt").read_text()
    assert "rollback: restore-index" in done.stdout


@pytest.mark.parametrize(
    "args",
    [
        ("hold", "v1.2.3-rc1"),
        ("retry", "v0.2"),
        ("hold", "v1.2.3/../../x"),
        ("retry", "v1.2.3/../../x"),
        ("mark-deployed", "v1.2.3-rc1"),
    ],
)
def test_hold_retry_and_mark_deployed_refuse_anything_but_a_strict_tag(
    beta: Beta, args: tuple
) -> None:
    (beta.cd / "hold" / "v1.2.3").mkdir(parents=True)
    sentinel = beta.cd / "x"
    sentinel.write_text("keep\n")
    done = beta.agent(*args)
    assert done.returncode == 2, done.stdout + done.stderr
    assert sentinel.exists()
    assert [p.name for p in (beta.cd / "hold").iterdir()] == ["v1.2.3"]
    assert not any((beta.cd / "hold" / "v1.2.3").iterdir())


def test_a_release_with_nothing_for_the_server_is_recorded_without_a_stop(beta: Beta) -> None:
    sha = beta.release("v0.2.0", {"docs/NOTES.md": "x\n", ".github/workflows/x.yml": "x: 1\n"})
    done = beta.agent("run", STUB_HAS_IMAGES="1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status() and "without touching the stack" in beta.status()
    assert beta.head() == sha
    assert f"TAG={sha[:12]}\n" in (beta.src / ".env").read_text()
    calls = beta.calls()
    assert f"docker tag {API}:{beta.v1[:12]} {API}:{sha[:12]}" in calls
    assert "stop api worker" not in calls and "up -d" not in calls and "pg_dump" not in calls
    beta.agent("run")
    assert "up-to-date: v0.2.0" in beta.status()


def test_a_new_tag_on_the_deployed_commit_is_only_recorded(beta: Beta) -> None:
    beta.tag("v0.2.0")
    done = beta.agent("run", STUB_HAS_IMAGES="1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    assert (beta.cd / "deployed-sha").read_text().strip() == beta.v1
    assert "docker tag" not in beta.calls() and "stop api worker" not in beta.calls()


def test_a_pass_stopped_mid_deploy_records_it_and_the_next_pass_rolls_it_back(beta: Beta) -> None:
    sha = beta.release("v0.2.0", {"src/core/a.py": "x = 2\n", **MIG})
    run = {"STUB_HAS_IMAGES": "1", "STUB_RUNNING": "postgis", "STUB_PENDING": "1"}
    done = beta.agent("run", session=True, STUB_KILL_AT_MIGRATE="TERM", **run)
    assert done.returncode == 143, done.stdout + done.stderr
    assert "interrupted" in beta.status() and "next pass rolls it back" in beta.status()
    marker = (beta.cd / "in-progress").read_text()
    assert "tag=v0.2.0\n" in marker and "migrate" in marker and "interrupted=" in marker
    assert beta.head() == sha  # the checkout had moved
    assert "IN PROGRESS" in beta.agent("status").stdout
    dry = beta.agent("run", "--dry-run")
    assert "rolls that deploy back" in dry.stdout and beta.head() == sha
    beta.log.unlink()
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert done.returncode == 1, done.stdout
    assert "rolled-back" in beta.status() and "stopped mid-deploy" in beta.status()
    assert "drift" not in done.stdout
    assert beta.head() == beta.v1
    assert f"TAG={beta.v1[:12]}\n" in (beta.src / ".env").read_text()
    assert "pg_restore" in beta.calls()  # the migration had run
    assert (beta.cd / "deployed-tag").read_text().strip() == "v0.1.0"
    assert (beta.cd / "failed" / "v0.2.0").exists()
    assert not (beta.cd / "in-progress").exists()
    beta.agent("run")
    assert "failed" in beta.status()  # not tried again until retry


def test_a_pass_killed_outright_mid_deploy_is_rolled_back_next_time(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n", **MIG})
    run = {"STUB_HAS_IMAGES": "1", "STUB_RUNNING": "postgis", "STUB_PENDING": "1"}
    done = beta.agent("run", session=True, STUB_KILL_AT_MIGRATE="KILL", **run)
    assert done.returncode == -9
    marker = (beta.cd / "in-progress").read_text()
    assert "migrate" in marker and "interrupted=" not in marker
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert "rolled-back" in beta.status(), done.stdout
    assert beta.head() == beta.v1


def test_a_pass_stopped_during_the_predraw_leaves_a_deployed_release(beta: Beta) -> None:
    sha = beta.release("v0.2.0", {"src/core/stress_tiles.py": "FORMAT_VERSION = 8\n"})
    done = beta.agent(
        "run",
        session=True,
        STUB_KILL_AT_PREDRAW="TERM",
        STUB_HAS_IMAGES="1",
        STUB_RUNNING="postgis",
    )
    assert done.returncode == 143
    assert "deployed: v0.2.0" in beta.status() and "during the pre-draw" in beta.status()
    assert (beta.cd / "deployed-sha").read_text().strip() == sha
    assert (beta.cd / "previous-tag").read_text().strip() == "v0.1.0"
    assert not (beta.cd / "in-progress").exists()
    beta.agent("run")
    assert "up-to-date: v0.2.0" in beta.status()


def test_a_leftover_marker_that_touched_nothing_lets_the_pass_go_on(beta: Beta) -> None:
    sha = beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    (beta.cd / "in-progress").write_text(
        f"tag=v0.2.0\nnew={sha}\nold={beta.v1}\nold_tag=v0.1.0\nsteps=\npid=1\n"
    )
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert "had not touched the stack" in done.stdout
    assert "deployed: v0.2.0" in beta.status(), done.stdout


def test_a_marker_that_does_not_match_the_deployed_release_is_broken(beta: Beta) -> None:
    (beta.cd / "in-progress").write_text(
        f"tag=v0.2.0\nnew={'b' * 40}\nold={'c' * 40}\nold_tag=v0.0.9\nsteps=stopped\npid=1\n"
    )
    beta.agent("run")
    assert "broken" in beta.status() and (beta.cd / "BROKEN").exists()


def _hold_the_lock(beta: Beta, seconds: str) -> subprocess.Popen:
    # -o: `sleep` does not inherit the lock, so killing flock releases it. Without it the
    # orphaned `sleep 30` held the lock on, and the 3 s phase below waited out all 30.
    holder = subprocess.Popen(["flock", "-o", str(beta.cd / "lock"), "sleep", seconds])
    for _ in range(100):
        probe = subprocess.run(["flock", "-n", str(beta.cd / "lock"), "true"], check=False)
        if probe.returncode != 0:
            return holder
        time.sleep(0.05)
    holder.kill()
    pytest.fail("the lock was never taken")


def test_a_pass_waits_out_a_short_hold_of_its_lock(beta: Beta) -> None:
    """The alert check holds the lock for its whole run, as often as a pass comes (2026-12-29)."""
    holder = _hold_the_lock(beta, "2")
    try:
        assert "another pass is running" not in beta.agent("run").stdout
        assert beta.status()
    finally:
        holder.wait()
    holder = _hold_the_lock(beta, "30")
    try:
        done = beta.agent("run", RM_CD_LOCK_WAIT_S="1")
        assert done.returncode == 0 and "another pass is running" in done.stdout
    finally:
        holder.kill()
        holder.wait()


def test_pause_says_when_a_pass_is_running_and_wait_waits_for_it(beta: Beta) -> None:
    done = beta.agent("pause", "shipping")
    assert done.returncode == 0 and "no pass is running now" in done.stdout
    holder = _hold_the_lock(beta, "30")
    try:
        done = beta.agent("pause", "shipping")
        assert done.returncode == 0 and "a pass is running now" in done.stderr
        assert "running:" in beta.agent("status").stdout
    finally:
        holder.kill()
        holder.wait()
    holder = _hold_the_lock(beta, "3")
    try:
        started = time.monotonic()
        done = beta.agent("pause", "--wait", "shipping", "by", "hand")
        waited = time.monotonic() - started
        assert done.returncode == 0 and "it ended" in done.stdout
        assert "it is safe to work by hand" in done.stdout
        # it really waited for the lock: the holder had about 3 s left when pause started
        assert waited >= 2.0, waited
    finally:
        holder.wait()
    assert (beta.cd / "PAUSED").read_text().split(" ", 1)[1] == "shipping by hand\n"


@pytest.mark.parametrize("window", ["02-02", "00-00", "25-03", "2-6", "ab"])
def test_a_deploy_window_that_makes_no_sense_is_an_error_in_status(beta: Beta, window: str) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", RM_CD_WINDOW=window)
    assert done.returncode == 1
    assert "error:" in beta.status() and "RM_CD_WINDOW" in beta.status()
    assert "SETTING:" in beta.agent("status", RM_CD_WINDOW=window).stdout


@pytest.mark.parametrize(
    "window, hour, inside",
    [
        ("02-06", "02", True),
        ("02-06", "05", True),
        ("02-06", "06", False),
        ("02-06", "01", False),
        ("22-04", "23", True),
        ("22-04", "03", True),
        ("22-04", "04", False),
        ("22-04", "12", False),
        ("00-24", "23", True),
    ],
)
def test_the_deploy_window_and_its_wrap_past_midnight(
    beta: Beta, window: str, hour: str, inside: bool
) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", "--dry-run", RM_CD_WINDOW=window, STUB_HOUR=hour)
    assert ("would deploy v0.2.0" in done.stdout) is inside, done.stdout
    assert ("outside the deploy window" in done.stdout) is not inside


@pytest.mark.parametrize(
    ("utc", "waits"), [("0654", False), ("0655", True), ("0729", True), ("0730", False)]
)
def test_no_deploy_starts_in_the_nightly_backup_slot(beta: Beta, utc: str, waits: bool) -> None:
    """OPS-5: the backup runs at 07:00 UTC; a deploy does not start from 06:55 to 07:30."""
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", "--dry-run", STUB_UTC=utc)
    assert ("would deploy v0.2.0" in done.stdout) is not waits, done.stdout
    assert ("nightly backup runs at 07:00 UTC" in done.stdout) is waits


@pytest.mark.parametrize(
    ("utc", "waits"), [("2354", False), ("2355", True), ("0029", True), ("0030", False)]
)
def test_the_backup_slot_follows_nightly_backup_cron_across_midnight(
    tmp_path: Path, utc: str, waits: bool
) -> None:
    """Review round 2: the slot is read from NIGHTLY_BACKUP_CRON in the checkout."""
    if shutil.which("git") is None or shutil.which("flock") is None:
        pytest.skip("needs git and flock")
    beta = Beta(tmp_path, {"src/config/procrastinate.py": 'NIGHTLY_BACKUP_CRON = "0 0 * * *"\n'})
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", "--dry-run", STUB_UTC=utc)
    assert ("would deploy v0.2.0" in done.stdout) is not waits, done.stdout
    said = "the nightly backup runs at 00:00 UTC; deploying after 00:30 UTC"
    assert (said in done.stdout) is waits


def test_a_deploy_window_without_time_zone_data_is_an_error_in_status(beta: Beta) -> None:
    """Review round 2: a host without tzdata would read the window in UTC; it is an error."""
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", RM_CD_WINDOW="02-06", STUB_NO_TZDATA="1")
    assert done.returncode == 1
    assert "error:" in beta.status() and "tzdata" in beta.status()


def test_an_origin_other_than_the_ci_repository_is_an_error(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    git(beta.src, "remote", "set-url", "origin", "https://someone:hunter2token@github.com/x/y.git")
    beta.agent("run")
    assert "error:" in beta.status() and "Macrophage87/RouteMaker" in beta.status()
    assert "hunter2token" not in beta.status()
    git(beta.src, "remote", "set-url", "origin", "http://github.com/Macrophage87/RouteMaker.git")
    beta.agent("run")
    assert "error:" in beta.status()
    assert "api.github.com" not in beta.calls()


def test_too_little_space_on_docker_s_root_waits(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", STUB_DOCKER_ROOT=str(beta.tmp), RM_CD_DOCKER_FREE_GIB="999999999")
    assert "waiting" in beta.status() and "Docker's root" in beta.status(), done.stdout
    assert "stop api worker" not in beta.calls()


def test_status_shows_disk_images_and_kept_databases(beta: Beta) -> None:
    out = beta.agent("status", STUB_DOCKER_ROOT=str(beta.tmp)).stdout
    for needle in ("disk free:", "api images:", "kept dbs:", "node_modules:"):
        assert needle in out, needle


# --- revision 4: the compose gate failing, each stop signal, pause and mark-deployed over a
# half-done deploy, a record cut off part-way, and the report link ---


def test_a_docs_only_release_whose_compose_gate_fails_is_not_recorded(beta: Beta) -> None:
    sha = beta.release("v0.2.0", {"docs/NOTES.md": "x\n"})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_GATE_FAIL=sha[:12])
    assert done.returncode == 1, done.stdout + done.stderr
    assert "FAILED: the compose gate" in done.stdout
    assert "rolled-back" in beta.status()
    assert (beta.cd / "deployed-tag").read_text().strip() == "v0.1.0"
    assert (beta.cd / "deployed-sha").read_text().strip() == beta.v1
    assert beta.head() == beta.v1
    assert f"TAG={beta.v1[:12]}\n" in (beta.src / ".env").read_text()
    assert "stop api worker" not in beta.calls()
    assert (beta.cd / "failed" / "v0.2.0").exists()
    assert not (beta.cd / "in-progress").exists()


def test_a_code_release_whose_compose_gate_fails_is_rolled_back(beta: Beta) -> None:
    sha = beta.release("v0.2.0", {"src/core/a.py": "x = 2\n", **MIG})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis", STUB_GATE_FAIL=sha[:12])
    assert done.returncode == 1, done.stdout + done.stderr
    assert "FAILED: the compose gate" in done.stdout
    assert "rolled-back" in beta.status()
    assert (beta.cd / "deployed-tag").read_text().strip() == "v0.1.0"
    assert beta.head() == beta.v1
    assert f"TAG={beta.v1[:12]}\n" in (beta.src / ".env").read_text()
    calls = beta.calls()
    assert "migrate --noinput" not in calls
    _order(calls, "stop api worker", "up -d api worker", "smoke")
    assert (beta.cd / "failed" / "v0.2.0").exists()


@pytest.mark.parametrize(("sig", "rc"), [("TERM", 143), ("INT", 130), ("HUP", 129)])
def test_each_stop_signal_leaves_an_interrupted_record(beta: Beta, sig: str, rc: int) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n", **MIG})
    run = {"STUB_HAS_IMAGES": "1", "STUB_RUNNING": "postgis", "STUB_PENDING": "1"}
    done = beta.agent("run", session=True, STUB_KILL_AT_MIGRATE=sig, **run)
    assert done.returncode == rc, done.stdout + done.stderr
    assert "interrupted" in beta.status() and f"(SIG{sig})" in beta.status()
    assert f" SIG{sig}\n" in (beta.cd / "in-progress").read_text()


def _ship_v2_by_hand(beta: Beta, build: str) -> str:
    """v0.2.0 needs the owner (deploy/), so it is held; then it is shipped by hand."""
    sha = beta.release("v0.2.0", {"deploy/beta/401.html": "<p>x</p>\n"})
    beta.agent("run")
    assert (beta.cd / "hold" / "v0.2.0").exists()
    git(beta.src, "checkout", "-q", "--detach", sha)
    env = (beta.src / ".env").read_text().replace(beta.v1[:12], sha[:12])
    (beta.src / ".env").write_text(env)
    (beta.data / "frontend" / "beta-build.txt").write_text(build)
    return sha


def _half_done(beta: Beta, sha: str, steps: str = "stopped,image") -> None:
    (beta.cd / "in-progress").write_text(
        f"tag=v0.2.0\nnew={sha}\nold={beta.v1}\nold_tag=v0.1.0\nsteps={steps}\npid=1\n"
        "interrupted=20261009T000000Z SIGTERM\n"
    )


def test_mark_deployed_with_a_live_link_that_is_not_plain_https_warns_and_keeps_the_old(
    beta: Beta,
) -> None:
    (beta.cd / "report-url").write_text("https://example.invalid/old\n")
    _ship_v2_by_hand(beta, "VITE_BETA=1\nVITE_BETA_REPORT_URL=http://x\ngit=x\n")
    done = beta.agent("mark-deployed", "v0.2.0")
    assert done.returncode == 0, done.stderr
    assert "WARNING" in done.stderr
    assert (beta.cd / "report-url").read_text().strip() == "https://example.invalid/old"
    assert (beta.cd / "deployed-tag").read_text().strip() == "v0.2.0"


def test_mark_deployed_keeps_the_recorded_link_when_the_build_names_none(beta: Beta) -> None:
    (beta.cd / "report-url").write_text("https://example.invalid/old\n")
    _ship_v2_by_hand(beta, "VITE_BETA=1\ngit=x\n")
    done = beta.agent("mark-deployed", "v0.2.0")
    assert done.returncode == 0, done.stderr
    assert "kept" in done.stdout
    assert (beta.cd / "report-url").read_text().strip() == "https://example.invalid/old"
    assert (beta.cd / "deployed-tag").read_text().strip() == "v0.2.0"


def test_mark_deployed_over_a_half_done_deploy_needs_force(beta: Beta) -> None:
    sha = _ship_v2_by_hand(beta, "VITE_BETA=1\nVITE_BETA_REPORT_URL=\ngit=x\n")
    _half_done(beta, sha)
    done = beta.agent("mark-deployed", "v0.2.0")
    assert done.returncode == 2 and "half done" in done.stderr, done.stdout + done.stderr
    assert "--force" in done.stderr
    assert (beta.cd / "deployed-tag").read_text().strip() == "v0.1.0"
    assert (beta.cd / "in-progress").exists()
    done = beta.agent("mark-deployed", "--force", "v0.2.0")
    assert done.returncode == 0, done.stderr
    assert (beta.cd / "deployed-tag").read_text().strip() == "v0.2.0"
    assert not (beta.cd / "in-progress").exists()


def test_mark_deployed_over_a_record_that_touched_nothing_needs_no_force(beta: Beta) -> None:
    sha = _ship_v2_by_hand(beta, "VITE_BETA=1\nVITE_BETA_REPORT_URL=\ngit=x\n")
    _half_done(beta, sha, steps="")
    done = beta.agent("mark-deployed", "v0.2.0")
    assert done.returncode == 0, done.stderr
    assert not (beta.cd / "in-progress").exists()


def test_pause_over_a_half_done_deploy_says_it_is_not_safe_and_status_says_paused(
    beta: Beta,
) -> None:
    sha = beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    _half_done(beta, sha)
    done = beta.agent("pause", "shipping")
    assert done.returncode == 0, done.stderr
    assert "IN PROGRESS" in done.stdout and "NOT yet safe" in done.stdout
    assert "it is safe to work by hand" not in done.stdout
    assert "auto-release.sh resume, then auto-release.sh run" in done.stdout
    assert "mark-deployed --force" in done.stdout
    status = beta.agent("status").stdout
    assert "IN PROGRESS" in status and "PAUSED, so nothing rolls it back" in status
    assert "the next pass rolls it back" not in status
    # pause --wait over a pass that ends and leaves the record says the same
    holder = _hold_the_lock(beta, "1")
    try:
        done = beta.agent("pause", "--wait", "shipping")
        assert "it ended" in done.stdout and "NOT yet safe" in done.stdout
    finally:
        holder.wait()
    # resumed, the next pass rolls it back as before
    beta.agent("resume")
    assert "the next pass rolls it back" in beta.agent("status").stdout


def test_pause_over_a_record_that_touched_nothing_is_safe(beta: Beta) -> None:
    sha = beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    _half_done(beta, sha, steps="")
    done = beta.agent("pause", "shipping")
    assert "it is safe to work by hand" in done.stdout and "NOT yet safe" not in done.stdout


def test_a_pass_stopped_inside_the_record_finishes_it(beta: Beta) -> None:
    sha = beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    # Live and smoke-tested; commit_release had moved deployed-sha but not deployed-tag.
    git(beta.src, "fetch", "-q", "--tags", "origin")
    git(beta.src, "checkout", "-q", "--detach", sha)
    env = (beta.src / ".env").read_text().replace(beta.v1[:12], sha[:12])
    (beta.src / ".env").write_text(env)
    (beta.cd / "deployed-sha").write_text(sha + "\n")
    _half_done(beta, sha, steps="stopped,image,snapshot,index_saved,checkout,tag_set,started")
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "recorded part-way" in done.stdout
    assert (beta.cd / "deployed-tag").read_text().strip() == "v0.2.0"
    assert (beta.cd / "previous-tag").read_text().strip() == "v0.1.0"
    assert not (beta.cd / "in-progress").exists()
    assert "up-to-date: v0.2.0" in beta.status()
    assert "stop api worker" not in beta.calls()


def test_prune_drops_a_half_written_dump_and_a_fourth_pre_update_dump(beta: Beta) -> None:
    backups = beta.cd / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    (backups / "pre-release-20261009T000000Z.dump.part").write_text("partial")
    (backups / "routemaker-20261009T000000Z.dump.age.part").write_text("partial")
    swaps = [backups / f"pre-update-2026100{day}T000000Z.dump" for day in range(1, 5)]
    for hours, dump in zip((40, 30, 20, 10), swaps, strict=True):
        dump.write_text("dump")
        os.utime(dump, (time.time() - hours * 3600,) * 2)
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert "deployed: v0.2.0" in beta.status(), done.stdout
    assert not list(backups.glob("*.part"))
    # Of a map swap's dumps, the newest three stay.
    assert [d.exists() for d in swaps] == [False, True, True, True]


def test_every_pass_drops_pre_update_dumps_older_than_six_and_a_half_days(beta: Beta) -> None:
    """Plain, for the rollback here, so kept no longer than the nightly dumps: on every
    pass, with or without a release, except the one a stopped pass's rollback will need."""
    backups = beta.cd / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    aged = backups / "pre-release-20261001T000000Z.dump"
    needed = backups / "pre-rollback-20261002T000000Z.dump"
    recent = backups / "pre-release-20261003T000000Z.dump"
    # A map swap's, written here by receive-data.sh.
    swap = backups / "pre-update-20261001T000000Z.dump"
    recent_swap = backups / "pre-update-20261003T000000Z.dump"
    for dump, days in ((aged, 7), (needed, 8), (recent, 6), (swap, 7), (recent_swap, 6)):
        dump.write_text("dump")
        os.utime(dump, (time.time() - days * 86400,) * 2)
    (beta.cd / "run-snapshot").write_text(f"{needed}\n")

    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")

    assert not aged.exists() and not swap.exists(), done.stdout + done.stderr
    assert needed.exists() and recent.exists() and recent_swap.exists()


def test_the_handout_and_runbook_say_what_a_deploy_looks_like() -> None:
    """Re-check r3: accessibility SF (the handout), operations N1 and spec SF1 (the runbook)."""
    handout = (REPO / "docs" / "BETA-TESTER-HANDOUT.md").read_text()
    tester = handout[handout.index("cut here: send everything below") :]
    section7 = tester[tester.index("3. Reporting a problem") :]
    for needed in (
        "Router unavailable",
        "not available right now",
        "502 Bad Gateway",
        "half an hour",
    ):
        assert needed in " ".join(section7.split()), needed
    assert '"Back soon"' in tester[tester.index("4. Updates") :]
    assert "nightly" not in tester.lower() and "every night" not in tester.lower()
    runbook = (REPO / "docs" / "BETA-RUNBOOK.md").read_text()
    by_hand = runbook[
        runbook.index("## Shipping an update later") : runbook.index("**New data only**")
    ]
    assert "IN PROGRESS" in by_hand and "mark-deployed --force" in by_hand
    assert by_hand.index("status") < by_hand.index("mark-deployed --force")
    cd = runbook[runbook.index("## Continuous deployment") :]
    assert "usually under 5 minutes" in cd and "10-20 minutes" not in cd
    assert "resend the\n  handout" in cd or "resend the handout" in cd


# --- the owner's alerts (alert.sh, review OPS-1) ---

STUB_ALERT = """#!/bin/sh
# knows: release-notes)
printf '%s|' "$@" >> "$STUB_ALERTS"; echo >> "$STUB_ALERTS"
"""


def _alerts(beta: Beta) -> list[str]:
    path = beta.tmp / "alerts.log"
    return path.read_text().splitlines() if path.exists() else []


def test_a_held_release_is_sent_to_the_owner_once_per_tag(beta: Beta) -> None:
    (beta.cd / "bin" / "alert.sh").write_text(STUB_ALERT)
    (beta.cd / "bin" / "alert.sh").chmod(0o755)
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"}, annotated=False)
    for _ in range(2):
        beta.agent("run", STUB_ALERTS=str(beta.tmp / "alerts.log"))
    sent = _alerts(beta)
    assert len(sent) == 2  # alert.sh itself drops the repeat by its id
    assert all(line.startswith("send|deploy|held v0.2.0|held: v0.2.0") for line in sent)


def test_a_release_that_waits_over_half_an_hour_is_sent_to_the_owner(beta: Beta) -> None:
    _alert_stub(beta)
    alerts = str(beta.tmp / "alerts.log")
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    beta.green(status="in_progress", conclusion="")
    beta.agent("run", STUB_ALERTS=alerts)
    assert "waiting" in beta.status()
    assert _alerts(beta) == []  # the first wait is only noted
    since = (beta.cd / "waiting").read_text().split()
    (beta.cd / "waiting").write_text(f"{since[0]} {int(since[1]) - 31 * 60}\n")
    beta.agent("run", STUB_ALERTS=alerts)
    sent = _alerts(beta)
    assert len(sent) == 1 and sent[0].startswith("send|deploy|waiting ")
    assert "waiting for over 30 min: v0.2.0: the test or a11y check run" in sent[0]
    # Another result forgets the wait.
    beta.green()
    beta.agent("run", "--dry-run", STUB_ALERTS=alerts)
    beta.agent("run", STUB_ALERTS=alerts, STUB_HAS_IMAGES="1", STUB_RUNNING="postgis")
    assert "deployed" in beta.status()
    assert not (beta.cd / "waiting").exists()


def test_a_planned_wait_never_alerts(beta: Beta) -> None:
    _alert_stub(beta)
    beta.vars.write_text(beta.vars.read_text() + "export RM_CD_WINDOW=02-06\n")
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    for _ in range(2):
        beta.agent("run", STUB_HOUR="12", STUB_ALERTS=str(beta.tmp / "alerts.log"))
        assert "outside the deploy window" in beta.status()
    assert _alerts(beta) == [] and not (beta.cd / "waiting").exists()


def test_a_quiet_pass_sends_nothing_and_a_missing_alert_script_is_fine(beta: Beta) -> None:
    done = beta.agent("run")
    assert done.returncode == 0, done.stdout + done.stderr
    (beta.cd / "bin" / "alert.sh").write_text(STUB_ALERT)
    (beta.cd / "bin" / "alert.sh").chmod(0o755)
    beta.agent("run", STUB_ALERTS=str(beta.tmp / "alerts.log"))
    # Up to date only clears an earlier alert (alert.sh posts "working again" only after one).
    assert _alerts(beta) == ["clear|deploy|the release agent is working again (v0.1.0 deployed)|"]


def _alert_stub(beta: Beta, text: str = STUB_ALERT) -> None:
    (beta.cd / "bin" / "alert.sh").write_text(text)
    (beta.cd / "bin" / "alert.sh").chmod(0o755)


def _release_hook(beta: Beta) -> None:
    (beta.state / "release-webhook").write_text("https://discord.com/api/webhooks/1/x\n")


def test_a_deploy_also_posts_the_releases_notes_for_riders(beta: Beta) -> None:
    _alert_stub(beta)
    _release_hook(beta)
    beta.release("v0.2.0", {"docs/releases/v0.2.0.md": "**Fixed**\n- a thing\n"})
    done = beta.agent("run", STUB_HAS_IMAGES="1", STUB_ALERTS=str(beta.tmp / "alerts.log"))
    assert done.returncode == 0, done.stdout + done.stderr
    sent = _alerts(beta)
    assert sent[0].startswith("note|deployed v0.2.0 ")
    notes = beta.src / "docs" / "releases" / "v0.2.0.md"
    assert f"release-notes|v0.2.0|{notes}|" in sent
    assert sent[-1] == "clear|release-notes|the release notes for v0.2.0 are posted|"
    assert notes.read_text() == "**Fixed**\n- a thing\n"  # the deployed checkout's own file


# What a full code deploy needs from the stubs (as in the green code release test).
DEPLOY = {"STUB_HAS_IMAGES": "1", "STUB_RUNNING": "postgis"}


def test_a_deploy_refreshes_the_installed_alert_script_first(beta: Beta) -> None:
    _alert_stub(beta)
    _release_hook(beta)
    newer = STUB_ALERT.replace("printf '%s|'", "printf 'new|' >> \"$STUB_ALERTS\"; printf '%s|'")
    # A migration, so the api is stopped and riders are told (a release without one swaps in place).
    beta.release("v0.2.0", {"scripts/beta/alert.sh": newer, **MIG})
    done = beta.agent("run", **DEPLOY, STUB_ALERTS=str(beta.tmp / "alerts.log"))
    assert done.returncode == 0, done.stdout + done.stderr
    assert (beta.cd / "bin" / "alert.sh").read_text() == newer
    sent = _alerts(beta)
    # The riders' "updating" goes out before the new copy is in, from the copy then installed.
    assert sent[0] == "status|updating|"
    sent = sent[1:]
    assert sent and all(line.startswith("new|") for line in sent)
    assert any(line.startswith("new|release-notes|v0.2.0|") for line in sent), sent
    assert "new|status|done|" in sent


def test_release_notes_are_retried_on_an_up_to_date_pass(beta: Beta) -> None:
    _alert_stub(beta)
    _release_hook(beta)
    beta.agent("run", STUB_ALERTS=str(beta.tmp / "alerts.log"))
    notes = beta.src / "docs" / "releases" / "v0.1.0.md"
    assert f"release-notes|v0.1.0|{notes}|" in _alerts(beta)
    (beta.state / "alerts").mkdir(exist_ok=True)
    (beta.state / "alerts" / "release-posted").write_text("v0.1.0\n")
    (beta.tmp / "alerts.log").unlink()
    beta.agent("run", STUB_ALERTS=str(beta.tmp / "alerts.log"))
    assert not any(line.startswith("release-notes|") for line in _alerts(beta))


def test_a_failing_release_post_is_reported_and_never_fails_the_pass(beta: Beta) -> None:
    failing = STUB_ALERT + 'case "$1" in release-notes) exit 1 ;; esac\n'
    _alert_stub(beta, failing)
    _release_hook(beta)
    done = beta.agent("run", STUB_ALERTS=str(beta.tmp / "alerts.log"))
    assert done.returncode == 0, done.stdout + done.stderr
    assert _alerts(beta)[-1].startswith("send|release-notes|v0.1.0|the release notes for v0.1.0")


def test_an_old_or_broken_alert_script_leaves_the_deploy_alone(beta: Beta) -> None:
    _release_hook(beta)
    _alert_stub(beta, "#!/bin/sh\nexit 2\n")  # an alert.sh from before release-notes
    beta.release("v0.2.0", {"src/core/b.py": "y = 1\n"})
    done = beta.agent("run", **DEPLOY)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    _alert_stub(beta, "#!/bin/sh\n# release-notes)\nexit 2\n")  # knows it, and fails at it
    beta.release("v0.3.0", {"src/core/b.py": "y = 2\n"})
    done = beta.agent("run", **DEPLOY)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.3.0" in beta.status()


def test_a_held_newer_tag_still_posts_the_deployed_releases_notes(beta: Beta) -> None:
    # A release shipped by hand is usually followed by a tag the agent holds or waits on: the
    # live release's notes must not wait for an up-to-date pass that never comes.
    _alert_stub(beta)
    _release_hook(beta)
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"}, annotated=False)
    beta.agent("run", STUB_ALERTS=str(beta.tmp / "alerts.log"))
    assert "held" in beta.status()
    notes = beta.src / "docs" / "releases" / "v0.1.0.md"
    sent = _alerts(beta)
    assert f"release-notes|v0.1.0|{notes}|" in sent
    assert not any(line.startswith("release-notes|v0.2.0|") for line in sent)


def test_a_waiting_newer_tag_still_posts_the_deployed_releases_notes(beta: Beta) -> None:
    _alert_stub(beta)
    _release_hook(beta)
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    beta.green(status="in_progress", conclusion="")
    beta.agent("run", STUB_ALERTS=str(beta.tmp / "alerts.log"))
    assert "waiting" in beta.status()
    assert any(line.startswith("release-notes|v0.1.0|") for line in _alerts(beta))


def test_a_failed_newer_tag_still_posts_the_deployed_releases_notes(beta: Beta) -> None:
    _alert_stub(beta)
    _release_hook(beta)
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    (beta.cd / "failed").mkdir(exist_ok=True)
    (beta.cd / "failed" / "v0.2.0").write_text("rolled back\n")
    beta.agent("run", STUB_ALERTS=str(beta.tmp / "alerts.log"))
    assert "failed" in beta.status()
    sent = _alerts(beta)
    assert any(line.startswith("release-notes|v0.1.0|") for line in sent)
    assert not any(line.startswith("release-notes|v0.2.0|") for line in sent)


def test_no_release_notes_while_paused(beta: Beta) -> None:
    _alert_stub(beta)
    _release_hook(beta)
    beta.agent("pause", "shipping by hand")
    beta.agent("run", STUB_ALERTS=str(beta.tmp / "alerts.log"))
    assert not any(line.startswith("release-notes|") for line in _alerts(beta))


def test_a_held_release_posts_no_release_notes(beta: Beta) -> None:
    _alert_stub(beta)
    _release_hook(beta)
    (beta.state / "alerts").mkdir(exist_ok=True)
    (beta.state / "alerts" / "release-posted").write_text("v0.1.0\n")
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"}, annotated=False)
    beta.agent("run", STUB_ALERTS=str(beta.tmp / "alerts.log"))
    assert not any(line.startswith("release-notes|") for line in _alerts(beta))


# --- the testers' report posts (discord_reports.py live) ---

STUB_REPORTS = """import os, sys
with open(os.environ["STUB_REPORTS"], "a") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
sys.exit(int(os.environ.get("STUB_REPORTS_RC", "0")))
"""


def _bot_token(beta: Beta) -> None:
    (beta.state / "discord").mkdir(exist_ok=True)
    (beta.state / "discord" / "bot-token").write_text("token\n")


def _reports(beta: Beta) -> list[str]:
    path = beta.tmp / "reports.log"
    return path.read_text().splitlines() if path.exists() else []


def test_a_deploy_tells_the_testers_posts_once_per_tag(beta: Beta) -> None:
    _bot_token(beta)
    beta.release("v0.2.0", {"scripts/discord_reports.py": STUB_REPORTS})
    log = str(beta.tmp / "reports.log")
    done = beta.agent("run", **DEPLOY, STUB_REPORTS=log)
    assert done.returncode == 0, done.stdout + done.stderr
    assert _reports(beta) == [f"--dir {beta.state / 'discord'} live v0.2.0"]
    assert (beta.state / "alerts" / "live-posted").read_text() == "v0.2.0\n"
    beta.agent("run", STUB_REPORTS=log)  # up to date: already told
    assert len(_reports(beta)) == 1


def test_no_bot_token_means_no_report_posts(beta: Beta) -> None:
    beta.release("v0.2.0", {"scripts/discord_reports.py": STUB_REPORTS})
    done = beta.agent("run", **DEPLOY, STUB_REPORTS=str(beta.tmp / "reports.log"))
    assert done.returncode == 0, done.stdout + done.stderr
    assert _reports(beta) == []


def test_a_failing_report_post_is_reported_retried_and_never_fails_the_pass(beta: Beta) -> None:
    _alert_stub(beta)
    _bot_token(beta)
    beta.release("v0.2.0", {"scripts/discord_reports.py": STUB_REPORTS})
    env = {
        "STUB_REPORTS": str(beta.tmp / "reports.log"),
        "STUB_ALERTS": str(beta.tmp / "alerts.log"),
    }
    done = beta.agent("run", **DEPLOY, **env, STUB_REPORTS_RC="1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    assert any(line.startswith("send|reports-live|v0.2.0|") for line in _alerts(beta))
    beta.agent("run", **env)
    assert len(_reports(beta)) == 2
    assert _alerts(beta)[-1].startswith("clear|reports-live|")


# --- the riders' changelog posted by the owner's bot (discord_reports.py changelog) ---


def _changelog_channel(beta: Beta) -> None:
    _bot_token(beta)
    (beta.state / "discord" / "changelog-channel").write_text("123\n")


def test_the_bot_posts_the_changelog_once_per_tag_in_place_of_the_webhook(beta: Beta) -> None:
    _alert_stub(beta)
    _release_hook(beta)
    _changelog_channel(beta)
    beta.release("v0.2.0", {"scripts/discord_reports.py": STUB_REPORTS})
    env = {
        "STUB_REPORTS": str(beta.tmp / "reports.log"),
        "STUB_ALERTS": str(beta.tmp / "alerts.log"),
    }
    done = beta.agent("run", **DEPLOY, **env)
    assert done.returncode == 0, done.stdout + done.stderr
    notes = beta.src / "docs" / "releases" / "v0.2.0.md"
    today = subprocess.run(
        ["date", "+%F"], env={"TZ": "America/New_York"}, capture_output=True, text=True
    ).stdout.strip()
    want = f"--dir {beta.state / 'discord'} changelog v0.2.0 {notes} --live-date {today}"
    assert want in _reports(beta)
    assert not any(line.startswith("release-notes|") for line in _alerts(beta))  # no webhook
    assert (beta.state / "alerts" / "release-posted").read_text() == "v0.2.0\n"
    beta.agent("run", **env)
    assert sum(" changelog " in line for line in _reports(beta)) == 1


def test_a_failing_bot_changelog_is_reported_and_retried(beta: Beta) -> None:
    _alert_stub(beta)
    _changelog_channel(beta)
    beta.release("v0.2.0", {"scripts/discord_reports.py": STUB_REPORTS})
    env = {
        "STUB_REPORTS": str(beta.tmp / "reports.log"),
        "STUB_ALERTS": str(beta.tmp / "alerts.log"),
    }
    done = beta.agent("run", **DEPLOY, **env, STUB_REPORTS_RC="1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert any(line.startswith("send|release-notes|v0.2.0|") for line in _alerts(beta))
    beta.agent("run", **env)
    assert sum(" changelog " in line for line in _reports(beta)) == 2
    assert any(line.startswith("clear|release-notes|") for line in _alerts(beta))


# --- rollback: the owner's one command (backlog 2026-11-12, area 09 item 10) ---

UP = {"STUB_HAS_IMAGES": "1", "STUB_RUNNING": "postgis"}


def test_rollback_puts_the_previous_release_back_and_holds_the_undone_one(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    assert beta.agent("run", **UP).returncode == 0
    beta.log.unlink()
    dry = beta.agent("rollback", "--dry-run", **UP)
    assert dry.returncode == 0, dry.stdout + dry.stderr
    assert "v0.1.0 would be put back over v0.2.0" in dry.stdout
    assert "up -d" not in beta.calls() and (beta.cd / "deployed-tag").read_text() == "v0.2.0\n"
    done = beta.agent("rollback", **UP)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.1.0" in beta.status() and "rolled back from v0.2.0" in beta.status()
    assert beta.head() == beta.v1 and f"TAG={beta.v1[:12]}\n" in (beta.src / ".env").read_text()
    calls = beta.calls()
    # no migration either way: the api is swapped, never stopped, and the database left alone
    assert "stop api worker" not in calls and "pg_restore" not in calls
    _order(calls, "up -d api worker", "smoke --local")
    assert (beta.cd / "hold" / "v0.2.0").exists()
    beta.agent("run", **UP)
    assert "held: v0.2.0" in beta.status()
    assert beta.head() == beta.v1


def test_rollback_puts_the_previous_releases_agent_back(beta: Beta) -> None:
    older = (BETA / "cd_logic.py").read_text() + "\n# v0.2.0's agent\n"
    beta.release("v0.2.0", {"scripts/beta/cd_logic.py": older})
    assert beta.agent("run", **UP).returncode == 0
    beta.release("v0.3.0", {"scripts/beta/cd_logic.py": older + "# v0.3.0's agent\n"})
    assert beta.agent("run", **UP).returncode == 0
    assert (beta.cd / "bin" / "cd_logic.py").read_text().endswith("# v0.3.0's agent\n")
    done = beta.agent("rollback", **UP)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (beta.cd / "bin" / "cd_logic.py").read_text() == older


def test_rollback_needs_a_database_choice_when_the_release_carried_a_migration(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n", **MIG})
    assert beta.agent("run", **UP, STUB_PENDING="1").returncode == 0
    snapshot = (beta.cd / "deployed-snapshot").read_text().strip()
    assert Path(snapshot).is_file() and "pre-release-" in snapshot
    done = beta.agent("rollback", **UP)
    assert done.returncode == 1
    assert "--keep-db" in beta.status() and "--restore-db" in beta.status()
    assert (beta.cd / "deployed-tag").read_text() == "v0.2.0\n"
    beta.log.unlink()
    done = beta.agent("rollback", "--restore-db", **UP)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "everything changed since is LOST" in done.stdout
    calls = beta.calls()
    # the database as it is now is snapshotted first, then the one from before v0.2.0 goes back
    _order(calls, "stop api worker", "pg_dump", "pg_restore", "up -d api worker", "smoke --local")
    assert "predraw_stress_tiles" in calls
    assert "deployed: v0.1.0" in beta.status() and beta.head() == beta.v1


def test_rollback_keep_db_leaves_the_database_and_never_stops_the_api(beta: Beta) -> None:
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n", **MIG})
    assert beta.agent("run", **UP, STUB_PENDING="1").returncode == 0
    beta.log.unlink()
    done = beta.agent("rollback", "--keep-db", **UP)
    assert done.returncode == 0, done.stdout + done.stderr
    calls = beta.calls()
    assert "stop api worker" not in calls and "pg_restore" not in calls
    assert "deployed: v0.1.0" in beta.status()


def test_a_rollback_that_fails_puts_the_deployed_release_back(beta: Beta) -> None:
    sha = beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    assert beta.agent("run", **UP).returncode == 0
    done = beta.agent("rollback", **UP, STUB_GATE_FAIL=beta.v1[:12])
    assert done.returncode == 1
    assert "the rollback to v0.1.0 failed, and v0.2.0 is running again" in beta.status()
    assert beta.head() == sha and (beta.cd / "deployed-tag").read_text() == "v0.2.0\n"
    assert not (beta.cd / "hold" / "v0.2.0").exists()


def test_rollback_over_a_hand_shipped_map_release_needs_force(beta: Beta) -> None:
    sha = beta.release("v0.2.0", {"lua/tags.lua": "-- new\n"})
    beta.agent("run")
    assert "held: v0.2.0" in beta.status()
    git(beta.src, "fetch", "-q", "--tags", "origin")
    git(beta.src, "checkout", "-q", "--detach", "v0.2.0")
    env = (beta.src / ".env").read_text().replace(f"TAG={beta.v1[:12]}", f"TAG={sha[:12]}")
    (beta.src / ".env").write_text(env)
    assert beta.agent("mark-deployed", "v0.2.0").returncode == 0
    # mark-deployed records what ran before the hand ship, for rollback
    assert (beta.cd / "previous-tag").read_text() == "v0.1.0\n"
    done = beta.agent("rollback", **UP)
    assert done.returncode == 1
    assert "outside the code: lua/tags.lua" in done.stdout and "rollback-map" in beta.status()
    done = beta.agent("rollback", "--force", **UP)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.1.0" in beta.status() and beta.head() == beta.v1


def test_rollback_without_a_previous_release_or_with_both_db_flags_is_refused(beta: Beta) -> None:
    done = beta.agent("rollback", **UP)
    assert done.returncode == 1 and "no previous release recorded" in beta.status()
    done = beta.agent("rollback", "--keep-db", "--restore-db")
    assert done.returncode == 2 and "not both" in done.stderr


# --- rollback-map: the owner's one command for the map (area 09 item 10) ---


def _two_builds(beta: Beta, variant: str = "standard") -> Path:
    d = beta.data / "tiles" / variant
    for build in ("b1", "b2"):
        (d / build).mkdir(parents=True)
        (d / build / "tiles.tar").write_text(build)
    (d / "current").symlink_to("b2")
    (d / "previous").symlink_to("b1")
    return d


def test_rollback_map_trades_the_graphs_and_tables_and_a_second_run_undoes_it(beta: Beta) -> None:
    std = _two_builds(beta)
    mtb = _two_builds(beta, "mtb")
    env = {**UP, "STUB_ROUTERS_UP": "1", "STUB_LIVE_OLD": "1"}
    dry = beta.agent("rollback-map", "--dry-run", **env)
    assert dry.returncode == 0, dry.stdout + dry.stderr
    assert (
        "graph standard: b2 now, back to b1" in dry.stdout and "live_old trade names" in dry.stdout
    )
    assert (std / "current").readlink() == Path("b2") and "RENAME" not in beta.calls()
    done = beta.agent("rollback-map", **env)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "map-rolled-back" in beta.status()
    for d in (std, mtb):
        assert (d / "current").readlink() == Path("b1") and (d / "previous").readlink() == Path(
            "b2"
        )
    calls = beta.calls()
    assert (
        "ALTER SCHEMA live_old RENAME TO live" in calls
        and "TRUNCATE public.stress_tile_cache" in calls
    )
    # links, then tables, then the rows, routers one at a time (the trail one too), pre-draw, smoke
    _order(
        calls,
        "-v " + str(beta.data / "tiles") + ":/tiles",
        "RENAME TO live_swap",
        "sync_upstreams",
        "restart valhalla-standard",
        "restart valhalla-mtb",
        "predraw_stress_tiles",
        "smoke --local",
    )
    assert "restart valhalla-standard valhalla" not in calls
    again = beta.agent("rollback-map", **env)
    assert again.returncode == 0, again.stdout
    assert (std / "current").readlink() == Path("b2")


def test_rollback_map_goes_back_to_a_packed_map_only_where_it_can_be_served(beta: Beta) -> None:
    std = _two_builds(beta)
    env = {**UP, "STUB_ROUTERS_UP": "1", "STUB_LIVE_OLD": "1"}
    (std / "b1" / "tiles.tar").unlink()
    store = beta.data / "tiles" / "shared" / "b1"

    def refused(why: str) -> None:
        for args in (("--dry-run",), ()):
            done = beta.agent("rollback-map", *args, **env)
            assert done.returncode == 1 and why in done.stdout + done.stderr
        assert (std / "current").readlink() == Path("b2") and "RENAME" not in beta.calls()

    refused("neither a tiles.tar nor its shared store")  # nor the folder of stores
    store.mkdir(parents=True)
    refused("neither a tiles.tar nor its shared store")
    (store / "store.bin").write_text("store")
    (store / "standard.map").write_text("map")
    refused("does not set BETA_SHARED_GRAPHS=1")
    with open(beta.src / ".env", "a") as handle:
        handle.write("BETA_SHARED_GRAPHS=1\n")
    # Set, and the router still the container made before it: a restart would keep its entrypoint.
    env["STUB_ROUTER_ENTRYPOINT"] = '["/conf/run.sh"]'
    refused("beta-compose.sh --profile offroad up -d valhalla-standard")
    env["STUB_ROUTER_ENTRYPOINT"] = '["python3","-I","/conf/shared/serve.py"]'
    done = beta.agent("rollback-map", **env)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (std / "current").readlink() == Path("b1")


def test_rollback_map_takes_the_areas_back_with_the_map_and_forward_again(beta: Beta) -> None:
    _two_builds(beta)
    env_file = beta.src / ".env"
    with env_file.open("a") as out:
        out.write("RM_COVERAGE_AREAS=dc-baltimore,virginia\n")
    (beta.state / "map-areas").write_text("b1 dc-baltimore\nb2 dc-baltimore,virginia\n")
    env = {**UP, "STUB_ROUTERS_UP": "1", "STUB_LIVE_OLD": "1"}

    done = beta.agent("rollback-map", **env)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "RM_COVERAGE_AREAS=dc-baltimore\n" in env_file.read_text()
    _order(beta.calls(), "RENAME TO live_swap", "up -d api worker", "predraw_stress_tiles")
    assert beta.agent("rollback-map", **env).returncode == 0
    assert "RM_COVERAGE_AREAS=dc-baltimore,virginia\n" in env_file.read_text()


def test_rollback_map_says_when_the_older_maps_areas_are_not_known(beta: Beta) -> None:
    _two_builds(beta)
    done = beta.agent("rollback-map", **UP, STUB_ROUTERS_UP="1", STUB_LIVE_OLD="1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "no record of the areas map b1 was built for" in done.stdout


def test_rollback_map_still_goes_back_to_an_older_build(beta: Beta) -> None:
    # The refusal of an older map (import-result.sh --beta) is not in its way.
    old, new = "20261211T070000Z", "20261218T135804Z"
    std = beta.data / "tiles" / "standard"
    for build in (old, new):
        (std / build).mkdir(parents=True)
        (std / build / "tiles.tar").write_text(build)
    (std / "current").symlink_to(new)
    (std / "previous").symlink_to(old)
    done = beta.agent("rollback-map", **UP, STUB_ROUTERS_UP="1", STUB_LIVE_OLD="1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert (std / "current").readlink() == Path(old) and "map-rolled-back" in beta.status()
    assert "import-result" not in beta.calls() and "ogr2ogr" not in beta.calls()


def test_rollback_map_says_when_the_rated_junctions_go_back_too(beta: Beta) -> None:
    _two_builds(beta)
    env = {**UP, "STUB_LIVE_OLD": "1"}
    said = "rated junctions: they came with this map"
    assert said not in beta.agent("rollback-map", "--dry-run", **env).stdout
    done = beta.agent("rollback-map", "--dry-run", **env, STUB_JUNCTION_OLD="with the map")
    assert done.returncode == 0 and said in done.stdout
    done = beta.agent("rollback-map", "--dry-run", **env, STUB_JUNCTION_OLD="alone")
    assert done.returncode == 0 and said not in done.stdout


def test_rollback_map_moves_nothing_when_the_ratings_cannot_go_back(beta: Beta) -> None:
    std = _two_builds(beta)
    env = {**UP, "STUB_LIVE_OLD": "1", "STUB_JUNCTION_OLD": "with the map"}
    for args in (("--dry-run",), ()):
        done = beta.agent("rollback-map", *args, **env, STUB_MISFIT="core_junctionrater")
        assert done.returncode == 1
        assert "Nothing has moved" in done.stdout and "--keep-ratings" in done.stdout
        assert (std / "current").readlink() == Path("b2") and "RENAME" not in beta.calls()
        assert not (beta.cd / "BROKEN").exists()
    done = beta.agent("rollback-map", "--keep-ratings", **env, STUB_MISFIT="core_junctionrater")
    assert done.returncode == 0, done.stdout + done.stderr
    assert (std / "current").readlink() == Path("b1")
    assert "junction_old.trade()" not in beta.calls() and "RENAME TO live_swap" in beta.calls()
    both = beta.agent("rollback-map", "--keep-ratings", "--graphs-only", **env)
    assert both.returncode == 2 and "not both" in both.stderr


def test_rollback_map_whose_tables_fail_puts_the_graphs_back(beta: Beta) -> None:
    builds = [_two_builds(beta, v) for v in ("paved", "paved-weekend", "standard")]
    env = {**UP, "STUB_LIVE_OLD": "1", "STUB_TRADE_RC": "3"}
    done = beta.agent("rollback-map", **env, STUB_LIVE_OID="4711")
    assert done.returncode == 1 and "nothing has changed" in beta.status()
    for d in builds:
        assert (d / "current").readlink() == Path("b2")
        assert (d / "previous").readlink() == Path("b1")
    assert not (beta.cd / "BROKEN").exists() and "restart valhalla" not in beta.calls()
    # where the database cannot say it kept the old tables, nothing is guessed
    done = beta.agent("rollback-map", **env)
    assert done.returncode == 1 and (beta.cd / "BROKEN").exists()
    assert "moved: paved-weekend paved standard" in beta.status()


def test_rollback_map_without_live_old_or_with_graphs_only_leaves_the_tables(beta: Beta) -> None:
    std = _two_builds(beta)
    done = beta.agent("rollback-map", **UP)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "there is no live_old" in done.stdout and "RENAME" not in beta.calls()
    assert (std / "current").readlink() == Path("b1")
    assert "predraw_stress_tiles" not in beta.calls()
    done = beta.agent("rollback-map", "--graphs-only", **UP, STUB_LIVE_OLD="1")
    assert done.returncode == 0 and "RENAME" not in beta.calls()
    assert (std / "current").readlink() == Path("b2")


def test_rollback_map_with_nothing_to_go_back_to_changes_nothing(beta: Beta) -> None:
    done = beta.agent("rollback-map", **UP)
    assert done.returncode == 1 and "nothing to go back to" in beta.status()
    assert "docker run" not in beta.calls()


# --- the image the release workflow built (the owner, 2026-11-12) ---

DIGEST = "ghcr.io/macrophage87/routemaker-api@sha256:" + "ab" * 32


def test_the_tag_s_image_line_is_read_exactly() -> None:
    assert cd_logic.tag_image(f"Release v0.2.0\n\napi-image: {DIGEST}\n") == DIGEST
    assert cd_logic.tag_image("Release v0.2.0\n") is None
    assert cd_logic.tag_image(f"api-image: {DIGEST}\napi-image: {DIGEST}\n") is None
    other = "api-image: ghcr.io/someone/else@sha256:" + "ab" * 32
    assert cd_logic.tag_image(other) is None
    assert cd_logic.tag_image(f"api-image: {DIGEST[:-1]}\n") is None
    assert cd_logic.tag_image(DIGEST.replace("@sha256:", ":") + "\n") is None


@pytest.mark.parametrize(
    "path", ["docker/api.Dockerfile", "docker/requirements.txt", "docker/api-entrypoint.sh"]
)
def test_an_image_file_change_deploys_only_with_the_workflow_s_image(path: str) -> None:
    assert _gate({path: ("a", "b")})["verdict"] == "stop"
    changes = [("M", path)]
    result = cd_logic.gate(changes, lambda side, p: "x", "", ci_image=True)
    assert result["verdict"] == "deploy" and any("pulled" in n for n in result["notes"])
    # it never lets anything else through
    lua = cd_logic.gate([("M", "lua/tags.lua")], lambda side, p: "x", "", ci_image=True)
    assert lua["verdict"] == "stop"


COMMIT = "c0" * 20
SIGNER = "https://github.com/Macrophage87/RouteMaker/.github/workflows/release.yml@refs/heads/main"


def _der(tag: int, body: bytes) -> bytes:
    n = len(body)
    if n < 0x80:
        return bytes([tag, n]) + body
    size = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([tag, 0x80 | len(size)]) + size + body


def _fake_cert(signer: str = SIGNER, commit: str = COMMIT) -> bytes:
    """A certificate-shaped DER: TBS with an extensions block holding Fulcio's two extensions."""

    def ext(oid: str, text: str) -> bytes:
        value = _der(0x04, _der(0x0C, text.encode()))
        return _der(0x30, _der(0x06, cd_logic._der_oid(oid)) + value)

    exts = ext(cd_logic.FULCIO_BUILD_SIGNER_URI, signer) + ext(
        cd_logic.FULCIO_SOURCE_DIGEST, commit
    )
    tbs = _der(0x30, _der(0xA0, _der(0x02, b"\x02")) + _der(0xA3, _der(0x30, exts)))
    return _der(0x30, tbs + _der(0x30, b"") + _der(0x03, b"\x00"))


def _attestations(
    digest: str = DIGEST,
    ref: str = "refs/heads/main",
    path: str = ".github/workflows/release.yml",
    repo: str = "https://github.com/Macrophage87/RouteMaker",
    commit: str = COMMIT,
    cert: bytes | None = None,
) -> dict:
    statement = {
        "_type": "https://in-toto.io/Statement/v1",
        "subject": [{"name": digest.split("@")[0], "digest": {"sha256": digest.split(":")[-1]}}],
        "predicateType": "https://slsa.dev/provenance/v1",
        "predicate": {
            "buildDefinition": {
                "externalParameters": {"workflow": {"ref": ref, "repository": repo, "path": path}},
                "resolvedDependencies": [
                    {"uri": f"git+{repo}@{ref}", "digest": {"gitCommit": commit}}
                ],
            }
        },
    }
    payload = base64.b64encode(json.dumps(statement).encode()).decode()
    raw = base64.b64encode(_fake_cert(commit=commit) if cert is None else cert).decode()
    bundle = {
        "dsseEnvelope": {"payload": payload},
        "verificationMaterial": {"certificate": {"rawBytes": raw}},
    }
    return {"attestations": [{"bundle": bundle}]}


def test_the_image_s_provenance_must_name_the_release_workflow_on_main() -> None:
    repo = "Macrophage87/RouteMaker"
    assert cd_logic.provenance_ok(_attestations(), DIGEST, repo, COMMIT)
    assert not cd_logic.provenance_ok(_attestations(ref="refs/heads/other"), DIGEST, repo, COMMIT)
    assert not cd_logic.provenance_ok(
        _attestations(path=".github/workflows/x.yml"), DIGEST, repo, COMMIT
    )
    assert not cd_logic.provenance_ok(
        _attestations(repo="https://github.com/someone/fork"), DIGEST, repo, COMMIT
    )
    other = DIGEST[:-2] + "cd"
    assert not cd_logic.provenance_ok(_attestations(digest=other), DIGEST, repo, COMMIT)
    assert not cd_logic.provenance_ok({"attestations": [{"bundle": {}}]}, DIGEST, repo, COMMIT)
    assert not cd_logic.provenance_ok({}, DIGEST, repo, COMMIT)


def test_the_image_must_be_built_from_the_tag_s_commit() -> None:
    # Before: a genuine image from another commit passed. After: the statement's commit and the
    # signing certificate's source digest must both be the tag's commit.
    repo = "Macrophage87/RouteMaker"
    elsewhere = "d1" * 20
    assert not cd_logic.provenance_ok(_attestations(commit=elsewhere), DIGEST, repo, COMMIT)
    mixed = _attestations(cert=_fake_cert(commit=elsewhere))
    assert not cd_logic.provenance_ok(mixed, DIGEST, repo, COMMIT)


def test_the_signing_certificate_must_be_the_release_workflow_s() -> None:
    # Before: a statement claiming release.yml passed whoever signed it. After: the certificate's
    # build signer must be release.yml on main; another workflow cannot sign for it.
    repo = "Macrophage87/RouteMaker"
    other = SIGNER.replace("release.yml", "other.yml")
    assert not cd_logic.provenance_ok(
        _attestations(cert=_fake_cert(signer=other)), DIGEST, repo, COMMIT
    )
    no_cert = _attestations()
    del no_cert["attestations"][0]["bundle"]["verificationMaterial"]
    assert not cd_logic.provenance_ok(no_cert, DIGEST, repo, COMMIT)
    chain = _attestations()
    raw = chain["attestations"][0]["bundle"]["verificationMaterial"].pop("certificate")
    chain["attestations"][0]["bundle"]["verificationMaterial"]["x509CertificateChain"] = {
        "certificates": [raw]
    }
    assert cd_logic.provenance_ok(chain, DIGEST, repo, COMMIT)
    assert cd_logic.cert_extensions(b"\x30\xff garbage") == {}


def _workflow_release(beta: Beta, files: dict[str, str]) -> str:
    sha = commit(beta.origin, files)
    git(beta.origin, "tag", "-a", "v0.2.0", "-m", f"Release v0.2.0\n\napi-image: {DIGEST}")
    beta.sha = sha
    beta.green()
    return sha


def test_a_workflow_tag_pulls_its_image_and_deploys_a_dockerfile_change(beta: Beta) -> None:
    sha = _workflow_release(beta, {"docker/requirements.txt": "django==9\n"})
    attest = beta.tmp / "attest.json"
    attest.write_text(json.dumps(_attestations(commit=sha)))
    done = beta.agent("run", STUB_RUNNING="postgis", STUB_ATTEST=str(attest))
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    calls = beta.calls()
    assert f"docker pull {DIGEST}" in calls
    assert f"docker tag {DIGEST} {API}:{sha[:12]}" in calls
    assert "docker build -f" not in calls
    # Never removed by digest: on the beta that deleted the image the tag had just named.
    assert f"docker image rm {DIGEST}" not in calls
    _order(calls, "/attestations/sha256:", "docker pull", "up -d api worker", "smoke --local")


def test_an_image_without_the_workflow_s_provenance_is_held_and_never_pulled(beta: Beta) -> None:
    _workflow_release(beta, {"docker/requirements.txt": "django==9\n"})
    attest = beta.tmp / "attest.json"
    attest.write_text(json.dumps(_attestations(ref="refs/heads/someone")))
    done = beta.agent("run", STUB_RUNNING="postgis", STUB_ATTEST=str(attest))
    assert "held: v0.2.0" in beta.status(), done.stdout
    assert "docker pull" not in beta.calls() and "up -d" not in beta.calls()
    beta.agent("retry", "v0.2.0")
    done = beta.agent("run", STUB_RUNNING="postgis", STUB_ATTEST_CODE="404")
    assert "held: v0.2.0" in beta.status() and "docker pull" not in beta.calls()


def test_a_pull_that_fails_waits_and_touches_nothing(beta: Beta) -> None:
    sha = _workflow_release(beta, {"src/core/a.py": "x = 2\n"})
    attest = beta.tmp / "attest.json"
    attest.write_text(json.dumps(_attestations(commit=sha)))
    done = beta.agent("run", STUB_RUNNING="postgis", STUB_PULL_RC="1", STUB_ATTEST=str(attest))
    assert done.returncode == 0, done.stdout
    assert "waiting" in beta.status() and "could not check or pull" in beta.status()
    calls = beta.calls()
    assert "up -d" not in calls and "docker build -f" not in calls and beta.head() == beta.v1


# --- the front end the release workflow built (the owner, 2026-12-25: less downtime) ---

FRONT = "ghcr.io/macrophage87/routemaker-api@sha256:" + "fe" * 32


def test_the_tag_s_front_end_lines_are_read_exactly() -> None:
    lines = f"frontend-image: {FRONT}\nfrontend-report-url: none\n"
    message = f"Release v0.2.0\n\napi-image: {DIGEST}\n{lines}"
    assert cd_logic.tag_frontend(message) == (FRONT, "none")
    link = lines.replace("none", "https://example.org/r")
    assert cd_logic.tag_frontend(link) == (FRONT, "https://example.org/r")
    assert cd_logic.tag_frontend("Release v0.2.0\n") is None
    assert cd_logic.tag_frontend(f"frontend-image: {FRONT}\n") is None  # no link line
    assert cd_logic.tag_frontend(lines + lines) is None
    assert cd_logic.tag_frontend(lines.replace("none", "http://example.org")) is None
    assert cd_logic.tag_frontend(lines.replace("macrophage87", "someone")) is None


def test_an_agent_from_before_the_front_end_lines_reads_the_tag_as_before() -> None:
    """v0.50.0's own patterns, copied: the installed agent deploys the first tag that has them."""
    message = (
        f"Release v0.51.0\n\napi-image: {DIGEST}\nfrontend-image: {FRONT}\n"
        "frontend-report-url: none\n\nship: code-first\n\nMade by the release workflow\n"
    )
    old_image = r"(?m)^api-image: (ghcr\.io/macrophage87/routemaker-api@sha256:[0-9a-f]{64})\s*$"
    assert re.findall(old_image, message) == [DIGEST]
    assert re.search(r"(?m)^ship: code-first\s*$", message)


def _front_release(
    beta: Beta,
    link: str = "none",
    record: dict[str, str] | None = None,
    files: dict[str, str] | None = None,
    front_commit: str | None = None,
) -> dict[str, str]:
    """v0.2.0 as the release workflow tags it, with its front end's image; the stubs' settings."""
    sha = commit(beta.origin, {"frontend/src/x.ts": "export {}\n", **(files or {})})
    lines = f"api-image: {DIGEST}\nfrontend-image: {FRONT}\nfrontend-report-url: {link}"
    git(beta.origin, "tag", "-a", "v0.2.0", "-m", f"Release v0.2.0\n\n{lines}")
    beta.sha = sha
    beta.green()
    both = _attestations(commit=sha)["attestations"]
    both += _attestations(FRONT, commit=front_commit or sha)["attestations"]
    attest = beta.tmp / "attest.json"
    attest.write_text(json.dumps({"attestations": both}))
    built = beta.tmp / "image"
    (built / "assets").mkdir(parents=True)
    (built / "index.html").write_text("<html>built on GitHub</html>\n")
    (built / "assets" / "app-2.js").write_text("y\n")
    fields = {"url": "" if link == "none" else link, "git": sha, **(record or {})}
    (built / "beta-build.txt").write_text(
        f"VITE_BETA=1\nVITE_BETA_REPORT_URL={fields['url']}\ngit={fields['git']}\n"
    )
    return {
        "STUB_RUNNING": "postgis",
        "STUB_ATTEST": str(attest),
        "STUB_FRONTEND_FILES": str(built),
    }


def _page(beta: Beta) -> str:
    return (beta.data / "frontend" / "index.html").read_text()


def test_the_workflow_s_front_end_is_installed_with_nothing_built_here(beta: Beta) -> None:
    """No node image and no node_modules on the server: neither is needed."""
    env = _front_release(beta, files={"frontend/package-lock.json": '{"lockfileVersion": 3}\n'})
    done = beta.agent("run", **env)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    assert _page(beta) == "<html>built on GitHub</html>\n"
    assert (beta.data / "frontend" / "assets" / "app-2.js").exists()
    assert f"git={beta.sha}\n" in (beta.data / "frontend" / "beta-build.txt").read_text()
    calls = beta.calls()
    short = beta.sha[:12]
    _order(
        calls,
        f"/attestations/sha256:{'fe' * 32}",
        f"docker pull {FRONT}",
        f"docker tag {FRONT} {API}:frontend-{short}",
        "docker rm -f routemaker-frontend-unpack",
        "docker create --pull never --network none --name routemaker-frontend-unpack "
        f"{API}:frontend-{short}",
        "docker cp cid1:/frontend/.",
        "docker rm cid1",
        "up -d api worker",
    )
    assert "/repo/frontend" not in calls and "docker start" not in calls
    assert "node_modules" not in done.stdout


@pytest.mark.parametrize("why", ["another commit", "no attestation"])
def test_a_front_end_whose_provenance_fails_is_held_not_built_here(beta: Beta, why: str) -> None:
    beta.node_modules(b"{}\n")  # it could be built here, and must not be
    env = _front_release(beta, front_commit="d1" * 20)
    if why == "no attestation":
        api_only = _attestations(commit=beta.sha)
        Path(env["STUB_ATTEST"]).write_text(json.dumps(api_only))
    done = beta.agent("run", **env)
    assert "held: v0.2.0" in beta.status(), done.stdout
    calls = beta.calls()
    assert f"docker pull {FRONT}" not in calls
    assert "up -d" not in calls and "/repo/frontend" not in calls and beta.head() == beta.v1


def test_a_dry_run_pulls_no_front_end(beta: Beta) -> None:
    env = _front_release(beta)
    done = beta.agent("run", "--dry-run", **env)
    assert f"would check the provenance of {FRONT}" in done.stdout, done.stdout + done.stderr
    assert "docker pull" not in beta.calls()


def test_a_front_end_that_cannot_be_pulled_waits(beta: Beta) -> None:
    env = _front_release(beta)
    beta.log.write_text(f"docker tag x {API}:{beta.sha[:12]}\n")  # the api image is here already
    done = beta.agent("run", **env, STUB_PULL_RC="1")
    assert done.returncode == 0, done.stdout
    assert "waiting" in beta.status() and "could not check or pull the front end" in beta.status()
    assert "up -d" not in beta.calls() and beta.head() == beta.v1


@pytest.mark.parametrize(
    "link, recorded", [("none", "https://example.org/r"), ("https://example.org/r", "")]
)
def test_a_front_end_with_another_report_link_is_built_here(
    beta: Beta, link: str, recorded: str
) -> None:
    beta.node_modules(b"{}\n")
    env = _front_release(beta, link=link)
    (beta.cd / "report-url").write_text(recorded + "\n")
    done = beta.agent("run", **{**env, "STUB_HAS_IMAGES": "1"})
    assert "deployed: v0.2.0" in beta.status(), done.stdout + done.stderr
    assert "built with the report link" in done.stdout
    assert _page(beta) == "<html>new</html>\n"
    assert f"docker pull {FRONT}" not in beta.calls()


def test_a_front_end_with_the_recorded_report_link_is_taken(beta: Beta) -> None:
    env = _front_release(beta, link="https://example.org/r")
    (beta.cd / "report-url").write_text("https://example.org/r\n")
    done = beta.agent("run", **env)
    assert "deployed: v0.2.0" in beta.status(), done.stdout + done.stderr
    assert _page(beta) == "<html>built on GitHub</html>\n"


@pytest.mark.parametrize("wrong", [{"git": "e" * 40}, {"url": "https://example.org/other"}])
def test_an_image_with_another_build_record_fails_before_the_stack_is_touched(
    beta: Beta, wrong: dict[str, str]
) -> None:
    env = _front_release(beta, record=wrong)
    done = beta.agent("run", **env)
    assert done.returncode == 1
    assert "does not carry this release's build record" in done.stdout
    assert "failed: v0.2.0" in beta.status() and "was not touched" in beta.status()
    assert "up -d" not in beta.calls() and _page(beta) == "<html>old</html>\n"


@pytest.mark.parametrize("fault", ["link", "no page", "secret"])
def test_a_front_end_image_with_a_link_no_page_or_a_secret_is_refused(
    beta: Beta, fault: str
) -> None:
    env = _front_release(beta)
    built = Path(env["STUB_FRONTEND_FILES"])
    if fault == "link":
        (built / "assets" / "x").symlink_to("/etc/passwd")
    elif fault == "no page":
        (built / "index.html").unlink()
    else:
        with (beta.src / ".env").open("a") as dotenv:
            dotenv.write("DJANGO_SECRET_KEY=not-a-real-key-123\n")
        (built / "assets" / "app-2.js").write_text("not-a-real-key-123")
    done = beta.agent("run", **env)
    assert "failed: v0.2.0" in beta.status(), done.stdout
    said = {"link": "other than plain files", "no page": "no index.html", "secret": "refusing it"}
    assert said[fault] in done.stdout and "not-a-real-key-123" not in done.stdout
    assert "up -d" not in beta.calls() and _page(beta) == "<html>old</html>\n"


def test_ship_held_takes_the_workflow_s_front_end_too(beta: Beta) -> None:
    env = _front_release(beta, files={"lua/tags.lua": "-- new\n"})
    dry = beta.agent("ship-held", "v0.2.0", "--no-map", "--dry-run", **env)
    assert f"frontend_image={FRONT}" in dry.stdout, dry.stdout + dry.stderr
    assert "docker pull" not in beta.calls()
    done = beta.agent("ship-held", "v0.2.0", "--no-map", **env)
    assert done.returncode == 0, done.stdout + done.stderr
    assert _page(beta) == "<html>built on GitHub</html>\n"


def test_ship_held_refuses_a_front_end_without_provenance(beta: Beta) -> None:
    env = _front_release(beta, files={"lua/tags.lua": "-- new\n"}, front_commit="d1" * 20)
    done = beta.agent("ship-held", "v0.2.0", "--no-map", **env)
    assert done.returncode == 1 and "nothing was changed" in beta.status()
    assert "up -d" not in beta.calls() and not (beta.cd / "PAUSED").exists()


def _then_v3(beta: Beta, env: dict[str, str]) -> dict[str, str]:
    """v0.2.0 (the workflow's front end) deployed, then v0.3.0, whose front end is built here."""
    assert beta.agent("run", **env).returncode == 0, beta.status()
    beta.node_modules(b"{}\n")
    beta.release("v0.3.0", {"frontend/src/x.ts": "export const a = 1\n"})
    assert beta.agent("run", **{**env, "STUB_HAS_IMAGES": "1"}).returncode == 0, beta.status()
    assert _page(beta) == "<html>new</html>\n"
    shutil.rmtree(beta.cd / "node_modules")
    return env


def test_rollback_takes_the_previous_release_s_front_end_from_its_kept_image(beta: Beta) -> None:
    env = _then_v3(beta, _front_release(beta))
    pulls = beta.calls().count(f"docker pull {FRONT}")
    done = beta.agent("rollback", **env, STUB_PULL_RC="1", STUB_ATTEST_CODE="500")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status()
    assert _page(beta) == "<html>built on GitHub</html>\n"
    assert beta.calls().count(f"docker pull {FRONT}") == pulls == 1


def test_rollback_builds_here_when_github_is_silent_but_not_on_bad_provenance(beta: Beta) -> None:
    env = _then_v3(beta, _front_release(beta))
    # the kept image is gone from the host, the api's is not
    api_only = re.sub(rf"docker tag .*:frontend-{'[0-9a-f]' * 12}\n", "", beta.calls())
    beta.log.write_text(api_only)
    beta.agent("rollback", "--dry-run", **env)
    assert beta.calls().count("docker pull") == api_only.count("docker pull")
    bad = beta.agent("rollback", **env, STUB_ATTEST_CODE="404")
    assert bad.returncode == 1 and "no matching attestation" in beta.status()
    assert (beta.cd / "deployed-tag").read_text() == "v0.3.0\n"
    beta.node_modules(b"{}\n")
    # the node image is here for the build
    beta.log.write_text(
        api_only
        + "docker tag x docker.io/library/node@sha256:"
        + "363e1587494626837fa7f9a23bdb453d13b0ff3c67c705c2805cfc69c2d2fad7\n"
    )
    done = beta.agent("rollback", **env, STUB_ATTEST_CODE="500")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "could not be checked or pulled, so it is tested and built here" in done.stdout
    assert "deployed: v0.2.0" in beta.status() and _page(beta) == "<html>new</html>\n"


def test_a_hand_made_tag_still_holds_a_dockerfile_change(beta: Beta) -> None:
    beta.release("v0.2.0", {"docker/api.Dockerfile": "FROM x\n"})
    beta.agent("run", **UP)
    assert "held: v0.2.0" in beta.status()
    assert "docker pull" not in beta.calls()


def test_the_release_workflow_runs_on_the_merge_and_tags_only_after_its_checks() -> None:
    import yaml

    wf = yaml.safe_load((REPO / ".github" / "workflows" / "release.yml").read_text())
    assert wf["permissions"] == {}
    # PyYAML reads the bare key `on` as True
    triggers = wf.get("on", wf.get(True))
    assert triggers["push"] == {"branches": ["main"]} and "workflow_dispatch" in triggers
    jobs = wf["jobs"]
    # the jobs that publish run only for a release the check found, in the `release` environment,
    # and the tag can only follow them
    publishing = ("image", "frontend-image")
    assert jobs["image"]["if"] == jobs["frontend"]["if"] == "needs.check.outputs.version != ''"
    assert "frontend" in jobs["frontend-image"]["needs"]
    for name in publishing:
        assert jobs[name]["environment"] == "release"
        assert jobs[name]["permissions"] == {
            "contents": "read",
            "packages": "write",
            "id-token": "write",
            "attestations": "write",
        }
        steps = jobs[name]["steps"]
        attest = [st for st in steps if "attest-build-provenance" in st.get("uses", "")]
        assert len(attest) == 1
        # The push step logs out of ghcr.io, so the attestation must not try to push there
        # (v0.27.2's first run failed on it); the agent reads it from GitHub's attestations API.
        assert attest[0]["with"].get("push-to-registry") is False
        assert name in jobs["tag"]["needs"]
    # every file the front end's build made goes in, dotfiles included
    upload = [s for s in jobs["frontend"]["steps"] if "upload-artifact" in s.get("uses", "")]
    assert upload[0]["with"]["include-hidden-files"] is True
    # npm's packages run in the job that can publish nothing
    assert jobs["frontend"]["permissions"] == {"contents": "read"}
    runs = {
        n: " ".join(st.get("run", "") for st in job.get("steps", [])) for n, job in jobs.items()
    }
    assert [n for n, run in runs.items() if "npm ci" in run] == ["frontend"]
    assert jobs["tag"]["permissions"] == {"contents": "write"}
    for name, job in jobs.items():
        if name not in publishing:
            for scope in ("packages", "id-token", "attestations"):
                assert scope not in job.get("permissions", {}), (name, scope)
        if name != "tag":
            assert job["permissions"].get("contents") == "read", name
        for step in job.get("steps", []):  # a called workflow has none
            # pinned by commit, and no expression pasted into a script (inputs come in by env)
            if "uses" in step:
                assert re.search(r"@[0-9a-f]{40}$", step["uses"]), step["uses"]
            assert "${{" not in step.get("run", ""), (name, step.get("name"))
    # the tag line is the one the agent reads
    assert "api-image: %s" in jobs["tag"]["steps"][0]["run"]
    assert "ship: code-first" in jobs["tag"]["steps"][0]["run"]
    assert cd_logic.TAG_SHIP.pattern == r"(?m)^ship: code-first\s*$"
    assert cd_logic.TAG_IMAGE.pattern.startswith("(?m)^api-image: ")


# --- ship-held: a release that carries a map, by one command (area 09 item 2) ---

STUB_IMPORT = """#!/bin/sh
echo "import $*" >> "$STUB_LOG"
case "$*" in *--check-go*) exit "${STUB_GO_RC:-0}" ;; esac
# STUB_SWAP_SAYS: what receive-data.sh printed on the way
case "$*" in *--swap*) printf '%b' "${STUB_SWAP_SAYS:-}" >&2; exit "${STUB_SWAP_RC:-0}" ;; esac
exit "${STUB_IMPORT_RC:-0}"
"""
RUN = "s3://bucket/rebuild-checkpoints/transfer/cloud-20261112a"


def test_a_map_stop_is_a_map_reason_and_nginx_is_not() -> None:
    lua = _gate({"lua/tags.lua": ("a", "b")})
    assert lua["verdict"] == "stop" and lua["map_reasons"] == lua["reasons"]
    nginx = _gate({"deploy/beta/401.html": ("a", "b")})
    assert nginx["verdict"] == "stop" and nginx["map_reasons"] == []


def _map_release(beta: Beta, extra: dict[str, str] | None = None) -> str:
    sha = beta.release(
        "v0.2.0",
        {
            "lua/tags.lua": "-- new\n",
            "scripts/cloud/import-result.sh": STUB_IMPORT,
            **(extra or {}),
        },
    )
    (beta.origin / "scripts/cloud/import-result.sh").chmod(0o755)
    beta.agent("run", **UP)
    assert "held: v0.2.0" in beta.status()
    return sha


def test_ship_held_deploys_the_code_then_installs_and_swaps_the_map(beta: Beta) -> None:
    sha = _map_release(beta)
    dry = beta.agent("ship-held", "v0.2.0", "--map", RUN, "--dry-run", **UP)
    assert dry.returncode == 0, dry.stdout + dry.stderr
    assert (
        "needs a map: lua/tags.lua" in dry.stdout and "then install and swap the map" in dry.stdout
    )
    # the dry run reads only the owner's go (import-result.sh --check-go, the tag's copy)
    assert beta.head() == beta.v1 and "--swap" not in beta.calls()
    assert f"--check-go {RUN}" in beta.calls()
    nomap = beta.agent("ship-held", "v0.2.0", **UP)
    assert nomap.returncode == 1 and "give --map RUN_URL" in beta.status()
    beta.log.unlink()
    done = beta.agent("ship-held", "v0.2.0", "--map", RUN, "--allow-sha-mismatch", **UP)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status() and "with the map from" in beta.status()
    assert beta.head() == sha and (beta.cd / "deployed-tag").read_text() == "v0.2.0\n"
    calls = beta.calls()
    _order(
        calls,
        "up -d api worker",
        "smoke --local",
        f"import --beta --state {beta.state} --allow-sha-mismatch {RUN}",
        f"import --beta --state {beta.state} --allow-sha-mismatch --swap {RUN}",
    )
    assert not (beta.cd / "hold" / "v0.2.0").exists() and not (beta.cd / "PAUSED").exists()
    beta.agent("run", **UP)
    assert "up-to-date: v0.2.0" in beta.status()


@pytest.mark.parametrize("how", [("--no-map",), ("--map", RUN)])
def test_ship_held_reinstalls_the_agent_a_release_changed(beta: Beta, how) -> None:
    newer = (BETA / "cd_logic.py").read_text() + "\n# a newer agent\n"
    sha = _map_release(beta, {"scripts/beta/cd_logic.py": newer})
    assert (beta.cd / "bin" / "cd_logic.py").read_text() != newer
    # Reinstalled once the code is live, whatever the map's swap does after it.
    beta.agent("ship-held", "v0.2.0", *how, STUB_SWAP_RC="1", **UP)
    assert (beta.cd / "deployed-tag").read_text() == "v0.2.0\n"
    assert (beta.cd / "bin" / "cd_logic.py").read_text() == newer
    assert (beta.cd / "bin" / "FROM").read_text().strip() == sha


def test_ship_held_with_a_map_asks_for_sudo_before_anything_changes(beta: Beta) -> None:
    _map_release(beta)
    beta.log.unlink()
    refused = beta.agent("ship-held", "v0.2.0", "--map", RUN, STUB_SUDO_RC="1", **UP)
    assert refused.returncode == 2 and "nothing has changed" in refused.stderr
    assert beta.calls() == "sudo -v\n" and beta.head() == beta.v1
    done = beta.agent("ship-held", "v0.2.0", "--map", RUN, "--allow-sha-mismatch", **UP)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "asking for it now, once" in done.stdout
    _order(beta.calls(), "sudo -v\n", "up -d api worker", "--swap")


def test_ship_held_keeps_a_pause_it_did_not_make(beta: Beta) -> None:
    _map_release(beta)
    beta.agent("pause", "by hand")
    done = beta.agent("ship-held", "v0.2.0", "--no-map", **UP)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "import" not in beta.calls() and (beta.cd / "PAUSED").exists()


def test_a_failed_map_swap_leaves_the_code_live_and_the_agent_paused(beta: Beta) -> None:
    _map_release(beta)
    said = "receive-data: the swap is committed: the beta now serves the new live\\n"
    done = beta.agent(
        "ship-held", "v0.2.0", "--map", RUN, **UP, STUB_SWAP_RC="1", STUB_SWAP_SAYS=said
    )
    assert done.returncode == 1
    assert "the map swap failed" in beta.status()
    assert "way back to the old map: auto-release.sh rollback-map" in beta.status()
    assert (beta.cd / "deployed-tag").read_text() == "v0.2.0\n"
    assert (beta.cd / "PAUSED").exists()


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("receive-data: not enough room\\nimport-result: staging failed\\n", "Nothing was swapped"),
        # its own advice quotes the words: only receive-data.sh's line counts
        ('import-result: If it said \\"the swap is committed\\" above\\n', "Nothing was swapped"),
        ("receive-data: tiles: standard current -> b3\\n", "The new graphs are installed"),
    ],
)
def test_a_swap_that_was_never_committed_is_not_answered_with_rollback_map(
    beta: Beta, said: str, expected: str
) -> None:
    _map_release(beta)
    beta.agent("ship-held", "v0.2.0", "--map", RUN, **UP, STUB_SWAP_RC="2", STUB_SWAP_SAYS=said)
    assert expected in beta.status() and "Do NOT run rollback-map" in beta.status()
    assert "The way back to the old map: auto-release.sh rollback-map" not in beta.status()


def test_ship_held_reinstalls_the_agent_before_the_map(beta: Beta) -> None:
    newer = (BETA / "receive-data.sh").read_text() + "\n# a newer agent\n"
    sha = _map_release(beta, {"scripts/beta/receive-data.sh": newer})
    beta.agent("ship-held", "v0.2.0", "--map", RUN, **UP, STUB_SWAP_RC="1")
    # though the map failed: the way back from here is the new agent's
    assert (beta.cd / "bin" / "receive-data.sh").read_text() == newer
    assert (beta.cd / "bin" / "FROM").read_text().strip() == sha


def test_a_trail_router_left_unstarted_is_not_called_a_failed_swap(beta: Beta) -> None:
    # import-result.sh exits 3 when the map is in but a trail router did not start: rolling
    # the map back would undo a good map (2026-11-21).
    _map_release(beta)
    done = beta.agent("ship-held", "v0.2.0", "--map", RUN, **UP, STUB_SWAP_RC="3")
    assert done.returncode == 1
    assert "a trail router did not start" in beta.status()
    assert "rollback-map" not in beta.status() and "Do not roll the map back" in beta.status()
    assert (beta.cd / "PAUSED").exists()


def test_ship_held_without_the_owners_go_changes_nothing(beta: Beta) -> None:
    # Box straight to beta (2026-12-21): the go is checked before the code ships.
    _map_release(beta)
    done = beta.agent("ship-held", "v0.2.0", "--map", RUN, **UP, STUB_GO_RC="2")
    assert done.returncode == 1 and "the map was refused" in beta.status()
    assert beta.head() == beta.v1 and "--swap" not in beta.calls()
    assert not (beta.cd / "PAUSED").exists()


def test_ship_held_passes_accept_later_overrides_to_the_go_and_the_swap(beta: Beta) -> None:
    _map_release(beta)
    done = beta.agent("ship-held", "v0.2.0", "--map", RUN, "--accept-later-overrides", **UP)
    assert done.returncode == 0, done.stdout + done.stderr
    calls = beta.calls()
    assert f"--check-go --accept-later-overrides {RUN}" in calls
    assert f"--accept-later-overrides --swap {RUN}" in calls


CODE = ("--go", "0123456789ab", "--accept-later-overrides")


def test_ship_held_passes_the_code_to_the_go_and_the_swap(beta: Beta) -> None:
    _map_release(beta)
    done = beta.agent("ship-held", "v0.2.0", "--map", RUN, *CODE, "--allow-older-map", **UP)
    assert done.returncode == 0, done.stdout + done.stderr
    calls, opts = beta.calls(), " ".join((*CODE, "--allow-older-map"))
    assert f"--check-go {opts} {RUN}" in calls and f"{opts} --swap {RUN}" in calls


def test_ship_held_refuses_a_malformed_code_before_anything(beta: Beta) -> None:
    _map_release(beta)
    beta.log.unlink()
    for code in ("", "0123", "0123456789xy"):
        done = beta.agent("ship-held", "v0.2.0", "--map", RUN, "--go", code, **UP)
        assert done.returncode == 2 and "12-character approval code" in done.stderr
    done = beta.agent("ship-held", "v0.2.0", "--no-map", *CODE, **UP)
    assert done.returncode == 2 and "--go goes with --map" in done.stderr
    done = beta.agent("ship-held", "v0.2.0", "--no-map", "--allow-older-map", **UP)
    assert done.returncode == 2 and "--allow-older-map goes with --map" in done.stderr
    assert not beta.log.exists() and beta.head() == beta.v1


def test_ship_held_keeps_the_code_in_every_line_to_run_again(beta: Beta) -> None:
    _map_release(beta, {"deploy/beta/401.html": "<p>x</p>\n"})
    args = ("ship-held", "v0.2.0", "--map", RUN, *CODE, "--allow-older-map", "--junction-ratings")
    opts = " ".join((*CODE, "--allow-older-map"))
    first = beta.agent(*args, **UP)
    assert first.returncode == 1
    assert (
        f"run: auto-release.sh ship-held v0.2.0 --map {RUN} {opts} --junction-ratings --accept"
        in first.stdout
    )
    beta.agent(*args, "--allow-sha-mismatch", "--accept", **UP, STUB_SWAP_RC="2")
    assert (
        f"--beta --allow-sha-mismatch {RUN}, then " in beta.status()
        and f"--beta --allow-sha-mismatch {opts} --junction-ratings --swap {RUN}." in beta.status()
    )


def test_a_map_that_did_not_download_names_the_code_for_the_next_try(beta: Beta) -> None:
    _map_release(beta)
    beta.agent("ship-held", "v0.2.0", "--map", RUN, *CODE, **UP, STUB_IMPORT_RC="1")
    assert f"--beta {RUN}, then " in beta.status()
    assert f"--beta {' '.join(CODE)} --swap {RUN}, and" in beta.status()


def test_a_map_that_does_not_download_never_reaches_the_swap(beta: Beta) -> None:
    _map_release(beta)
    done = beta.agent("ship-held", "v0.2.0", "--map", RUN, **UP, STUB_IMPORT_RC="1")
    assert done.returncode == 1
    assert "the map did not download or verify" in beta.status()
    assert "--swap" not in beta.calls()
    assert (beta.cd / "deployed-tag").read_text() == "v0.2.0\n"
    assert (beta.cd / "PAUSED").exists()


def _until(what, seconds: float = 60) -> None:
    deadline = time.time() + seconds
    while not what():
        assert time.time() < deadline, "timed out"
        time.sleep(0.1)


def test_ship_held_at_a_terminal_finishes_after_the_terminal_goes(beta: Beta) -> None:
    # v0.42.0, 2026-12-15: the owner's SSH connection dropped mid-snapshot and the site stayed down.
    sha = _map_release(beta, MIG)
    master, slave = os.openpty()
    env = beta.env(RM_CD_DETACH="setsid", STUB_SLEEP_AT_MIGRATE="3", STUB_PENDING="1", **UP)
    view = subprocess.Popen(
        ["bash", str(AGENT), "ship-held", "v0.2.0", "--no-map"],
        stdin=slave,
        stdout=slave,
        stderr=slave,
        env=env,
        start_new_session=True,
    )
    os.close(slave)
    seen = b""
    try:
        _until(lambda: "migrate --noinput" in beta.calls())
        while b"run log:" not in seen:  # the view shows the pass as it goes
            seen += os.read(master, 65536)
        view.send_signal(signal.SIGHUP)  # the connection drops: only the view goes
        view.wait(10)
    finally:
        view.kill()
        os.close(master)
    assert b"runs on the server by itself" in seen and b"run log:" in seen, seen
    _until(lambda: list(beta.cd.glob("runs/*-ship-held.out.rc")))
    assert "deployed: v0.2.0" in beta.status()
    assert beta.head() == sha and not (beta.cd / "in-progress").exists()
    out = next(beta.cd.glob("runs/*-ship-held.out")).read_text()
    assert "result: deployed: v0.2.0" in out
    _order(beta.calls(), "stop api worker", "migrate --noinput", "up -d api worker", "smoke")


# systemd's own reading of a unit's command line: `$$` is `$`, `${NAME}` its value.
STUB_SYSTEMD_RUN = """#!PYTHON
import os, re, subprocess, sys
args = sys.argv[1:]
env = dict(os.environ)
out = subprocess.DEVNULL
while args[0].startswith("-"):
    option = args.pop(0)
    if option == "-p":
        name, _, value = args.pop(0).partition("=")
        if name == "StandardOutput":
            out = open(value.removeprefix("append:"), "a")
    if option.startswith("--setenv="):
        name, _, value = option[len("--setenv="):].partition("=")
        env[name] = value
def read(word):
    return re.sub(
        r"\\$(?:\\$|\\{(\\w+)\\})", lambda m: env.get(m[1], "") if m[1] else "$", word
    )
subprocess.Popen(
    [read(a) for a in args], env=env, start_new_session=True,
    stdin=subprocess.DEVNULL, stdout=out, stderr=out,
)
"""


def _user_manager(beta: Beta) -> None:
    stubs = {
        "systemd-run": STUB_SYSTEMD_RUN.replace("PYTHON", sys.executable),
        "systemctl": "#!/bin/sh\nexit 0\n",
        "loginctl": "#!/bin/sh\necho yes\n",
    }
    for name, text in stubs.items():
        (beta.bin / name).write_text(text)
        (beta.bin / name).chmod(0o755)


def test_the_view_follows_a_pass_systemd_runs_to_its_end(beta: Beta) -> None:
    # v0.52.0: systemd made the wrapper's `$$` a `$`, so the pid file held "$" and the view said
    # "FAILED: the pass ended without a result" while the pass went on.
    _map_release(beta, MIG)
    _user_manager(beta)
    master, slave = os.openpty()
    view = subprocess.Popen(
        ["bash", str(AGENT), "ship-held", "v0.2.0", "--no-map"],
        stdin=slave,
        stdout=slave,
        stderr=slave,
        env=beta.env(STUB_SLEEP_AT_MIGRATE="3", STUB_PENDING="1", **UP),
        start_new_session=True,
    )
    os.close(slave)
    seen = b""
    with contextlib.suppress(OSError):  # the terminal's end, once the view has gone
        while chunk := os.read(master, 65536):
            seen += chunk
    os.close(master)
    assert view.wait(30) == 0, seen
    assert b"without a result" not in seen and b"result: deployed: v0.2.0" in seen, seen


def test_ship_held_with_a_map_rolls_back_when_its_terminal_closes(beta: Beta) -> None:
    # It stays in the terminal (the swap's sudo is asked there), so a HUP rolls the code back now.
    _map_release(beta, MIG)
    run = {**UP, "STUB_PENDING": "1", "STUB_KILL_AT_MIGRATE": "HUP"}
    done = beta.agent("ship-held", "v0.2.0", "--map", RUN, session=True, **run)
    assert done.returncode == 129, done.stdout + done.stderr
    assert "rolled-back" in beta.status() and "stopped mid-deploy" in beta.status()
    assert beta.head() == beta.v1 and not (beta.cd / "in-progress").exists()
    assert (beta.cd / "deployed-tag").read_text() == "v0.1.0\n"
    _order(beta.calls(), "migrate --noinput", "pg_restore", "up -d api worker")
    assert "import --beta --state" not in beta.calls()


def test_ship_held_code_that_fails_rolls_back_and_installs_no_map(beta: Beta) -> None:
    _map_release(beta, {"scripts/beta/smoke-test.sh": STUB_SMOKE_FAILS})
    beta.log.unlink()
    done = beta.agent("ship-held", "v0.2.0", "--map", RUN, **UP)
    assert done.returncode == 1
    assert "rolled-back" in beta.status() and "no map was installed" in beta.status()
    assert "import --beta --state" not in beta.calls()
    assert beta.head() == beta.v1 and (beta.cd / "deployed-tag").read_text() == "v0.1.0\n"
    assert (beta.cd / "PAUSED").exists() and not (beta.cd / "BROKEN").exists()


def test_ship_held_whose_rollback_fails_is_broken(beta: Beta) -> None:
    _map_release(beta, {"scripts/beta/smoke-test.sh": STUB_SMOKE_FAILS})
    done = beta.agent("ship-held", "v0.2.0", "--map", RUN, **UP, STUB_GATE_FAIL=beta.v1[:12])
    assert done.returncode == 1
    assert "broken" in beta.status() and (beta.cd / "BROKEN").exists()
    assert "import --beta --state" not in beta.calls()
    # and nothing else runs until the owner has looked
    again = beta.agent("ship-held", "v0.2.0", "--map", RUN, **UP)
    assert again.returncode == 1 and "a rollback failed earlier" in beta.status()


def test_ship_held_whose_build_fails_leaves_the_old_release_untouched(beta: Beta) -> None:
    _map_release(beta)
    beta.log.unlink()
    done = beta.agent("ship-held", "v0.2.0", "--no-map", STUB_RUNNING="postgis", STUB_BUILD_RC="1")
    assert done.returncode == 1
    assert "could not be exported or built" in beta.status()
    assert "up -d" not in beta.calls() and "stop api" not in beta.calls()
    assert beta.head() == beta.v1 and (beta.cd / "deployed-tag").read_text() == "v0.1.0\n"
    assert (beta.cd / "PAUSED").exists()


def test_ship_held_refuses_a_tag_whose_ci_is_not_green(beta: Beta) -> None:
    _map_release(beta)
    beta.green(conclusion="failure")
    beta.log.unlink()
    done = beta.agent("ship-held", "v0.2.0", "--no-map", **UP)
    assert done.returncode == 1 and "not green" in beta.status()
    assert "up -d" not in beta.calls() and not (beta.cd / "PAUSED").exists()


def test_ship_held_refuses_a_tag_off_main(beta: Beta) -> None:
    git(beta.origin, "checkout", "-q", "-b", "side")
    beta.release("v0.2.0", {"lua/tags.lua": "-- new\n"})
    git(beta.origin, "checkout", "-q", "main")
    beta.agent("run", **UP)
    beta.log.unlink(missing_ok=True)
    done = beta.agent("ship-held", "v0.2.0", "--no-map", **UP)
    assert done.returncode == 1 and "is not on main" in beta.status()
    assert "up -d" not in beta.calls() and not (beta.cd / "PAUSED").exists()


def test_ship_held_lists_an_nginx_step_and_changes_nothing_until_accepted(beta: Beta) -> None:
    beta.release("v0.2.0", {"deploy/beta/401.html": "<p>x</p>\n"})
    beta.agent("run", **UP)
    assert "auto-release.sh ship-held v0.2.0" in beta.status()  # the hold names the one line
    beta.log.unlink()
    done = beta.agent("ship-held", "v0.2.0", "--no-map", **UP)
    assert done.returncode == 1 and "owner step: deploy/beta/401.html" in done.stdout
    assert "run: auto-release.sh ship-held v0.2.0 --no-map --accept" in done.stdout
    assert "up -d" not in beta.calls() and beta.head() == beta.v1
    assert not (beta.cd / "PAUSED").exists()


def test_ship_held_accept_ships_an_nginx_page_through_the_agent_s_deploy(beta: Beta) -> None:
    sha = beta.release("v0.2.0", {"deploy/beta/401.html": "<p>x</p>\n"})
    beta.agent("run", **UP)
    done = beta.agent("ship-held", "v0.2.0", "--accept", **UP)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status() and beta.head() == sha
    # the 401 page is read from the checkout: no sudo line for it
    assert "nginx -s reload" not in done.stdout
    assert not (beta.cd / "hold" / "v0.2.0").exists() and not (beta.cd / "PAUSED").exists()


def test_ship_held_accept_prints_the_nginx_site_s_sudo_line_when_its_template_changed(
    beta: Beta,
) -> None:
    beta.release("v0.2.0", {"deploy/beta/nginx-routemaker.conf.template": "server {}\n"})
    beta.agent("run", **UP)
    first = beta.agent("ship-held", "v0.2.0", **UP)
    assert first.returncode == 1 and "after it, with sudo, the nginx site" in first.stdout
    done = beta.agent("ship-held", "v0.2.0", "--accept", **UP)
    assert done.returncode == 0, done.stdout + done.stderr
    _order(
        done.stdout, "code is live and recorded", "last step, with sudo (the nginx site changed)"
    )
    assert "sudo nginx -t && sudo nginx -s reload" in done.stdout


def test_ship_held_accept_still_refuses_a_compose_image_line(beta: Beta) -> None:
    result = _gate(
        {"compose.yaml": ("a", "b")},
        "+    image: docker.io/postgis/postgis:17\n",
    )
    assert result["verdict"] == "stop" and result["accept_reasons"] == []
    data = _gate({"compose.yaml": ("a", "b")}, "+      - ${DATA_ROOT}/new:/data/new\n")
    assert data["accept_reasons"] == data["reasons"] and data["data_root"] is True


def test_the_gate_marks_which_stops_accept_takes() -> None:
    nginx = _gate({"deploy/beta/nginx-routemaker.conf.template": ("a", "b")})
    assert nginx["accept_reasons"] == nginx["reasons"] and nginx["nginx_template"] is True
    page = _gate({"deploy/beta/502.html": ("a", "b")})
    assert page["accept_reasons"] == page["reasons"] and page["nginx_template"] is False
    lua = _gate({"lua/tags.lua": ("a", "b")})
    assert lua["accept_reasons"] == [] and lua["map_reasons"] == lua["reasons"]
    odd = _gate({"src/a b.py": ("a", "b")})
    assert odd["verdict"] == "stop" and odd["accept_reasons"] == []


def test_a_tag_says_code_first_only_with_the_workflow_s_line() -> None:
    assert cd_logic.tag_ship("Release v0.2.0\n\napi-image: x\n\nship: code-first\n") == "code-first"
    assert cd_logic.tag_ship("Release v0.2.0\n") is None
    assert cd_logic.tag_ship("ship: code-first please\n") is None


def _code_first_release(beta: Beta, files: dict[str, str]) -> str:
    sha = commit(beta.origin, files)
    git(beta.origin, "tag", "-a", "v0.2.0", "-m", "Release v0.2.0\n\nship: code-first")
    beta.sha = sha
    beta.green()
    return sha


def test_a_code_first_tag_held_only_for_its_map_ships_its_code_by_itself(beta: Beta) -> None:
    sha = _code_first_release(beta, {"lua/tags.lua": "-- new\n"})
    done = beta.agent("run", **UP)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "deployed: v0.2.0" in beta.status() and beta.head() == sha
    assert (
        "the tag says code first" in done.stdout
        and "needs a map later: lua/tags.lua" in done.stdout
    )


def test_a_code_first_tag_that_also_needs_nginx_is_still_held(beta: Beta) -> None:
    _code_first_release(beta, {"lua/tags.lua": "-- new\n", "deploy/beta/401.html": "<p>x</p>\n"})
    beta.agent("run", **UP)
    assert "held: v0.2.0" in beta.status() and beta.head() == beta.v1


def test_a_code_first_tag_still_holds_a_live_table_layout_change(beta: Beta) -> None:
    # api code may expect the new map's tables: only the graph builders ship code first
    _code_first_release(beta, {"src/pipeline/schema.py": "X = 2\n"})
    beta.agent("run", **UP)
    assert "held: v0.2.0" in beta.status() and beta.head() == beta.v1


def test_a_code_first_tag_never_ships_a_migration_that_reads_the_map_tables(beta: Beta) -> None:
    _code_first_release(
        beta, {"lua/tags.lua": "-- new\n", "src/core/migrations/0002_live.py": "# LIVE_SCHEMA\n"}
    )
    beta.agent("run", **UP)
    assert "held: v0.2.0" in beta.status() and beta.head() == beta.v1


def test_rollback_map_that_fails_part_way_marks_broken_with_what_moved(beta: Beta) -> None:
    std = _two_builds(beta)  # "standard" sorts after "mtb", so mtb moves first
    odd = beta.data / "tiles" / "mtb"
    for build in ("b1", "b@0"):
        (odd / build).mkdir(parents=True)
        (odd / build / "tiles.tar").write_text(build)
    (odd / "current").symlink_to("b1")
    (odd / "previous").symlink_to("b@0")  # a name the move refuses
    done = beta.agent("rollback-map", **UP)
    assert done.returncode == 1
    assert "stopped part-way" in beta.status() and (beta.cd / "BROKEN").exists()
    assert (std / "current").readlink() == Path("b2")  # nothing after the failure moved
    assert "restart valhalla" not in beta.calls()


def test_ship_held_refuses_a_migration_that_reads_the_map_tables(beta: Beta) -> None:
    beta.release(
        "v0.2.0",
        {
            "lua/tags.lua": "-- new\n",
            "src/core/migrations/0002_live.py": "# reads LIVE_SCHEMA\n",
        },
    )
    beta.agent("run", **UP)
    done = beta.agent("ship-held", "v0.2.0", "--map", RUN, **UP)
    assert done.returncode == 1 and "must run after the new map" in beta.status()
    assert "up -d" not in beta.calls() and not (beta.cd / "PAUSED").exists()


def test_riders_see_updating_from_the_stop_until_the_pass_ends(beta: Beta) -> None:
    """A release with a migration stops the api; riders see "Updating" until the pass ends."""
    _alert_stub(beta)
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n", **MIG})
    done = beta.agent("run", **DEPLOY, STUB_ALERTS=str(beta.tmp / "alerts.log"))
    assert done.returncode == 0, done.stdout + done.stderr
    sent = _alerts(beta)
    assert sent.index("status|updating|") < sent.index("status|done|")
    assert not (beta.cd / "rider-updating").exists()
    # an idle pass after it says nothing to riders
    (beta.tmp / "alerts.log").unlink()
    beta.agent("run", STUB_ALERTS=str(beta.tmp / "alerts.log"))
    assert not any(line.startswith("status|") for line in _alerts(beta))


def test_a_release_swapped_in_place_tells_riders_nothing(beta: Beta) -> None:
    _alert_stub(beta)
    beta.release("v0.2.0", {"src/core/a.py": "x = 2\n"})
    done = beta.agent("run", **DEPLOY, STUB_ALERTS=str(beta.tmp / "alerts.log"))
    assert done.returncode == 0, done.stdout + done.stderr
    assert not any(line.startswith("status|") for line in _alerts(beta))


def test_a_genuine_image_built_from_another_commit_is_held(beta: Beta) -> None:
    _workflow_release(beta, {"src/core/a.py": "x = 2\n"})
    attest = beta.tmp / "attest.json"
    attest.write_text(json.dumps(_attestations(commit=beta.v1)))  # built from the old release
    done = beta.agent("run", STUB_RUNNING="postgis", STUB_ATTEST=str(attest))
    assert "held: v0.2.0" in beta.status(), done.stdout
    assert "from this commit" in beta.status()
    assert "docker pull" not in beta.calls() and "up -d" not in beta.calls()


# --- a map release: its notes in the changelog, its data on GitHub (the owner, 2026-12-22) ---

MAP_BUILD = "20261218T135804Z"
STUB_DATA_RELEASE = """#!/bin/sh
echo "$@" >> "$STUB_DATA_RELEASE"
"""


def _map_live(beta: Beta, build: str = MAP_BUILD) -> None:
    (beta.data / "tiles" / "standard" / build).mkdir(parents=True, exist_ok=True)
    link = beta.data / "tiles" / "standard" / "current"
    if link.is_symlink():
        link.unlink()
    link.symlink_to(build)


def _map_notes_release(beta: Beta, notes: bool = True) -> dict[str, str]:
    """v0.2.0 deployed with the stub bot (and the map's notes); an older map already posted."""
    _alert_stub(beta)
    _changelog_channel(beta)
    (beta.state / "alerts").mkdir(exist_ok=True)
    (beta.state / "alerts" / "map-posted").write_text("20261130T173941Z\n")
    files = {
        "scripts/discord_reports.py": STUB_REPORTS,
        "scripts/beta/data-release.sh": STUB_DATA_RELEASE,
    }
    if notes:
        files[f"docs/releases/maps/{MAP_BUILD}.md"] = "- The map reaches Pittsburgh\n"
    beta.release("v0.2.0", files)
    env = {
        "STUB_REPORTS": str(beta.tmp / "reports.log"),
        "STUB_ALERTS": str(beta.tmp / "alerts.log"),
        "STUB_DATA_RELEASE": str(beta.tmp / "data-release.log"),
    }
    done = beta.agent("run", **DEPLOY, **env)
    assert done.returncode == 0, done.stdout + done.stderr
    return env


def _map_posts(beta: Beta) -> list[str]:
    return [line for line in _reports(beta) if " map-changelog " in line]


def test_the_first_pass_records_the_live_map_without_posting(beta: Beta) -> None:
    _changelog_channel(beta)
    _map_live(beta)
    beta.release("v0.2.0", {"scripts/discord_reports.py": STUB_REPORTS})
    done = beta.agent("run", **DEPLOY, STUB_REPORTS=str(beta.tmp / "reports.log"))
    assert done.returncode == 0, done.stdout + done.stderr
    assert (beta.state / "alerts" / "map-posted").read_text() == f"{MAP_BUILD}\n"
    assert _map_posts(beta) == []


def test_a_new_maps_notes_are_posted_once_dated_the_day_it_went_live(beta: Beta) -> None:
    env = _map_notes_release(beta)
    assert _map_posts(beta) == []  # no map change yet: the older map is served
    _map_live(beta)
    link = beta.data / "tiles" / "standard" / "current"
    os.utime(link, (1766253600, 1766253600), follow_symlinks=False)  # 2025-12-20 13:00 ET
    beta.agent("run", **env)
    notes = beta.src / "docs" / "releases" / "maps" / f"{MAP_BUILD}.md"
    assert _map_posts(beta) == [
        f"--dir {beta.state / 'discord'} map-changelog {MAP_BUILD} {notes} --live-date 2025-12-20"
    ]
    assert (beta.state / "alerts" / "map-posted").read_text().splitlines()[-1] == MAP_BUILD
    beta.agent("run", **env)
    assert len(_map_posts(beta)) == 1
    # No token: no data release, and the owner is told. Stored later, it goes out, with no
    # second post (map 20261225T141750Z: the post went first, and nothing said why).
    assert not (beta.tmp / "data-release.log").exists()
    assert any(
        a.startswith(f"send|data-release|no-token {MAP_BUILD}|") and "token" in a
        for a in _alerts(beta)
    )
    (beta.state / "github").mkdir()
    (beta.state / "github" / "data-release-token").write_text("github_pat_x\n")
    beta.agent("run", **env)
    assert _wait_for(beta.tmp / "data-release.log").startswith(f"{MAP_BUILD} ")
    (beta.state / "data-release" / "released").write_text(f"{MAP_BUILD} https://x/y\n")
    beta.agent("run", **env)
    assert len(_map_posts(beta)) == 1


def test_a_spot_fixed_copy_of_a_map_is_that_map(beta: Beta) -> None:
    env = _map_notes_release(beta)
    _map_live(beta, f"{MAP_BUILD}-1")  # manage.py spot_fix_routers
    beta.agent("run", **env)
    assert len(_map_posts(beta)) == 1 and f"map-changelog {MAP_BUILD} " in _map_posts(beta)[0]
    _map_live(beta, f"{MAP_BUILD}-2")
    beta.agent("run", **env)
    assert len(_map_posts(beta)) == 1


def test_a_map_without_its_notes_is_reported_not_posted(beta: Beta) -> None:
    env = _map_notes_release(beta, notes=False)
    _map_live(beta)
    beta.agent("run", **env)
    assert _map_posts(beta) == []
    assert any(line.startswith(f"send|map-notes|{MAP_BUILD}|") for line in _alerts(beta))


def _wait_for(path: Path) -> str:
    for _ in range(100):
        if path.exists() and path.read_text():
            return path.read_text()
        time.sleep(0.05)
    raise AssertionError(f"{path} never written")


def test_with_a_token_the_data_release_goes_first_and_the_post_links_it(beta: Beta) -> None:
    env = _map_notes_release(beta)
    (beta.state / "github").mkdir()
    (beta.state / "github" / "data-release-token").write_text("github_pat_x\n")
    _map_live(beta)
    beta.agent("run", **env)
    dr = beta.state / "data-release"
    started = _wait_for(beta.tmp / "data-release.log")
    assert started == f"{MAP_BUILD} {dr / 'notes.md'} v0.2.0\n"
    assert (dr / "notes.md").read_text() == "- The map reaches Pittsburgh\n"
    assert _map_posts(beta) == []  # the post waits for the data release
    url = "https://github.com/Macrophage87/RouteMaker/releases/tag/data-2026-12-18"
    (dr / "released").write_text(f"{MAP_BUILD} {url}\n")
    beta.agent("run", **env)
    (post,) = _map_posts(beta)
    assert post.endswith(f"--data {url}")
    assert (beta.tmp / "data-release.log").read_text() == started  # started once


def test_the_data_release_runs_in_a_unit_of_its_own(beta: Beta) -> None:
    # 2026-12-29: started inside the pass's unit, it was killed when the pass ended.
    env = _map_notes_release(beta)
    (beta.state / "github").mkdir()
    (beta.state / "github" / "data-release-token").write_text("github_pat_x\n")
    _map_live(beta)
    _user_manager(beta)
    (beta.bin / "setsid").write_text("#!/bin/sh\nexit 1\n")
    (beta.bin / "setsid").chmod(0o755)
    beta.agent("run", **env)
    dr = beta.state / "data-release"
    started = _wait_for(beta.tmp / "data-release.log")
    assert started == f"{MAP_BUILD} {dr / 'notes.md'} v0.2.0\n"


def test_a_failed_data_release_is_reported_and_tried_again_a_day_later(beta: Beta) -> None:
    env = _map_notes_release(beta)
    (beta.state / "github").mkdir()
    (beta.state / "github" / "data-release-token").write_text("github_pat_x\n")
    _map_live(beta)
    dr = beta.state / "data-release"
    dr.mkdir()
    (dr / "failed").write_text(f"{MAP_BUILD} {int(time.time()) - 3600}\n")
    beta.agent("run", **env)
    assert any(line.startswith(f"send|data-release|{MAP_BUILD}|") for line in _alerts(beta))
    time.sleep(0.3)
    assert not (beta.tmp / "data-release.log").exists()  # an hour ago: not yet
    (dr / "failed").write_text(f"{MAP_BUILD} {int(time.time()) - 90000}\n")
    beta.agent("run", **env)
    _wait_for(beta.tmp / "data-release.log")
    assert _map_posts(beta) == []


STUB_ZENODO = """import os, sys
with open(os.environ["STUB_ZENODO"], "a") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
"""


def test_each_new_data_release_gets_its_doi_and_older_ones_are_left_alone(beta: Beta) -> None:
    _alert_stub(beta)
    dr, z = beta.state / "data-release", beta.state / "zenodo"
    dr.mkdir()
    old, new = "20261227T015857Z https://x/old\n", "20270105T010203Z"
    (dr / "released").write_text(old)
    beta.release("v0.2.0", {"scripts/beta/zenodo_release.py": STUB_ZENODO})
    log = beta.tmp / "zenodo.log"
    env = {"STUB_ALERTS": str(beta.tmp / "alerts.log"), "STUB_ZENODO": str(log)}
    done = beta.agent("run", **DEPLOY, **env)
    assert done.returncode == 0, done.stdout + done.stderr
    assert not any("data-doi" in a for a in _alerts(beta) if a.startswith("send"))

    # A new one, and no token yet: the owner is told.
    (dr / "released").write_text(f"{old}{new} https://x/new\n")
    beta.agent("run", **env)
    assert any(a.startswith(f"send|data-doi|no-token {new}|") for a in _alerts(beta))
    assert not log.exists()

    z.mkdir()
    (z / "token").write_text("t\n")
    beta.agent("run", **env)
    assert _wait_for(log) == f"publish {new} https://x/new\n"

    # Failed an hour ago: told, and not tried yet. A day ago: tried again.
    log.unlink()
    (z / "failed").write_text(f"{new} {int(time.time()) - 3600}\n")
    beta.agent("run", **env)
    assert any(a.startswith(f"send|data-doi|{new}|") for a in _alerts(beta))
    time.sleep(0.3)
    assert not log.exists()
    (z / "failed").write_text(f"{new} {int(time.time()) - 90000}\n")
    beta.agent("run", **env)
    _wait_for(log)

    # Published: nothing more is started.
    log.unlink()
    (z / "published").write_text(f"{new} 100 10.5281/zenodo.100\n")
    beta.agent("run", **env)
    time.sleep(0.3)
    assert not log.exists()
    assert any(a.startswith("clear|data-doi|") for a in _alerts(beta))

    # An older map released after a rollback, and one the owner skips, are left alone.
    (z / "skip").write_text("20270110T010203Z\n")
    with (dr / "released").open("a") as f:
        f.write("20270101T010203Z https://x/older\n20270110T010203Z https://x/skipped\n")
    beta.agent("run", **env)
    time.sleep(0.3)
    assert not log.exists()


def test_the_first_pass_records_older_maps_and_posts_a_live_one_with_notes(beta: Beta) -> None:
    _alert_stub(beta)
    _changelog_channel(beta)
    (beta.data / "tiles" / "standard" / "20261130T173941Z").mkdir(parents=True)
    _map_live(beta)
    notes = {f"docs/releases/maps/{MAP_BUILD}.md": "- The map reaches Pittsburgh\n"}
    beta.release("v0.2.0", {"scripts/discord_reports.py": STUB_REPORTS, **notes})
    env = {"STUB_REPORTS": str(beta.tmp / "reports.log"), "STUB_ALERTS": str(beta.tmp / "a.log")}
    done = beta.agent("run", **DEPLOY, **env)
    assert done.returncode == 0, done.stdout + done.stderr
    posted = (beta.state / "alerts" / "map-posted").read_text().splitlines()
    assert posted == ["20261130T173941Z", MAP_BUILD]
    assert len(_map_posts(beta)) == 1
    # A rollback to the older map: posted already, so no alert about its notes.
    _map_live(beta, "20261130T173941Z")
    beta.agent("run", **env)
    assert len(_map_posts(beta)) == 1 and not any("map-notes" in a for a in _alerts(beta))


def test_ship_held_switches_the_junction_ratings_only_when_asked(beta: Beta) -> None:
    _map_release(beta)
    alone = beta.agent("ship-held", "v0.2.0", "--no-map", "--junction-ratings", **UP)
    assert alone.returncode != 0 and "--junction-ratings goes with --map" in alone.stderr
    args = ("ship-held", "v0.2.0", "--map", RUN, "--junction-ratings")
    dry = beta.agent(*args, "--dry-run", **UP)
    assert dry.returncode == 0 and "with its junction ratings" in dry.stdout
    done = beta.agent(*args, **UP)
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"--junction-ratings --swap {RUN}" in beta.calls()
    assert "and its junction ratings" in beta.status()


def test_the_shared_graphs_file_makes_the_routers_again_and_holds_nothing():
    """It binds only DATA_ROOT/tiles, which is always there; BETA_SHARED_GRAPHS=1 turns it on."""
    result = _gate({"compose.beta.shared-graphs.yaml": (None, "source: ${DATA_ROOT}/tiles\n")})
    assert result["compose_changed"] is True
    assert result["reasons"] == []
