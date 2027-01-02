#!/usr/bin/env bash
# Warm the routers after they start, restart or move to a new map (the routing-speed review of
# 2026-12-13, item 9: a cold long leg took 43.9 s where the same leg warm took 9.5 s, and the first
# plans after a start took 6.5-51.5 s where the rest averaged 9 s). docs/OPERATIONS.md, "Warming
# the routers". It runs ON the beta server as the beta's login user, with no sudo, called by
# restart-routers.sh, auto-release.sh and scripts/cloud/import-result.sh --beta.
#
#   warm-routers.sh --data DIR ROUTER...
#
# Its callers name only the routers their run started, recreated or restarted, or whose tiles it
# moved: never every running router, so a change to one does not read every router's tiles (about
# 9 GB on beta, a host with little headroom). For each ROUTER named (valhalla-standard,
# valhalla-mtb, ...) that is running, in turn:
#   1. its variant's tiles.tar (DIR/tiles/<variant>/current/tiles.tar, DIR being RM_DATA, the
#      host's DATA_ROOT) is read once on the host, outside the router's container, so its pages
#      are in the page cache when the router asks for them. Read here, they are charged to this
#      script's own cgroup, not to the router's small memory cap; they are clean file pages,
#      reclaimable, so under host pressure the other sites still win and nothing is OOM-killed.
#      A router that serves the store all the graphs share (docs/OPERATIONS.md, "One shared store for
#      the routing graphs") gets that read instead, once for all of them.
#   2. it is sent one short route (in Washington, inside every graph), from the api's container on
#      the compose network, so its first rider does not pay for its first search.
# A router named twice is warmed once; one not running, or whose tiles.tar cannot be read, is
# skipped with a line that says so.
#
# Never fails: every problem is a "warm-routers: WARNING" line and the exit status is always 0, so
# no deploy, swap or restart pass stops or rolls back for it. Bounded: RM_WARM_S [300] seconds for
# the whole run, each read and route getting what is left (a route at most 60 s); what does not
# fit is skipped, and said; the ask whether a router is running gets at most 30 s of it.
# RM_WARM=0 skips it all. RM_WARM_COMPOSE stands in for beta-compose.sh
# (the tests use a stub). Sends no rider's data and writes nothing.
set -uo pipefail
export LC_ALL=C

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
say() { echo "warm-routers: $*"; }
warn() { echo "warm-routers: WARNING: $*"; }

# Washington Monument to 16th Street, the smoke test's short ride: in every graph's area.
ROUTE_BODY='{"locations":[{"lat":38.8895,"lon":-77.0353},{"lat":38.9072,"lon":-77.0369}],"costing":"bicycle","directions_type":"none"}'

