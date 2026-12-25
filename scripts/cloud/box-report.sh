#!/usr/bin/env bash
# The change report: what the new map changed, one HTML file to read on a phone. Run ON THE BOX by
# box-rebuild.sh, in the background beside its after and beta steps, while the new map is `live`
# and the one it replaced `live_old`; docs/OPERATIONS.md, "The change report from the box".
#
#   box-report.sh BUILD_DIR DATA_ROOT DIR CACHE_URL BUILD OLD_BUILD OLD_IS_HOME
#   box-report.sh --clean BUILD_DIR     what a killed copy left: its commands in the rebuild
#                                       container are stopped, then its routers removed
#
#   1. manage.py change_report, the two maps compared, beside
#   2. three routers and the api, on this box's own network with no port published, for
#      scripts/route_scorecard.py's fixed trips on the new map (public landmarks only)
#   3. python3 -m routemaker.change_report makes DIR/change-report.html: once 1 is done, and again
#      with the routes. The approval code's place in it is hidden: box-rebuild.sh fills it in at its
#      export, when the beta's bundle can no longer change
#
# The old map's graphs are not on the box, so its routes are the ones its own build planned, kept
# as CACHE_URL/<build>.json; this build's are kept there for the next, only when every trip was
# reached. A TERM (box-rebuild.sh waits 30 minutes for this before its export) stops the work and
# makes the page from what is there: a part that was not finished, the comparison too, is named on
# it as missing. The routers and the api are removed however it ends. DIR/.lock is held while it
# runs and says "<pid> <build>". Exits 0 when there is a page.
# Environment (for tests): CLOUD_AWS [aws], CLOUD_DOCKER [docker], CLOUD_SUDO [sudo],
# CLOUD_REPORT_BUDGET_MIN [20], CLOUD_REPORT_READY_S [180],
# CLOUD_REPORT_FACTS_S [3600].
set -Euo pipefail

