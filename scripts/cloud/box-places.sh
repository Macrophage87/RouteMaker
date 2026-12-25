#!/usr/bin/env bash
# Refreshes the places files (scripts/refresh_places.py) from the rebuild's own extract. Run ON
# THE BOX, by box-rebuild.sh: beside the rebuild, and again in its step after where that failed
# or read another extract. docs/OPERATIONS.md, "After-build files".
#
#   box-places.sh BUILD_DIR COMMIT DATA_ROOT DIR SERVICE
#
# Runs in a worktree of COMMIT beside DIR (so BUILD_DIR stays clean), in the pipeline image (it
# has pyosmium), as this user so the worktree stays ours. SERVICE is the compose service whose
# image, environment and memory cap it takes: places (compose.override.yaml) or rebuild. Leaves
# in DIR the report (places-report.txt), the barrier census and, under places/, only the files it
# changed, at their path in the repository; then, last, DIR/made: the extract they were made
# from (its inode, size and time), written only if that extract was still there at the end.
#
# Exits 0 once DIR/made is written, 124 when it was stopped at CLOUD_PLACES_LIMIT_S (our default,
# 120 minutes: 43 minutes for four areas on 2026-12-23; seven areas on 2026-12-24 were still
# going at 60), 1 on any other failure. Environment
# (for tests): CLOUD_DOCKER [docker], CLOUD_GIT [git].
set -Euo pipefail

[ $# = 5 ] || { echo "usage: box-places.sh BUILD_DIR COMMIT DATA_ROOT DIR SERVICE" >&2; exit 2; }
build_dir=$1 commit=$2 pbf=$3/extracts/source.osm.pbf dir=$4 service=$5
DOCKER=${CLOUD_DOCKER:-docker}
GIT=${CLOUD_GIT:-git}
limit=${CLOUD_PLACES_LIMIT_S:-7200}
tree="$dir-tree"
note() { echo "box-places: $(date -u +%H:%M:%SZ) $*"; }
extract_id() { stat -c '%i %s %y' "$pbf" 2>/dev/null; }
# Bounded: a Docker that does not answer must not hold this.
drop_container() { timeout -k 5 30 "$DOCKER" rm -f rm-box-places >/dev/null 2>&1 || true; }
drop_tree() {
	"$GIT" -C "$build_dir" worktree remove --force "$tree" >/dev/null 2>&1 || rm -rf "$tree"
	"$GIT" -C "$build_dir" worktree prune || true
}

# One a copy killed with its session, or a reboot, left.
drop_container
exec 8>"$dir.lock"
flock -w 60 8 || { note "another copy is still running"; exit 1; }
made_from=$(extract_id) || { note "no extract at $pbf"; exit 1; }
rm -rf "$dir"
mkdir -p "$dir" || exit 1
drop_tree
if ! "$GIT" -C "$build_dir" worktree add --quiet --detach "$tree" "$commit"; then
	note "could not make a worktree of $commit"
	exit 1
fi
note "refreshing the places from the extract of $made_from"
SECONDS=0 rc=0
(cd "$build_dir" && exec timeout -k 60 "$limit" "$DOCKER" compose run --rm --no-deps -T \
	--name rm-box-places --user "$(id -u):$(id -g)" \
	-v "$tree:/work" -v "$dir:/after" -e HOME=/after -e PYTHONPATH=/work/src -w /work \
	--entrypoint python3 "$service" scripts/refresh_places.py --pbf /data/extracts/source.osm.pbf) \
	</dev/null >"$dir/places-report.txt" 2>&1 8>&- || rc=$?
# A client stopped at the limit leaves its container.
drop_container
if [ "$rc" = 0 ]; then
	changed=$("$GIT" -C "$tree" diff --name-only) || rc=1
	while [ "$rc" = 0 ] && IFS= read -r rel; do
		[ -n "$rel" ] || continue
		mkdir -p "$dir/places/$(dirname "$rel")" && cp "$tree/$rel" "$dir/places/$rel" || rc=1
	done <<<"$changed"
fi
drop_tree
if [ "$rc" != 0 ]; then
	rm -rf "$dir/places"
	note "refresh_places.py failed (exit $rc); its output is $dir/places-report.txt"
	[ "$SECONDS" -lt "$limit" ] || exit 124
	exit 1
fi
if [ "$(extract_id)" != "$made_from" ]; then
	rm -rf "$dir/places"
	note "the extract was replaced meanwhile"
	exit 1
fi
echo "$made_from" >"$dir/made.part" && mv "$dir/made.part" "$dir/made" || exit 1
note "done"