main() {
	local data="" router variant tar left ask start seen=" " warmed=0 build store read_already=" "
	while [ $# -gt 0 ]; do
		case "$1" in
			--data) [ $# -ge 2 ] || { warn "--data needs a directory; nothing warmed"; return 0; }; data=$2; shift 2 ;;
			-h | --help) sed -n '2,/^set -uo/p' "${BASH_SOURCE[0]}" | sed '$d' | sed 's/^# \{0,1\}//'; return 0 ;;
			-*) warn "unknown option $1; nothing warmed"; return 0 ;;
			*) break ;;
		esac
	done
	[ "${RM_WARM:-1}" != 0 ] || { say "skipped (RM_WARM=0)"; return 0; }
	[ $# -gt 0 ] || return 0
	case "$data" in /?*) ;; *) warn "--data is not an absolute path ('$data'); nothing warmed"; return 0 ;; esac
	local budget=${RM_WARM_S:-300}
	[[ $budget =~ ^[0-9]+$ ]] || { warn "RM_WARM_S is a number of seconds ('$budget'); nothing warmed"; return 0; }
	local compose=${RM_WARM_COMPOSE:-$here/beta-compose.sh}
	start=$SECONDS
	for router in "$@"; do
		case "$router" in valhalla-[a-z]*) ;; *) warn "'$router' is not a router; skipped"; continue ;; esac
		case "$seen" in *" $router "*) continue ;; esac
		seen="$seen$router "
		left=$((budget - (SECONDS - start)))
		if [ "$left" -le 0 ]; then
			warn "out of time (RM_WARM_S=${budget}s); $router not warmed"
			continue
		fi
		# Bounded: a docker that does not answer is a router not warmed, never a hung pass.
		ask=$left
		[ "$ask" -le 30 ] || ask=30
		if [ -z "$(timeout "$ask" "$compose" ps -q --status running "$router" </dev/null 2>/dev/null)" ]; then
			say "$router is not running (or docker did not answer in ${ask}s); skipped"
			continue
		fi
		left=$((budget - (SECONDS - start)))
		if [ "$left" -le 0 ]; then
			warn "out of time (RM_WARM_S=${budget}s); $router not warmed"
			continue
		fi
		variant=${router#valhalla-}
		tar="$data/tiles/$variant/current/tiles.tar"
		# Only the router knows which one it took: once serve.py has made way for the router, a folder
		# named for the build in its /tmp says the shared store; /data/all-tiles is there only with
		# BETA_SHARED_GRAPHS=1.
		build=$(basename "$(readlink "$data/tiles/$variant/current" 2>/dev/null)")
		store="$data/tiles/shared/$build/store.bin"
		if [ -r "$store" ]; then
			# shellcheck disable=SC2016 # the container's shell's, not this one's
			case "$(timeout "$ask" "$compose" exec -T "$router" sh -c 'while grep -q serve.py /proc/1/cmdline; do sleep 1; done
if [ -d "/tmp/routemaker-shared-graph/$1" ]; then echo shared; elif [ -d /data/all-tiles ]; then echo plain; fi' sh "$build" </dev/null 2>/dev/null)" in
				shared) tar=$store ;;
				plain) warn "$router: serves its tiles.tar, not the shared store packed for $build; its log says why" ;;
			esac
		fi
		# A map shipped packed has no tiles.tar: the store is all there is to read.
		if [ ! -e "$tar" ] && [ -r "$store" ]; then tar=$store; fi
		case "$read_already" in *" $tar "*) tar="" ;; esac
		if [ -z "$tar" ]; then
			say "$router: its graph is in the shared store, read already"
		elif [ ! -r "$tar" ]; then
			warn "$router: cannot read $tar; its tiles are paged in as asked"
		elif timeout "$left" nice -n 10 cat -- "$tar" >/dev/null 2>&1 </dev/null; then
			read_already="$read_already$tar "
			say "$router: read its $(basename "$tar") ($(($(stat -c %s "$tar" 2>/dev/null || echo 0) / 1048576)) MiB)"
		else
			warn "$router: reading $tar did not finish; its tiles are paged in as asked"
		fi
		left=$((budget - (SECONDS - start)))
		[ "$left" -le 60 ] || left=60
		if [ "$left" -le 0 ]; then
			warn "out of time (RM_WARM_S=${budget}s); no warm-up route for $router"
			continue
		fi
		# shellcheck disable=SC2016 # python's, not the shell's
		if timeout "$((left + 5))" "$compose" exec -T api python3 -c 'import sys, urllib.request
r = urllib.request.Request(sys.argv[1], data=sys.argv[2].encode(), headers={"Content-Type": "application/json"})
urllib.request.urlopen(r, timeout=float(sys.argv[3])).read()' "http://$router:8002/route" "$ROUTE_BODY" "$left" </dev/null >/dev/null 2>&1; then
			say "$router: answered a warm-up route"
			warmed=$((warmed + 1))
		else
			warn "$router: the warm-up route got no answer; its first rider warms it"
		fi
	done
	say "done in $((SECONDS - start))s: $warmed router(s) answered a warm-up route"
	return 0
}

main "$@"
exit 0
