"""The Release workflow (.github/workflows/release.yml) and the phone app's store build it starts
(.github/workflows/android.yml).

The check step's own script is run against a throwaway git origin with a stub `gh` that fails if
it is reached, so nothing here touches GitHub or the network.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
WORKFLOWS = REPO / ".github" / "workflows"


def _workflow(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text())


def _triggers(wf: dict) -> dict:
    # PyYAML reads the bare key `on` as True
    return wf.get("on", wf.get(True))


def test_the_release_starts_the_store_build_of_its_own_tag() -> None:
    """A tag made with a workflow's token starts no other workflow, so the Release workflow calls
    the store build itself, after the tag, with the tag it made."""
    jobs = _workflow("release.yml")["jobs"]
    android = jobs["android"]
    assert android["uses"] == "./.github/workflows/android.yml"
    assert "tag" in android["needs"] and "check" in android["needs"]
    assert android["with"] == {"tag": "${{ needs.check.outputs.version }}"}
    assert android["secrets"] == "inherit"
    assert android["permissions"] == {"contents": "read"}


def test_the_store_build_runs_for_a_tag_it_is_given_and_uploads_it() -> None:
    wf = _workflow("android.yml")
    on = _triggers(wf)
    # no tag-push trigger: it never fired for the workflow's own tags
    assert "push" not in on
    assert on["workflow_call"]["inputs"]["tag"]["required"] is True
    # by hand, a tag makes the same store build and upload (a release the call missed)
    assert on["workflow_dispatch"]["inputs"]["tag"]["required"] is False
    changes, apk = wf["jobs"]["changes"], wf["jobs"]["apk"]
    assert changes["if"] == "inputs.tag != ''"
    diff = next(st for st in changes["steps"] if st.get("id") == "diff")
    assert '"$prev" "$TAG" -- mobile/' in diff["run"]
    assert "needs.changes.outputs.app == 'true'" in apk["if"]
    assert apk["env"]["BUILD"].startswith("${{ inputs.tag != '' && 'release'")
    checkout = apk["steps"][0]
    assert "refs/tags/{0}" in checkout["with"]["ref"]
    upload = next(st for st in apk["steps"] if st.get("name", "").startswith("Upload to Play"))
    assert upload["if"] == "env.TAG != ''"
    assert "github.ref_name" not in upload["env"]["PLAY_NOTES"]


def _version_code_step() -> str:
    apk = _workflow("android.yml")["jobs"]["apk"]
    return next(st for st in apk["steps"] if st.get("name") == "Version code")["run"]


@pytest.mark.parametrize(
    "tag, code", [("v0.33.0", "33000"), ("v0.33.12", "33012"), ("v1.0.0", "1000000"), ("", "544")]
)
def test_a_tag_s_version_code_comes_from_its_version(tmp_path: Path, tag: str, code: str) -> None:
    """Called from the Release workflow, github.run_number is that workflow's (about 20), lower
    than every earlier store upload's code; the version is always higher and never repeats."""
    env_file = tmp_path / "env"
    subprocess.run(
        ["bash", "-c", _version_code_step()],
        env={**os.environ, "TAG": tag, "RUN_NUMBER": "544", "GITHUB_ENV": str(env_file)},
        check=True,
        capture_output=True,
    )
    assert env_file.read_text().strip() == f"ROUTEMAKER_VERSION_CODE={code}"


@pytest.mark.parametrize("tag", ["v0.1000.0", "v0.33.1000", "v1.2"])
def test_a_tag_whose_code_could_repeat_another_s_is_refused(tmp_path: Path, tag: str) -> None:
    """v0.1000.0 would be v1.0.0's code: a minor or patch number of 1000 or more is refused."""
    env_file = tmp_path / "env"
    done = subprocess.run(
        ["bash", "-c", _version_code_step()],
        env={**os.environ, "TAG": tag, "RUN_NUMBER": "544", "GITHUB_ENV": str(env_file)},
        capture_output=True,
        text=True,
    )
    assert done.returncode == 1
    assert not env_file.exists()


# --- the release check's version rules ---


def _git(cwd: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }
    done = subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True)
    return done.stdout.decode().strip()


