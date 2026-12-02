#!/usr/bin/env python3
"""Load the live override files into the api's database, in the manifest's order.

    python3 scripts/load_overrides.py --actor <discord user id> [--confirm] [--file NAME ...]

Run from the checkout on the host (the api image carries `src/`, not `fixtures/`). Each file
goes to `manage.py load_access_overrides` on standard input, as docs/OPERATIONS.md has it,
dry unless `--confirm`.

With no `--file`, every `live` file of `fixtures/overrides-manifest.json`, in its order
(`routemaker.override_manifest`): what a fresh host loads. With `--file`, only the files
named, each of which must be `live` or `pending`; a `pending` file is loaded only with the
owner's go for that file, and is then marked `live` in the manifest in a reviewed change. A
draft, trial, superseded or retired file is refused: it is not to be loaded anywhere.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from routemaker import override_manifest  # noqa: E402

OVERRIDES = REPO / "fixtures" / "overrides"
NAMED_STATES = ("live", "pending")


def chosen(directory: Path, names: list[str] | None) -> list[Path]:
    """The files to load: the live ones in order, or the named ones (live or pending)."""
    entries = override_manifest.read(directory)
    if entries is None:
        raise SystemExit(f"{override_manifest.manifest_path(directory)} is missing")
    if not names:
        return [directory / e.file for e in entries if e.state == override_manifest.LOADED]
    by_name = {e.file: e for e in entries}
    out = []
    for name in names:
        entry = by_name.get(Path(name).name)
        if entry is None:
            raise SystemExit(f"{name} is not in the manifest")
        if entry.state not in NAMED_STATES:
            raise SystemExit(
                f"{entry.file} is {entry.state} ({override_manifest.STATES[entry.state]}): "
                f"{entry.note}"
            )
        out.append(directory / entry.file)
    return out


def command(actor: int, confirm: bool) -> list[str]:
    args = ["docker", "compose", "exec", "-T", "api", "python", "manage.py"]
    args += ["load_access_overrides", "-", "--actor", str(actor)]
    return args + (["--confirm"] if confirm else [])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--actor", type=int, required=True)
    parser.add_argument("--confirm", action="store_true")
    parser.add_argument("--file", action="append", dest="files")
    args = parser.parse_args(argv)
    for path in chosen(OVERRIDES, args.files):
        print(f"== {path.name}", flush=True)
        with path.open("rb") as stdin:
            done = subprocess.run(command(args.actor, args.confirm), stdin=stdin, check=False)
        if done.returncode != 0:
            print(f"stopped at {path.name}", file=sys.stderr)
            return done.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