clean=0
if [ "${1:-}" = --clean ] && [ $# = 2 ]; then
	clean=1 build_dir=$2
elif [ $# = 7 ]; then
	build_dir=$1 data_root=$2 dir=$3 cache=$4 build=$5 old_build=$6 old_is_home=$7
else
	echo "usage: box-report.sh BUILD_DIR DATA_ROOT DIR CACHE_URL BUILD OLD_BUILD OLD_IS_HOME, or --clean BUILD_DIR" >&2
	exit 2
fi
AWS=${CLOUD_AWS:-aws}
DOCKER=${CLOUD_DOCKER:-docker}
SUDO=${CLOUD_SUDO-sudo}
# Our defaults, unmeasured: no trip starts after this many minutes; the routers' time to answer.
budget=${CLOUD_REPORT_BUDGET_MIN:-20}
ready_s=${CLOUD_REPORT_READY_S:-180}
# What the scorecard's ride types plan on: standard, and paved (Road Bike) and offroad (Gravel).
services=(valhalla-standard valhalla-paved valhalla-offroad api)
note() { echo "box-report: $(date -u +%H:%M:%SZ) $*"; }
# Without the lock: a command that outlives this script must not hold it.
compose() { (cd "$build_dir" && exec "$DOCKER" compose "$@") 8>&-; }
# The rebuild container's view of DATA_ROOT/rebuild/change-report, which is where it may write.
inside=/data/rebuild/change-report
# Killing docker's client leaves its command running in the container, so each long one there
# writes its pid (timeout's, which leads its own process group), and stop_inside ends them.
in_rebuild() { # NAME LIMIT_S COMMAND...
	local name=$1 limit=$2
	shift 2
	# shellcheck disable=SC2016 # the container's shell
	compose exec -T rebuild sh -c 'echo $$ >"$1/$2.pid"; [ ! -e "$1/stop" ] || exit 143
shift 2; exec timeout -k 10 "$@"' sh "$inside" "$name" "$limit" "$@" </dev/null
}
stop_inside() {
	# shellcheck disable=SC2016 # the container's shell
	compose exec -T rebuild sh -c '[ -d "$1" ] || exit 0
touch "$1/stop"
live() {
	for f in "$1"/*.pid; do
		p=$(cat "$f" 2>/dev/null) || continue
		grep -Eq "^(sh|timeout)" "/proc/$p/cmdline" 2>/dev/null && echo "$p"
	done
}
for p in $(live "$1"); do kill -TERM -- "-$p" 2>/dev/null || kill -TERM "$p" 2>/dev/null; done
n=0
while [ -n "$(live "$1")" ] && [ "$n" -lt 10 ]; do sleep 1; n=$((n + 1)); done
for p in $(live "$1"); do kill -KILL -- "-$p" 2>/dev/null || kill -KILL "$p" 2>/dev/null; done
exit 0' sh "$inside" </dev/null || note "WARNING: could not stop the report's commands in the rebuild container"
}
drop_routers() {
	compose rm -sf "${services[@]}" >/dev/null 2>&1 || note "WARNING: could not remove the report's routers"
}
if [ "$clean" = 1 ]; then
	stop_inside
	drop_routers
	exit 0
fi
outside="$data_root/rebuild/change-report"
mkdir -p "$dir"
exec 8>>"$dir/.lock"
flock -w 5 8 || { note "another copy is making this report"; exit 1; }
echo "$$ $build" >"$dir/.lock"
rm -f "$dir"/change-report.html* "$dir/routes.json" "$dir/old-routes.json"

page() {
	compose exec -T -e PYTHONPATH=src rebuild timeout 60 python3 -m routemaker.change_report \
		--facts "$inside/facts.json" --build "$build" --old-build "$old_build" \
		--routes "$inside/routes.json" --old-routes "$inside/old-routes.json" \
		--keep-routes "$inside/whole-routes.json" --out "$inside/change-report.html" </dev/null &&
		$SUDO cat "$outside/change-report.html" >"$dir/change-report.html.part" &&
		mv "$dir/change-report.html.part" "$dir/change-report.html"
}
keep_routes() {
	# page() leaves this file only when every trip was reached.
	if ! $SUDO cat "$outside/whole-routes.json" >"$dir/routes.json" 2>/dev/null || ! [ -s "$dir/routes.json" ]; then
		note "not every test route was reached, so this map's are not kept for the next report"
		return 0
	fi
	"$AWS" s3 cp "$dir/routes.json" "$cache/$build.json" --only-show-errors >/dev/null 2>&1 ||
		note "WARNING: could not keep this map's test routes in the bucket; the next report has none to compare with"
}
ended=0 facts_pid="" routes_pid=""
# shellcheck disable=SC2329 # invoked by the traps below
end() {
	[ "$ended" = 0 ] || return 0
	ended=1
	trap '' TERM
	local p
	if [ -n "$facts_pid$routes_pid" ]; then
		for p in $facts_pid $routes_pid; do kill -TERM -- "-$p" 2>/dev/null; done
		stop_inside
		for p in $facts_pid $routes_pid; do kill -KILL -- "-$p" 2>/dev/null; done
	fi
	page || note "WARNING: the page was not made"
	keep_routes
	drop_routers
	[ -s "$dir/change-report.html" ]
}
# An earlier copy's commands first: their pids are in the folder this empties.
stop_inside
compose exec -T rebuild sh -c "rm -rf $inside && mkdir -p $inside" </dev/null || { note "cannot write $inside"; exit 1; }
trap 'note "out of time: the page is made from what is there"; end; exit $?' TERM
trap 'end' EXIT
if [ -n "$old_build" ] && "$AWS" s3 cp "$cache/$old_build.json" "$dir/old-routes.json" --only-show-errors >/dev/null 2>&1; then
	compose exec -T rebuild sh -c "cat >$inside/old-routes.json" <"$dir/old-routes.json"
else
	note "no test routes kept for the old map (build ${old_build:-unknown})"
fi

home_flag=()
[ "$old_is_home" = 1 ] || home_flag=(--old-not-home)
started=$(date +%s)
# -m: each half is a process group of its own, which end() stops whole.
set -m
in_rebuild facts "${CLOUD_REPORT_FACTS_S:-3600}" ./manage.py change_report --build-id "$build" \
	--old-build-id "$old_build" ${home_flag[@]+"${home_flag[@]}"} --out "$inside/facts.json" &
facts_pid=$!
set +m

host=$(sed -n 's/^DJANGO_ALLOWED_HOSTS=//p' "$build_dir/.env" | tail -n1)
host=${host%%,*}
routes() {
	compose up -d --no-deps "${services[@]}" || { note "WARNING: the routers did not start; no test routes"; return 0; }
	# shellcheck disable=SC2016 # python's
	in_rebuild ready "$((ready_s + 10))" python3 -c 'import sys, time, urllib.request as u
until, host = time.time() + float(sys.argv[1]), sys.argv[2]
left = [("http://api:8000/healthz", {"Host": host})]
left += [(f"http://valhalla-{v}:8002/status", {}) for v in ("standard", "paved", "offroad")]
while left:
    try:
        u.urlopen(u.Request(left[0][0], headers=left[0][1]), timeout=5).read()
        left.pop(0)
    except OSError:
        if time.time() > until:
            sys.exit(f"no answer from {left[0][0]}")
        time.sleep(2)' "$ready_s" "$host" || { note "WARNING: the routers did not answer; no test routes"; return 0; }
	in_rebuild routes "$(((budget + 5) * 60))" python3 scripts/route_scorecard.py http \
		--base-url http://api:8000 --host "$host" --label "$build" --no-contrast --no-stability \
		--pause 1 --budget-min "$budget" --out "$inside/routes.json" ||
		note "WARNING: the test routes stopped early"
}
set -m
routes 8>&- &
routes_pid=$!
set +m

if wait "$facts_pid"; then
	note "the maps were compared in $(($(date +%s) - started)) s"
	page || note "WARNING: the page was not made"
else
	note "WARNING: the maps were not compared (its message is above); the page says so"
fi
facts_pid=""
wait "$routes_pid"
routes_pid=""
note "the test routes ended after $(($(date +%s) - started)) s"
end
