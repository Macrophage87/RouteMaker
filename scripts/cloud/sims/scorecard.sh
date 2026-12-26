#!/usr/bin/env bash
# SIM-NEEDS: api routers
# The route scorecard (docs/SCORECARD.md) on the map the test box serves: the fixed trips between
# public landmarks, planned over http against the box's own api, as box-report.sh plans them for the
# change report, and compared with the map this one replaced where that map's routes were kept.
# Run by scripts/cloud/box-test.sh, which says what it is given (its top comment).
#
#   scorecard.sh BUILD_DIR DATA_ROOT OUT_DIR [--only ID,ID...] [--budget-min N]
#
#   --only        these trips alone (fixtures/scorecard/trips.json)
#   --budget-min  no trip starts after this many minutes [45, our default]
# Leaves SUMMARY.md (the report), routes.json (this map's) and old-routes.json (the old map's).
# Environment (for tests): CLOUD_DOCKER [docker].
set -Eeuo pipefail

[ $# -ge 3 ] || { echo "usage: scorecard.sh BUILD_DIR DATA_ROOT OUT_DIR [--only ID,ID...] [--budget-min N]" >&2; exit 2; }
build_dir=$1 out=$3
shift 3
only=() budget=45
while [ $# -gt 0 ]; do
	case "$1" in
		--only) [[ "${2:-}" =~ ^[a-z0-9_,-]+$ ]] || { echo "--only takes trip ids, comma-separated" >&2; exit 2; }; only=(--only "$2"); shift 2 ;;
		--budget-min) [[ "${2:-}" =~ ^[1-9][0-9]{0,2}$ ]] || { echo "--budget-min takes a number of minutes" >&2; exit 2; }; budget=$2; shift 2 ;;
		*) echo "scorecard.sh: unknown argument $1" >&2; exit 2 ;;
	esac
done
# In the pipeline's image, on the stack's own network, writing as this user into OUT_DIR alone.
scorecard() {
	(cd "$build_dir" && exec "${CLOUD_DOCKER:-docker}" compose run --rm --no-deps -T -u "$(id -u):$(id -g)" \
		-v "$out:/out" rebuild python3 scripts/route_scorecard.py "$@") </dev/null
}
rc=0
scorecard http --base-url "$SIM_API_URL" --host "$SIM_API_HOST" --label "$SIM_RUN" --no-contrast --no-stability \
	--pause 1 --budget-min "$budget" ${only[@]+"${only[@]}"} --out /out/routes.json || rc=$?
[ -s "$out/routes.json" ] || { echo "no trip was planned (exit $rc)" >&2; exit 1; }
# How many trips got a route: the scorecard itself ends well whatever the answers were.
planned=$(python3 -I -c 'import json, sys
rows = json.load(open(sys.argv[1]))["rows"].values()
print(sum(r.get("status") == 200 for r in rows), len(rows))' "$out/routes.json")
[ "${planned% *}" != 0 ] || rc=1
against=()
if [ -s "$SIM_RUN_DIR/report/old-routes.json" ]; then
	cp "$SIM_RUN_DIR/report/old-routes.json" "$out/old-routes.json"
	against=(--against /out/old-routes.json)
fi
scorecard report /out/routes.json ${against[@]+"${against[@]}"} --out /out/report.md
{
	echo "# Scorecard: $SIM_RUN"
	echo
	echo "${planned% *} of ${planned#* } plans were answered."
	[ "$rc" = 0 ] || echo "The trips stopped early or none was answered (exit $rc): what follows is not all of them."
	[ "${#against[@]}" -gt 0 ] || echo "No routes were kept for the map this one replaced, so nothing is compared."
	echo
	cat "$out/report.md"
} >"$out/SUMMARY.md"
rm -f "$out/report.md"
exit "$rc"