@pytest.fixture
def origin(tmp_path: Path) -> dict:
    """A clone of a throwaway origin: v0.1.0, then a commit that bumps to 0.2.0 without
    docs/releases/v0.2.0.md (it carries only v0.3.0's notes)."""
    bare, work = tmp_path / "origin.git", tmp_path / "work"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(bare))
    _git(tmp_path, "clone", "-q", str(bare), str(work))
    (work / "pyproject.toml").write_text('[project]\nversion = "0.1.0"\n')
    _git(work, "add", ".")
    _git(work, "commit", "-q", "-m", "one")
    before = _git(work, "rev-parse", "HEAD")
    (work / "pyproject.toml").write_text('[project]\nversion = "0.2.0"\n')
    (work / "docs" / "releases").mkdir(parents=True)
    (work / "docs" / "releases" / "v0.3.0.md").write_text("notes\n")
    _git(work, "add", ".")
    _git(work, "commit", "-q", "-m", "two")
    _git(work, "push", "-q", "origin", "HEAD:main")
    stub = tmp_path / "bin"
    stub.mkdir()
    (stub / "gh").write_text("#!/bin/sh\necho 'gh reached' >&2\nexit 9\n")
    (stub / "gh").chmod(0o755)
    return {
        "work": work,
        "before": before,
        "commit": _git(work, "rev-parse", "HEAD"),
        "path": f"{stub}:{os.environ['PATH']}",
        "tmp": tmp_path,
    }


def _run_check(origin: dict, **env: str) -> subprocess.CompletedProcess:
    jobs = _workflow("release.yml")["jobs"]
    script = next(st for st in jobs["check"]["steps"] if st.get("id") == "check")["run"]
    out, summary = origin["tmp"] / "out", origin["tmp"] / "summary"
    full = {
        **os.environ,
        "PATH": origin["path"],
        "COMMIT": origin["commit"],
        "BEFORE": origin["before"],
        "REF": "refs/heads/main",
        "REPO": "o/r",
        "GITHUB_OUTPUT": str(out),
        "GITHUB_STEP_SUMMARY": str(summary),
        **env,
    }
    return subprocess.run(
        ["bash", "-c", script], cwd=origin["work"], env=full, capture_output=True, text=True
    )


def test_a_version_bump_without_its_notes_fails_instead_of_doing_nothing(origin: dict) -> None:
    done = _run_check(origin, EVENT="push")
    assert done.returncode == 1, done.stdout + done.stderr
    assert "docs/releases/v0.2.0.md is not in" in done.stdout


def test_a_push_that_keeps_the_version_is_still_no_release(origin: dict) -> None:
    done = _run_check(origin, EVENT="push", BEFORE=origin["commit"])
    assert done.returncode == 0, done.stdout + done.stderr
    assert "No release in this push" in (origin["tmp"] / "summary").read_text()


def test_a_by_hand_release_must_name_the_version_main_carries(origin: dict) -> None:
    done = _run_check(origin, EVENT="workflow_dispatch", VERSION="v0.3.0")
    assert done.returncode == 1
    assert "pyproject.toml says v0.2.0, not v0.3.0" in done.stdout
    assert "gh reached" not in done.stderr


# --- the tag the workflow writes, read back by the beta's agent ---


@pytest.mark.parametrize("link, first", [("none", "false"), ("https://example.org/r", "true")])
def test_the_tag_s_message_names_both_images_as_the_agent_reads_them(
    tmp_path: Path, link: str, first: str
) -> None:
    sys.path.insert(0, str(REPO / "scripts" / "beta"))
    import cd_logic

    stub = tmp_path / "bin"
    stub.mkdir()
    said = tmp_path / "message"
    (stub / "gh").write_text(
        '#!/bin/sh\nfor a in "$@"; do case "$a" in '
        'message=*) printf \'%s\' "${a#message=}" > "$SAID" ;; esac; done\necho abc\n'
    )
    (stub / "gh").chmod(0o755)
    image = "ghcr.io/macrophage87/routemaker-api@sha256:"
    env = {
        **os.environ,
        "PATH": f"{stub}:{os.environ['PATH']}",
        "SAID": str(said),
        "VERSION": "v0.51.0",
        "CODE_FIRST": first,
        "SHA": "a" * 40,
        "DIGEST": image + "ab" * 32,
        "FRONTEND": image + "fe" * 32,
        "REPORT_URL": link,
        "REPO": "o/r",
        "RUN_URL": "https://github.com/o/r/actions/runs/1",
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
    }
    script = _workflow("release.yml")["jobs"]["tag"]["steps"][0]["run"]
    subprocess.run(["bash", "-c", script], env=env, check=True, capture_output=True)
    message = said.read_text()
    assert cd_logic.tag_image(message) == env["DIGEST"]
    assert cd_logic.tag_frontend(message) == (env["FRONTEND"], link)
    assert (cd_logic.tag_ship(message) == "code-first") == (first == "true")
    bad = subprocess.run(["bash", "-c", script], env={**env, "FRONTEND": ""}, capture_output=True)
    assert bad.returncode == 1


def test_the_build_record_the_workflow_writes_is_the_one_the_agent_expects() -> None:
    build = next(
        st
        for st in _workflow("release.yml")["jobs"]["frontend"]["steps"]
        if st.get("id") == "build"
    )
    record = "printf 'VITE_BETA=1\\nVITE_BETA_REPORT_URL=%s\\ngit=%s\\n'"
    agent = (REPO / "scripts" / "beta" / "auto-release.sh").read_text()
    assert record in build["run"] and agent.count(record) == 1
