"""Merge a pull request into its release branch, after the checks CI would fail it on.

    python3 scripts/merge_pr.py 1901            # check, then squash-merge
    python3 scripts/merge_pr.py 1901 --check    # check only
    python3 scripts/merge_pr.py 1901 --merge-commit    # main merged back: keep its history

Run it on a clean checkout of the pull request's branch. No CI runs on a pull request into a
release branch (docs/RELEASING.md), so these run here: ruff, the help pages as committed, and,
when `frontend/` changed, the front end's lint, build and tests. It refuses a pull request that
leaves either question of the template blank, a release that is already tagged, and a branch
frozen for review unless the pull request is labelled `review-fix`.
"""

from __future__ import annotations

import argparse
import filecmp
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "repos/Macrophage87/RouteMaker"
QUESTIONS = ("What I tried, and what happened", "Where else this is used or described")
FROZEN = "in-review"  # on the release pull request
FIX = "review-fix"  # on a pull request that answers a reviewer
SHORTEST_ANSWER = 15  # characters; our default, unmeasured


def answer(body: str, heading: str) -> str:
    """The text under a `## heading`, without the template's comments."""
    text = re.sub(r"<!--.*?-->", "", body or "", flags=re.S)
    found = re.search(
        rf"^##\s+{re.escape(heading)}\s*$(.*?)(?=^##\s|\Z)", text, flags=re.M | re.S | re.I
    )
    return " ".join(found.group(1).split()) if found else ""


def refusals(pr: dict, release: dict | None, tags: list[str], head: str, dirty: bool) -> list[str]:
    """Why this pull request may not merge now, before any check runs."""
    base = pr["base"]["ref"]
    version = re.fullmatch(r"release/(v\d+\.\d+\.\d+)", base)
    if not version:
        return [f"it targets {base}; this script merges into release branches only"]
    out = []
    if pr["state"] != "open":
        out.append("it is not open")
    if pr.get("mergeable") is False:
        out.append(f"it conflicts with {base}")
    if version[1] in tags:
        out.append(f"{version[1]} is already tagged: target the next release branch")
    if head != pr["head"]["sha"]:
        out.append(f"this checkout is at {head[:9]}, the pull request at {pr['head']['sha'][:9]}")
    if dirty:
        out.append("this checkout has uncommitted changes")
    labels = {label["name"] for label in pr["labels"]}
    if release and FROZEN in {x["name"] for x in release["labels"]} and FIX not in labels:
        out.append(
            f"{base} is frozen for review (#{release['number']}): label a reviewer's fix "
            f"`{FIX}`, or target the next release branch"
        )
    out += [
        f'its description leaves "{q}" blank'
        for q in QUESTIONS
        if len(answer(pr["body"], q)) < SHORTEST_ANSWER
    ]
    return out


def help_pages_stale(root: Path = ROOT) -> list[str]:
    with tempfile.TemporaryDirectory() as out:
        subprocess.run(
            [sys.executable, "docs/generator/build.py", out],
            cwd=root,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        about = root / "frontend/public/about"
        return [
            p.name
            for p in sorted(Path(out).iterdir())
            if not (about / p.name).exists() or not filecmp.cmp(p, about / p.name, shallow=False)
        ]


def commands(changed: list[str]) -> list[list[str]]:
    paths = ["src", "tests", "scripts", "mcp"]
    out = [["ruff", "check", *paths], ["ruff", "format", "--check", *paths]]
    if any(name.startswith("frontend/") for name in changed):
        out += [["npm", "--prefix", "frontend", "run", job] for job in ("lint", "build", "test")]
    return out


def gh(path: str, *args: str) -> object:
    done = subprocess.run(["gh", "api", path, *args], capture_output=True, text=True, cwd=ROOT)
    if done.returncode:
        raise SystemExit(f"GitHub: {done.stderr.strip() or done.stdout.strip()}")
    return json.loads(done.stdout)


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], capture_output=True, text=True, check=True, cwd=ROOT
    ).stdout.strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("number", type=int)
    parser.add_argument("--check", action="store_true", help="check only, never merge")
    parser.add_argument("--merge-commit", action="store_true", help="instead of a squash")
    args = parser.parse_args(argv)

    pr = gh(f"{REPO}/pulls/{args.number}")
    base = pr["base"]["ref"]
    opened = gh(f"{REPO}/pulls?state=open&base=main&head=Macrophage87:{base}")
    tags = [line.rpartition("/")[2] for line in git("ls-remote", "--tags", "origin").splitlines()]
    dirty = bool(git("status", "--porcelain"))
    why = refusals(pr, opened[0] if opened else None, tags, git("rev-parse", "HEAD"), dirty)
    if why:
        print(f"#{args.number} not merged:", *why, sep="\n- ")
        return 1

    git("fetch", "-q", "origin", base)
    if git("merge-base", "HEAD", "FETCH_HEAD") != git("rev-parse", "FETCH_HEAD"):
        print(f"#{args.number} not merged: {base} has moved. Merge it in, push, and run this again")
        return 1
    failed = [
        " ".join(cmd)
        for cmd in commands(git("diff", "--name-only", "FETCH_HEAD...HEAD").splitlines())
        if subprocess.run(cmd, cwd=ROOT).returncode
    ]
    if stale := help_pages_stale():
        failed.append(f"help pages to rebuild with docs/generator/build.py: {', '.join(stale)}")
    if failed:
        print(f"#{args.number} not merged, failed:", *failed, sep="\n- ")
        return 1
    if args.check:
        print(f"#{args.number} is ready to merge")
        return 0
    how, sha = "merge" if args.merge_commit else "squash", pr["head"]["sha"]
    put = ["-X", "PUT", "-f", f"merge_method={how}", "-f", f"sha={sha}"]
    gh(f"{REPO}/pulls/{args.number}/merge", *put)
    print(f"#{args.number} merged into {base}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
