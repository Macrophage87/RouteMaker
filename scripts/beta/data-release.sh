#!/usr/bin/env bash
# The open data download for a map, published on GitHub by the beta (the owner, 2026-12-22: "map
# releases also should trigger data releases", "on github", "with a link between the two").
#
#   data-release.sh BUILD NOTES TAG
#
#   BUILD  the map's build id (20261218T135804Z), the one tiles/standard/current serves
#   NOTES  that map's notes (docs/releases/maps/BUILD.md), a copy the caller made
#   TAG    the deployed release, for the link to the notes file on GitHub
#
# Started by scripts/beta/auto-release.sh (map_notes), detached, once the map is live and its
# notes are in the deployed release; never by hand while a pass may start it. Runs from a copy of
# itself under $RM_STATE/data-release, so a deploy that checks out another release never edits it
# while it runs. One at a time (flock on $RM_STATE/data-release/lock).
#   1. room: at least RM_DATA_RELEASE_MIN_GB [30] free under $RM_DATA/exports, a folder this user
#      owns (made once with sudo: docs/BETA-RUNBOOK.md, Map releases)
#   2. `manage.py export_open_data` in the small one-shot migrate container (256M; never a second
#      api, docs/BETA-RUNBOOK.md rule 2), reading the live tables, into $RM_DATA/exports/BUILD,
#      files named for the build's day, with the checkout's bike-parking file, without Arlington
#      (that is only for the docs' chart)
#      then the rating models (scripts/rating_model) zipped beside them from the checkout (the
#      owner, 2026-12-28: "can we publish the models as a data release too?")
#   3. the map still the one served (a swap meanwhile: nothing is published)
#   4. a GitHub release data-<the build's day> (data-BUILD when that tag is another map's),
#      target main, latest: the map's notes, a link to them at TAG, and the README's first two
#      sections as its words; every zip, sources.csv and SHA256SUMS attached, each under 2 GiB. A
#      release this map already has (a run that stopped part-way) has its files replaced by this
#      run's, so the checksums always match the zips
#   5. "BUILD URL" appended to $RM_STATE/data-release/released; the export folder deleted (the
#      files are on GitHub)
# Any failure, an unexpected one too, writes $RM_STATE/data-release/failed (BUILD and the time);
# the pass tries again a day later and tells the owner. The token is $RM_STATE/github/data-release-token: a fine-grained
# token for this repository alone with Contents read and write (docs/BETA-RUNBOOK.md), never
# printed, never on a command line. Its exit status: 0 published (or already), 1 failed.
set -euo pipefail

[ $# = 3 ] || { echo "usage: data-release.sh BUILD NOTES TAG" >&2; exit 2; }
build=$1 notes=$2 tag=$3
[[ $build =~ ^[0-9]{8}T[0-9]{6}Z$ ]] || { echo "not a build id: $build" >&2; exit 2; }
# shellcheck disable=SC1090
. "${RM_VARS:-$HOME/routemaker-beta-state/vars.sh}"
: "${RM_STATE:?}" "${RM_SRC:?}" "${RM_DATA:?}"

repo=${RM_GITHUB_REPO:-Macrophage87/RouteMaker}
api=${RM_GITHUB_API:-https://api.github.com}
uploads=${RM_GITHUB_UPLOADS:-https://uploads.github.com}
dir="$RM_STATE/data-release"
token_file="$RM_STATE/github/data-release-token"
py=${RM_PY:-python3}
mkdir -p "$dir"
exec 9>>"$dir/lock"
flock -n 9 || { echo "another data release is running"; exit 0; }
# The log keeps its last 2000 lines, cut in place: this run's own output goes to that same file.
[ ! -f "$dir/log" ] || { tail -n 2000 "$dir/log" >"$dir/log.new" && cat "$dir/log.new" >"$dir/log" && rm -f "$dir/log.new"; } 2>/dev/null || true

note() { printf '%s data-release %s: %s\n' "$(date -u +%FT%TZ)" "$build" "$*"; }
fail() {
	note "FAILED: $*"
	exit 1
}
hdr=""
# Every exit but a success or a skip leaves the failed record the pass reads.
on_exit() {
	local rc=$?
	[ -z "$hdr" ] || rm -f "$hdr"
	[ "$rc" = 0 ] || printf '%s %s\n' "$build" "$(date +%s)" >"$dir/failed"
}
trap on_exit EXIT
# Stopped from outside (the unit it runs in, a reboot): a failure like any other, so it is told.
trap 'note "FAILED: stopped by a signal"; exit 143' TERM INT HUP
# A run killed outright leaves its header file, which holds the token.
rm -f "$dir"/hdr.??????
# A spot fixed copy of a map (<build>-1, manage.py spot_fix_routers) is that map.
served() { basename "$(readlink "$RM_DATA/tiles/standard/current" 2>/dev/null)" 2>/dev/null | sed 's/-[0-9]*$//'; }

! grep -q "^$build " "$dir/released" 2>/dev/null || { note "already published"; exit 0; }
[ -s "$token_file" ] || fail "no token at $token_file"
[ -f "$notes" ] || fail "no notes at $notes"
[ "$(served)" = "$build" ] || fail "the beta serves $(served), not $build"

# The token goes to curl in a header file, never on a command line.
hdr=$(mktemp "$dir/hdr.XXXXXX")
chmod 600 "$hdr"
printf 'Authorization: Bearer %s\nAccept: application/vnd.github+json\nX-GitHub-Api-Version: 2022-11-28\n' \
	"$(tr -d '[:space:]' <"$token_file")" >"$hdr"
gh_() { curl -sS --fail-with-body --max-time "${2:-60}" -H @"$hdr" "${@:3}" "$1"; }

# 1. room
out="$RM_DATA/exports/$build"
# $RM_DATA is root's on the beta, so this folder is made once with sudo (12-27: it never had been).
mkdir -p "$RM_DATA/exports" 2>/dev/null && [ -w "$RM_DATA/exports" ] && [ -x "$RM_DATA/exports" ] ||
	fail "$(id -un) cannot make or write $RM_DATA/exports; make it once with sudo (docs/BETA-RUNBOOK.md, Map releases)"
free_gb=$(($(df -Pk "$RM_DATA/exports" | awk 'NR==2 {print $4}') / 1048576))
[ "$free_gb" -ge "${RM_DATA_RELEASE_MIN_GB:-30}" ] ||
	fail "$free_gb GB free under $RM_DATA/exports; it needs ${RM_DATA_RELEASE_MIN_GB:-30}"

# 2. the export
rm -rf "$out" && mkdir -p "$out"
racks="$dir/amenity"
rm -rf "$racks" && mkdir -p "$racks"
cp "$RM_SRC/frontend/src/amenity-data/bike-parking.json" "$racks/" || fail "no bike-parking.json in the checkout"
note "exporting the live tables to $out"
day="${build:0:4}-${build:4:2}-${build:6:2}"
"$RM_SRC/scripts/beta/beta-compose.sh" run --rm --no-deps --user "$(id -u):$(id -g)" \
	-v "$out:/data/exports" -v "$racks:/amenity:ro" \
	migrate ./manage.py export_open_data --out /data/exports --racks /amenity/bike-parking.json \
	--no-arlington --date "$day" </dev/null || {
	rc=$?
	# 137: killed, which the container's own output never says.
	[ "$rc" != 137 ] || fail "export_open_data was killed, most likely out of memory (its limit is in compose.beta.yaml, migrate)"
	fail "export_open_data failed (above)"
}
mapfile -t files < <(find "$out" -maxdepth 1 -type f \( -name 'routemaker-data-*.zip' -o -name 'routemaker-data-*-sources.csv' -o -name 'routemaker-data-*-SHA256SUMS' \) | sort)
# Three zips a metro area; SHA256SUMS is written last and names every zip.
[ -n "$(find "$out" -maxdepth 1 -name 'routemaker-data-*-sources.csv' -size +0)" ] || fail "the export left no sources.csv"
sums=$(find "$out" -maxdepth 1 -name 'routemaker-data-*-SHA256SUMS')
[ -n "$sums" ] && [ "${#files[@]}" -ge 5 ] || fail "the export left ${#files[@]} files, not its zips and SHA256SUMS"
models="$out/routemaker-rating-models-$day.zip"
"$py" - "$RM_SRC" "$models" "$sums" <<'PY' || fail "could not zip the rating models (above)"
import hashlib, sys, zipfile
from pathlib import Path
src, out, sums = map(Path, sys.argv[1:])
names = ["README.md", "rating_model.py", "features.py", "models/streets.json.xz", "models/paths.json.xz", "models/junctions.json.xz"]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for name in names:
        z.write(src / "scripts/rating_model" / name, f"{out.stem}/{name}")
    z.write(src / "LICENSE", f"{out.stem}/LICENSE")
with sums.open("a", encoding="utf-8") as f:
    f.write(f"{hashlib.sha256(out.read_bytes()).hexdigest()}  {out.name}\n")
PY
files+=("$models")
for f in "${files[@]}"; do
	[ "$(stat -c %s "$f")" -lt 2147483648 ] || fail "$(basename "$f") is over GitHub's 2 GiB limit"
done
readme=$(find "$out" -mindepth 2 -maxdepth 2 -name README.md | head -n 1)
[ -n "$readme" ] || fail "the export has no README.md"

# 3. still the map served
[ "$(served)" = "$build" ] || fail "the map changed during the export (now $(served)); nothing published"

# 4. the release
name="data-$day"
# A tag's release, or nothing when it has none (an error's body is not a release).
release_at() { local r; r=$(gh_ "$api/repos/$repo/releases/tags/$1" 30 2>/dev/null) && printf '%s' "$r"; }
existing=$(release_at "$name" || true)
if [ -n "$existing" ] && ! grep -q "$build" <<<"$existing"; then
	name="data-$build"
	existing=$(release_at "$name" || true)
fi
if [ -n "$existing" ]; then
	# This map's release, left by a run that stopped part-way: its files are replaced by this
	# run's (a new export's zips differ byte for byte, and a half-uploaded file is broken).
	made=$existing
	note "carrying on with the release $name"
else
	body=$("$py" - "$notes" "$readme" "$repo" "$tag" "$build" <<'PY'
import re, sys
notes, readme, repo, tag, build = sys.argv[1:]
lines = open(notes, encoding="utf-8").read().splitlines()
if lines and lines[0].strip().strip("*").strip().startswith("RouteMaker map"):
    lines = lines[1:]
# Pictures stay in the notes file; the release keeps the words.
lines = [line for line in lines if not re.match(r"^\s*!\[", line)]
# The README's first two sections, as the release's words were by hand (OPERATIONS.md).
parts = [p for p in re.split(r"(?m)^(?=## )", open(readme, encoding="utf-8").read()) if p.strip()]
link = f"https://github.com/{repo}/blob/{tag}/docs/releases/maps/{build}.md"
SOURCES = "`sources.csv` links every source, including those we may not pass on."
MODELS = (
    "The `rating-models` zip holds our trained rating models. They rate no street. "
    "They estimate junctions our raters have not reached. See its README for their limits."
)
print("\n".join([*lines, "", f"Map notes: {link}", "", "".join(parts[:2]).strip(), "", SOURCES, "", MODELS]))
PY
	)
	# Back on an older map after a rollback: its release is not GitHub's "Latest".
	latest=true
	[[ ! "$(cut -d' ' -f1 "$dir/released" 2>/dev/null | sort | tail -n 1)" > "$build" ]] || latest=false
	payload=$("$py" -c 'import json,sys; print(json.dumps({"tag_name": sys.argv[1], "target_commitish": "main", "name": sys.argv[2], "body": sys.argv[3], "make_latest": sys.argv[4]}))' \
		"$name" "RouteMaker data, map of $day ($build)" "$body" "$latest")
	note "making the release $name"
	made=$(gh_ "$api/repos/$repo/releases" 60 -X POST -d "$payload") || fail "GitHub refused the release (above)"
fi
read -r id url < <("$py" -c 'import json,sys; r=json.load(sys.stdin); print(r["id"], r["html_url"])' <<<"$made")
[ -n "${id:-}" ] && [ -n "${url:-}" ] || fail "GitHub's answer named no release"
for old in $("$py" -c 'import json,sys; print(" ".join(str(a["id"]) for a in json.load(sys.stdin).get("assets", [])))' <<<"$made"); do
	gh_ "$api/repos/$repo/releases/assets/$old" 60 -X DELETE >/dev/null || fail "could not remove an earlier try's file from $url"
done
for f in "${files[@]}"; do
	case "$f" in *.zip) type=application/zip ;; *) type=text/plain ;; esac
	note "uploading $(basename "$f")"
	gh_ "$uploads/repos/$repo/releases/$id/assets?name=$(basename "$f")" 3600 \
		-X POST -H "Content-Type: $type" -T "$f" >/dev/null ||
		fail "the upload of $(basename "$f") failed (above); the next try replaces the files on $url"
done

# 5. recorded
printf '%s %s\n' "$build" "$url" >>"$dir/released"
rm -f "$dir/failed"
rm -rf "$out" "$racks"
note "published: $url"
