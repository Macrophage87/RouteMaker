#!/usr/bin/env bash
# Brings a cloud rebuild's result home and swaps it in. Run at home, from the live stack's
# checkout. Pairs with scripts/cloud/send-inputs.sh and scripts/cloud/box-rebuild.sh;
# docs/OPERATIONS.md, "Rebuilding on the cloud box".
#
#   scripts/cloud/import-result.sh [options] RUN_URL          install, then a dry run
#   scripts/cloud/import-result.sh [options] --swap RUN_URL   the swap, then the routers
#   scripts/cloud/import-result.sh --beta [options] RUN_URL   on the beta server (below)
#
#   RUN_URL   the same s3://<bucket>/rebuild-checkpoints/transfer/<run> as the other two
#
# Without --swap (changes nothing that is served):
#   1. checks first, each a numbered "Test N of 6" line, from the run's MANIFEST.txt and the
#      bucket's listing: the result is finished; the box built the commit this checkout is on
#      (or --allow-sha-mismatch); no rebuild is queued or running here; there is no staging
#      schema and no graph is serving or keeping the box's build id; there is room for the
#      download in --stage and for the graphs under DATA_ROOT/tiles; then sudo, asked for once
#      and kept fresh. The run's output is kept in ~/cloud-runs/<run>/logs/, and its last
#      line says PASSED or FAILED and names that log
#   2. downloads RUN_URL/out/ to --stage and checks every file against SHA256SUMS
#   3. takes a safety dump of the database into --stage, leaving out the same tables the
#      nightly backup does (--no-safety-dump skips it); earlier runs' safety dumps over 6.5
#      days old are deleted, like every other plain copy of the database
#   4. unpacks the eight graphs' build directories under DATA_ROOT/tiles, beside the ones
#      being served, and restores the box's segment table as the staging schema
#   5. runs `manage.py import_cloud_build <build> --overrides-read-at <the dump's read_at>`, dry:
#      every check the swap makes, and what it would change; it also precomputes Review's queue
#      (the roads whose rating the build changes, for an instance admin's rulings), reading the
#      box's reports.tar, unpacked (again on every run) under
#      DATA_ROOT/rebuild/cloud-reports/<build>; with none, those queues say the build had none.
#      The build's clipped OSM extract (extract.tar, when the box sent one) is unpacked under
#      DATA_ROOT/rebuild/cloud-extracts/<build>, for the after-build steps. New elevation
#      tiles (elevation-new.tar) are added under DATA_ROOT/elevation, never over a tile here,
#      and the files built on the box (after-build.tar: climbs, intervals, places) are unpacked
#      to --stage/after-build, with the cp lines for the data PR
# The swap says how many changed roads have no ruling yet; it does not wait for them.
# Run it again after a failure and it carries on: a build directory left by an unpack
# that stopped is unpacked again, and once step 4 has finished it goes straight to step 5.
#
# The second stage, --swap: `import_cloud_build --confirm` (the rebuild's own swap;
# `rollback_rebuild` undoes it), then restarts the routers and draws the stress tiles
# again, as after any rebuild. Then run the post-swap closure probes (OPERATIONS.md,
# "Bicycle closures in the tiles", step 3). Options after `--` go to import_cloud_build,
# e.g. `--swap RUN_URL -- --accept-later-overrides`.
#
# On the beta server (--beta), for a run the box made with --beta-bundle: the beta's own
# "New data only" update (docs/BETA-RUNBOOK.md), with S3 in place of ship-data.sh's rsync.
#   Without --swap: downloads RUN_URL/beta/ to --incoming and runs receive-data.sh verify.
#   With --swap: refuses unless what is in --incoming was downloaded from this run, and,
#   where continuous deployment is installed, unless it is paused with no pass running and
#   no deploy left half done. Then receive-data.sh verify, `db --update-data --stage-only`
#   (the bundle's live tables restored beside the served ones while the beta serves),
#   `files` (sudo; each graph's old build stays as `previous`), `db --update-data` (sudo;
#   after its own safety dump, one short transaction renames the staged tables in; resets
#   override and junction_override to home's and empties the beta's stress_edit history, as
#   every data update does; the api and worker are never stopped), restarts the four routers
#   one at a time (and starts the trail
#   routers whose tiles are there, then writes the settings rows: sync_upstreams, then warms
#   them: scripts/beta/warm-routers.sh), starts the
#   stress-tile pre-draw in the background, and runs the local smoke test, retried while the
#   app and routers start. Then run smoke-test.sh --public yourself. Rollback is the
#   runbook's (rollback A for the tiles, the pre-update dump for the database).
#   It holds the deploy agent's lock from its checks to its end, so the router timer
#   (restart-routers.sh) never restarts a router under it. It exits 3, without its
#   "installed." line, when a trail router it started is not running: start that router and
#   run smoke-test.sh --local --trails before resuming deployment.
#
# Options:
#   --beta                  the beta server's mode (above)
#   --incoming DIR          --beta: where the bundle is downloaded [$RM_INCOMING]
#   --state DIR             --beta: the runbook's state directory [$RM_STATE, or
#                           ~/routemaker-beta-state]
#   --live-dir DIR          the live stack's checkout: compose.yaml and .env [this repository]
#   --stage DIR             where the result is downloaded [~/cloud-runs/<run>/out]
#   --profile NAME          the AWS CLI profile (`aws login --remote --profile NAME` first)
#   --swap                  the second stage above, after an install and its dry run
#   --no-safety-dump        skip step 3 (rollback_rebuild still works without it)
#   --remove-tars           delete the downloaded tars once they are unpacked
#   --allow-sha-mismatch    install a build made from another commit than this checkout's
#                           (with --beta, passed to receive-data.sh)
#   -h, --help
# Environment (for tests): CLOUD_AWS [aws], CLOUD_DOCKER [docker], CLOUD_SUDO [sudo],
# CLOUD_GIT [git], CLOUD_RECEIVE, CLOUD_BETA_COMPOSE, CLOUD_SMOKE [the scripts/beta/ ones],
# CLOUD_WARM [scripts/beta/warm-routers.sh], CLOUD_MEMINFO [/proc/meminfo, the --beta router
# gate's], RM_CD_PAVED_MIN_MIB [10748],
# CLOUD_SMOKE_TRIES [20], CLOUD_SMOKE_WAIT_S [15], CLOUD_ROUTER_WAIT_S [180, the longest wait for a restarted router to answer].
set -Eeuo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=scripts/lib/script-format.sh
. "$here/../lib/script-format.sh"
die() { sf_fail_open; echo "import-result: $*" >&2; exit 2; }
note() { echo "import-result: $*"; }
live_dir=$(cd "$here/../.." && pwd)
stage="" profile="" swap=0 safety=1 allow_mismatch=0 remove_tars=0 url="" extra=()
beta=0 incoming=${RM_INCOMING:-} beta_state=${RM_STATE:-$HOME/routemaker-beta-state}
while [ $# -gt 0 ]; do
	case "$1" in
		--live-dir) [ $# -ge 2 ] || die "$1 needs a value"; live_dir=$2; shift 2 ;;
		--stage) [ $# -ge 2 ] || die "$1 needs a value"; stage=$2; shift 2 ;;
		--profile) [ $# -ge 2 ] || die "$1 needs a value"; profile=$2; shift 2 ;;
		--swap) swap=1; shift ;;
		--no-safety-dump) safety=0; shift ;;
		--allow-sha-mismatch) allow_mismatch=1; shift ;;
		--remove-tars) remove_tars=1; shift ;;
		--beta) beta=1; shift ;;
		--incoming) [ $# -ge 2 ] || die "$1 needs a value"; incoming=$2; shift 2 ;;
		--state) [ $# -ge 2 ] || die "$1 needs a value"; beta_state=$2; shift 2 ;;
		--) shift; extra=("$@"); break ;;
		-h | --help) sed -n '2,/^set -E/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
		-*) die "unknown option $1" ;;
		*) [ -z "$url" ] || die "one RUN_URL only"; url=$1; shift ;;
	esac
done
[ -n "$url" ] || die "usage: import-result.sh [--swap] [options] s3://<bucket>/rebuild-checkpoints/transfer/<run>"
url=${url%/}
case "$url" in s3://?*/?*) ;; *) die "RUN_URL must be s3://<bucket>/.../<run>, not $url" ;; esac
run=${url##*/}
[[ "$run" =~ ^[a-z0-9][a-z0-9-]{0,62}$ ]] || die "the run name '$run' must be lowercase letters, digits and hyphens"

AWS=${CLOUD_AWS:-aws}
DOCKER=${CLOUD_DOCKER:-docker}
SUDO=${CLOUD_SUDO-sudo}
GIT=${CLOUD_GIT:-git}
aws_() { if [ -n "$profile" ]; then "$AWS" --profile "$profile" "$@"; else "$AWS" "$@"; fi; }

live_dir=$(cd "$live_dir" && pwd) || die "no such directory: $live_dir"
env_file="$live_dir/.env"
[ -r "$env_file" ] || die "no .env in $live_dir: --live-dir names the checkout the live stack runs from"
env_value() { local v; v=$(sed -n "s/^$1=//p" "$env_file" | tail -n1); v=${v%\"}; echo "${v#\"}"; }
data_root=$(env_value DATA_ROOT)
case "$data_root" in /?*) ;; *) die "DATA_ROOT in $env_file is not an absolute path" ;; esac
pguser=$(env_value PGUSER); pguser=${pguser:-routemaker}
pgdb=$(env_value PGDATABASE); pgdb=${pgdb:-routemaker}
compose() { (cd "$live_dir" && "$DOCKER" compose "$@"); }
psql_() { compose exec -T postgis psql -U "$pguser" -d "$pgdb" -AtX -v ON_ERROR_STOP=1 -c "$1" </dev/null; }

if [ "$beta" = 1 ]; then
	[ -n "$incoming" ] || die "--beta needs --incoming DIR (the runbook's \$RM_INCOMING)"
	incoming=$(realpath -m "$incoming")
	case "$incoming/" in
		"$(realpath -m "$data_root")"/* | "$(realpath -m "$live_dir")"/*)
			die "--incoming $incoming is inside DATA_ROOT or the checkout; put it elsewhere" ;;
	esac
	receive=${CLOUD_RECEIVE:-$live_dir/scripts/beta/receive-data.sh}
	bcompose=${CLOUD_BETA_COMPOSE:-$live_dir/scripts/beta/beta-compose.sh}
	smoke=${CLOUD_SMOKE:-$live_dir/scripts/beta/smoke-test.sh}
	sha_opt=()
	[ "$allow_mismatch" = 0 ] || sha_opt=(--allow-sha-mismatch)
	receive_() { "$receive" --bundle "$incoming" --env-file "$env_file" ${sha_opt[@]+"${sha_opt[@]}"} "$@"; }
	# DATA_ROOT's directories belong to the containers' uid, so `files` and `db` run as root.
	sudo_receive() { $SUDO "$receive" --bundle "$incoming" --env-file "$env_file" ${sha_opt[@]+"${sha_opt[@]}"} "$@"; }
	routers=(valhalla-standard valhalla-no-trail valhalla-ebike valhalla-weekend)

	if [ "$swap" = 0 ]; then
		# Checked first, so a run with no beta bundle leaves whatever is in --incoming alone.
		aws_ s3 ls "$url/beta/MANIFEST.txt" >/dev/null 2>&1 ||
			die "$url/beta/ has no finished bundle: the box ran without --beta-bundle, its bundle failed, or its upload did not finish"
		mkdir -p "$incoming"
		note "downloading $url/beta/ to $incoming"
		# The old manifest and checksums first, so a download that stops is one verify refuses.
		rm -f "$incoming/SHA256SUMS" "$incoming/MANIFEST.txt" "$incoming/.cloud-run"
		aws_ s3 sync "$url/beta/" "$incoming/" --only-show-errors
		[ -s "$incoming/MANIFEST.txt" ] && [ -s "$incoming/SHA256SUMS" ] ||
			die "$url/beta/ has no finished bundle: the box ran without --beta-bundle, or its upload did not finish"
		receive_ verify
		echo "$url" >"$incoming/.cloud-run"
		note "downloaded and verified. To install it: scripts/cloud/import-result.sh --beta --swap $url"
		exit 0
	fi

	if [ -d "$beta_state/cd/bin" ]; then
		[ -f "$beta_state/cd/PAUSED" ] ||
			die "continuous deployment is not paused; first: \"$beta_state/cd/bin/auto-release.sh\" pause --wait \"cloud data\""
		# The deploy agent's lock, held to the end of this run (fd 8): the router timer
		# (restart-routers.sh) skips its pass while a deploy holds it. Without it, the timer
		# restarted valhalla-mtb in the same seconds as the trail routers' force-recreate below,
		# and docker left offroad, paved and paved-weekend created but never started
		# (cloud-20261120b, 2026-11-21).
		exec 8>>"$beta_state/cd/lock" || die "cannot open $beta_state/cd/lock"
		# -w: the router timer holds it for its whole pass (restarts and warm-up, up to about
		# 15 minutes), the alert watch a few seconds.
		flock -w "${CLOUD_LOCK_WAIT_S:-900}" 8 ||
			die "a deployment pass is still running; wait for it: \"$beta_state/cd/bin/auto-release.sh\" pause --wait \"cloud data\""
		[ ! -e "$beta_state/cd/in-progress" ] ||
			die "a stopped deploy is half done ($beta_state/cd/in-progress); see BETA-RUNBOOK, \"Shipping an update later\", before installing data"
	fi
	[ -s "$incoming/MANIFEST.txt" ] && [ "$(cat "$incoming/.cloud-run" 2>/dev/null)" = "$url" ] ||
		die "$incoming does not hold this run's bundle: run this without --swap first"
	receive_ verify
	# The staging swap (the owner, 2026-11-02): the slow restore runs beside the served tables
	# first, while the beta serves; the tile links and the rename then follow within seconds.
	# The api and worker are never stopped.
	note "staging the new database tables beside the served ones (the beta keeps serving)"
	receive_ db --update-data --stage-only ||
		die "staging the database failed; nothing served has changed. Look at the error above, then run --swap again"
	note "installing the graphs (each one's old build stays as \`previous\`)"
	sudo_receive files
	if ! sudo_receive db --update-data; then
		die "db --update-data failed. If it said \"the swap is committed\" above, the beta serves the new tables: restart the routers by hand (${routers[*]}), then \`$bcompose up -d --force-recreate\` each trail router whose tiles are here, \`sync_upstreams\` and the stress-tile pre-draw. Otherwise its swap rolled back in one transaction, so the database is as it was and the beta still serves it; the new graphs are installed (rollback A puts the old ones back), or run --swap again"
	fi
	# One at a time, so only one ride type is briefly unanswered at once; the api plans a ride
	# whose router does not answer on the standard graph meanwhile (while the standard router
	# itself restarts, Default rides fail for those few seconds).
	# The next one restarts only once this one answers its /status (asked from the api's
	# container, on the compose network), or after CLOUD_ROUTER_WAIT_S at most.
	note "restarting the routers one at a time so they serve the new graphs"
	router_wait=${CLOUD_ROUTER_WAIT_S:-180}
	[[ $router_wait =~ ^[0-9]+$ ]] || die "CLOUD_ROUTER_WAIT_S is a number of seconds ('$router_wait')"
	for router in "${routers[@]}"; do
		"$bcompose" restart "$router"
		start=$SECONDS  # the clock, not a count of sleeps: each probe takes time of its own
		# shellcheck disable=SC2016 # python's, not the shell's
		until "$bcompose" exec -T api python3 -c 'import sys, urllib.request; urllib.request.urlopen(sys.argv[1], timeout=3)' "http://$router:8002/status" </dev/null >/dev/null 2>&1; do
			if [ $((SECONDS - start)) -ge "$router_wait" ]; then
				note "WARNING: $router does not answer $((SECONDS - start))s after its restart; going on with the next. Look at: $bcompose logs --tail 50 $router"
				break
			fi
			sleep 3
		done
	done
	# The trail routers (Mountain Bike's, Gravel and Mountain Goat's): started, or recreated onto the
	# new build, whenever their tiles are here. A restart alone never starts one that is not running,
	# and without them the api plans those rides on the standard graph (`mtb.limited` no_mtb_graph).
	# Road Bike's two routers start only with room for their startup peak, the agent's own gate
	# (scripts/beta/auto-release.sh, RM_CD_PAVED_MIN_MIB): available memory plus what this
	# project's running containers hold. A running one is recreated whatever the reading.
	paved_min_mib=${RM_CD_PAVED_MIN_MIB:-10748}
	case "$paved_min_mib" in '' | *[!0-9]*) die "RM_CD_PAVED_MIN_MIB must be a whole number of MiB" ;; esac
	paved_room_mib() {
		local avail ids held=0
		avail=$(awk '/^MemAvailable:/ {print int($2 / 1024)}' "${CLOUD_MEMINFO:-/proc/meminfo}")
		[ -n "$avail" ] || return 1
		ids=$("$bcompose" ps -q </dev/null) || return 1
		if [ -n "$ids" ]; then
			# shellcheck disable=SC2086 # one argument per container id
			held=$(timeout 30 "$DOCKER" stats --no-stream --format '{{.MemUsage}}' $ids </dev/null |
				awk '{ v = $1; u = v; sub(/^[0-9.]+/, "", u); sub(/[A-Za-z]+$/, "", v)
					f = (u == "GiB") ? 1024 : (u == "MiB") ? 1 : (u == "KiB") ? 1 / 1024 : (u == "B") ? 1 / 1048576 : 0
					s += v * f } END { print int(s) }') || return 1
		fi
		printf '%s\n' "$((avail + ${held:-0}))"
	}
	trail=() trail_rc=0
	for variant in offroad mtb paved paved-weekend; do
		[ -L "$data_root/tiles/$variant/current" ] || continue
		if { [ "$variant" = paved ] || [ "$variant" = paved-weekend ]; } &&
			[ -z "$("$bcompose" ps -q --status running "valhalla-$variant" </dev/null 2>/dev/null)" ]; then
			if ! { room=$(paved_room_mib) && [ "$room" -ge "$paved_min_mib" ]; }; then
				note "WARNING: valhalla-$variant left stopped: ${room:-unknown} MiB of the $paved_min_mib it needs (available plus what this project's containers hold); start it once there is room: $bcompose up -d valhalla-$variant"
				continue
			fi
		fi
		trail+=("valhalla-$variant")
	done
	if [ "${#trail[@]}" -gt 0 ]; then
		note "starting the trail routers on the new graphs: ${trail[*]}"
		"$bcompose" up -d --force-recreate "${trail[@]}" || trail_rc=1
		# `up` can answer 0 and still leave one only created; each must be running.
		for router in "${trail[@]}"; do
			[ -n "$("$bcompose" ps -q --status running "$router" </dev/null 2>/dev/null)" ] || trail_rc=1
		done
		[ "$trail_rc" = 0 ] ||
			note "WARNING: a trail router did not start; Mountain Bike, Gravel, Mountain Goat and Road Bike stay on the standard graph until: $bcompose up -d --force-recreate ${trail[*]}"
	fi
	# The settings rows the api serves each variant by, written from the links `files` moved
	# (receive-data.sh runs it too, when the api is up; run again here, it changes nothing).
	"$bcompose" exec -T api ./manage.py sync_upstreams </dev/null ||
		note "WARNING: sync_upstreams failed; run it once the api is up: $bcompose exec -T api ./manage.py sync_upstreams"
	# Warmed on the new graphs before the smoke test and the pre-draw (scripts/beta/warm-routers.sh:
	# each router this swap restarted or started, its tiles.tar read on the host, outside its small
	# cap, then one short route). After sync_upstreams, so the api the warm-up route goes through
	# already names the new builds. It always answers 0: a router not warmed is warmed by its
	# first rider.
	warm_sh=${CLOUD_WARM:-$live_dir/scripts/beta/warm-routers.sh}
	if [ -x "$warm_sh" ]; then
		note "warming the routers on the new graphs"
		RM_WARM_COMPOSE=$bcompose "$warm_sh" --data "$data_root" "${routers[@]}" ${trail[@]+"${trail[@]}"} </dev/null || true
	else
		note "no $warm_sh here; the routers are not warmed"
	fi
	note "drawing the stress tiles again, in the background: $beta_state/predraw.log"
	mkdir -p "$beta_state"
	# Not holding the deploy lock (fd 8) for the pre-draw's hour.
	# shellcheck disable=SC2016 # $1 and $? are the inner shell's
	( umask 077; exec 8>&-; setsid nohup sh -c '"$1" exec -T worker ./manage.py predraw_stress_tiles; echo "predraw exit $?"' \
		sh "$bcompose" </dev/null >"$beta_state/predraw.log" 2>&1 & )
	# The api and the routers take a while to come up; the smoke test only reads.
	tries=${CLOUD_SMOKE_TRIES:-20} smoke_rc=0
	until "$smoke" --local; do
		tries=$((tries - 1))
		if [ "$tries" -le 0 ]; then
			note "WARNING: the local smoke test still fails. The data is installed; look at it before the testers do"
			smoke_rc=1
			break
		fi
		note "the smoke test failed; the app may still be starting, so trying again"
		sleep "${CLOUD_SMOKE_WAIT_S:-15}"
	done
	if [ "$trail_rc" != 0 ]; then
		# Not "installed": a caller that goes on to resume deployment must stop here.
		note "a trail router is not running (the WARNING above). Start it, run $smoke --local --trails, then resume continuous deployment"
		# Exit 3 says the map is good and only a router needs starting; with the local smoke
		# test failing too, the map itself may be bad (exit 1).
		[ "$smoke_rc" = 0 ] || exit 1
		exit 3
	fi
	note "installed. Wait for \"predraw exit 0\" in $beta_state/predraw.log, run $smoke --public,"
	note "then resume continuous deployment if it was paused: \"$beta_state/cd/bin/auto-release.sh\" resume"
	exit "$smoke_rc"
fi

[ -n "$stage" ] || stage="$HOME/cloud-runs/$run/out"
# Checked before anything is created, so a mistaken --stage never writes into DATA_ROOT.
stage=$(realpath -m "$stage")
case "$stage/" in
	"$(realpath -m "$data_root")"/* | "$(realpath -m "$live_dir")"/*)
		die "--stage $stage is inside DATA_ROOT or the checkout; put it elsewhere" ;;
esac
mkdir -p "$stage"
manifest() { sed -n "s/^$1=//p" "$stage/MANIFEST.txt" | tail -n1; }
read_manifest() {
	build=$(manifest build)
	read_at=$(manifest read_at)
	commit=$(manifest commit)
	[[ "$build" =~ ^[0-9]{8}T[0-9]{6}Z(-[0-9]+)?$ ]] || die "MANIFEST.txt names no build id"
	[[ "$read_at" =~ ^[0-9]{8}T[0-9]{6}Z$ ]] || die "MANIFEST.txt names no read_at"
}
import_cmd() {
	compose exec -T rebuild ./manage.py import_cloud_build "$build" --overrides-read-at "$read_at" "$@" </dev/null
}

if [ "$swap" = 1 ]; then
	[ -f "$stage/MANIFEST.txt" ] || die "nothing installed from $run yet: run this without --swap first"
	read_manifest
	[ "$(cat "$stage/installed" 2>/dev/null)" = "$build" ] ||
		die "the install of $build did not finish: run this without --swap first"
	note "swapping in build $build"
	import_cmd --confirm ${extra[@]+"${extra[@]}"}
	note "restarting the routers so they serve the new graphs"
	compose restart valhalla-standard valhalla-no-trail valhalla-ebike valhalla-weekend
	for router in valhalla-offroad valhalla-mtb valhalla-paved valhalla-paved-weekend; do
		if [ -n "$(compose --profile offroad ps -q "$router" 2>/dev/null)" ]; then
			compose --profile offroad restart "$router"
		else
			note "$router is not running here, so its ride types plan on the standard graph; start it with \`docker compose --profile offroad up -d --no-deps --no-build $router\` if this host has the memory"
		fi
	done
	note "drawing the stress tiles again"
	compose exec -T api python manage.py predraw_stress_tiles </dev/null
	note "done. Now the post-swap closure probes (OPERATIONS.md, \"Bicycle closures in the tiles\", step 3)."
	note "to undo: docker compose exec -T rebuild ./manage.py rollback_rebuild, then the same with --confirm, then restart the routers"
	exit 0
fi

# --- 1. pre-flight (before the download) -------------------------------------------------
# The owner's format: each check numbered, sudo asked for among them, a log of the run kept
# beside the run's other files, and PASSED or FAILED with that log at the end.
sf_begin import-result 6
sf_log_to "$HOME/cloud-runs/$run/logs/import-result-$(date -u +%Y%m%dT%H%M%SZ).log"
trap 'sf_finish $?' EXIT
sf_test "the result in $url/out/ is finished (SHA256SUMS, MANIFEST.txt, every graph)"
listing=$(aws_ s3 ls "$url/out/") || die "cannot read $url/out/: signed in? the right run?"
s3_size() { awk -v n="$1" '$4 == n { print $3 }' <<<"$listing" | tail -n1; }
[ -n "$(s3_size SHA256SUMS)" ] || die "$url/out/ has no SHA256SUMS: the box did not finish its upload"
aws_ s3 cp "$url/out/MANIFEST.txt" "$stage/MANIFEST.txt" --only-show-errors ||
	die "$url/out/ has no MANIFEST.txt: the box did not finish its upload"
read_manifest
for variant in standard no-trail ebike weekend offroad mtb paved paved-weekend; do
	[ -n "$(s3_size "tiles-$variant.tar")" ] || die "the result has no tiles-$variant.tar"
done
sf_pass
note "build $build, made from commit $commit with the database as of $read_at"
# safe.directory: run as root (or another user) on the owner's checkout, git otherwise
# refuses it as "dubious ownership" and this reads as "not a git checkout".
sf_test "this checkout is on the commit the box built"
here_commit=$("$GIT" -c safe.directory="$live_dir" -C "$live_dir" rev-parse HEAD) ||
	die "$live_dir is not a git checkout"
if [ "$here_commit" != "$commit" ]; then
	[ "$allow_mismatch" = 1 ] || die "the box built $commit and this checkout is on $here_commit; deploy that commit first, or pass --allow-sha-mismatch"
	note "WARNING: built from $commit, this checkout is on $here_commit (--allow-sha-mismatch)"
fi
sf_pass
sf_test "no rebuild is queued or running here"
in_flight=$(psql_ "SELECT string_agg(id || ' ' || status, ', ') FROM procrastinate_jobs WHERE task_name = 'weekly_rebuild' AND status IN ('todo', 'doing')")
[ -z "$in_flight" ] || die "a rebuild is in flight here (job $in_flight); let it finish first"
sf_pass
installed=0
if [ "$(cat "$stage/installed" 2>/dev/null)" = "$build" ] &&
	[ "$(psql_ "SELECT to_regclass('staging.segment') IS NOT NULL")" = t ]; then
	installed=1
fi
sf_test "nothing here is in the way of build $build (a staging schema, a graph link naming it)"
if [ "$installed" = 1 ]; then
	note "build $build is already installed; going straight to the dry run"
else
	[ "$(psql_ "SELECT to_regnamespace('staging') IS NULL")" = t ] ||
		die "a staging schema already exists here (left by a rebuild that did not swap, or an install that stopped). If you are sure nothing needs it: docker compose exec -T postgis psql -U $pguser -d $pgdb -c 'DROP SCHEMA staging CASCADE', then run this again"
	for variant in standard no-trail ebike weekend offroad mtb paved paved-weekend; do
		for link in current previous; do
			[ "$($SUDO readlink "$data_root/tiles/$variant/$link" 2>/dev/null)" != "$build" ] ||
				die "$variant's $link link already names $build; it was swapped in before"
		done
	done
fi
sf_pass
# Sizes from the bucket's listing, so a full disk is found before hours of download.
sf_test "room on disk for the download (--stage) and the graphs (DATA_ROOT/tiles)"
# Listed whole (subfolders too: the download takes everything under out/), by each object's key.
want=0
everything=$(aws_ s3 ls --recursive "$url/out/") || die "cannot list $url/out/"
prefix=${url#s3://}
prefix="${prefix#*/}/out/"
while read -r _ _ size key; do
	name=${key#"$prefix"}
	[ -n "$name" ] && [ "$name" != "$key" ] || continue
	# Once a build is installed its graph tars are not downloaded again.
	if [ "$installed" = 1 ]; then case "$name" in tiles-*.tar) continue ;; esac; fi
	[ -e "$stage/$name" ] || want=$((want + size))
done <<<"$everything"
free=$(df -B1 --output=avail "$stage" | tail -n1 | tr -d ' ')
[ "$free" -gt $((want + want / 10)) ] ||
	die "$stage has $((free / 1073741824)) GB free and the download needs $((want / 1073741824)) GB and a margin; make room first (old runs' files under ~/cloud-runs)"
if [ "$installed" = 0 ]; then
	need=0
	for variant in standard no-trail ebike weekend offroad mtb paved paved-weekend; do
		need=$((need + $(s3_size "tiles-$variant.tar")))
		# A directory left by an unpack that stopped is removed before unpacking again.
		if [ -d "$data_root/tiles/$variant/$build" ]; then
			need=$((need - $($SUDO du -sb "$data_root/tiles/$variant/$build" | cut -f1)))
		fi
	done
	free=$(df -B1 --output=avail "$data_root/tiles" | tail -n1 | tr -d ' ')
	[ "$free" -gt $((need + need / 10)) ] ||
		die "$data_root/tiles has $((free / 1073741824)) GB free and the graphs need $((need / 1073741824)) GB and a margin; make room first"
fi
sf_pass
sf_test "sudo, for the graphs' files under DATA_ROOT"
sf_sudo_first "the graphs' files under DATA_ROOT" || die "sudo was not given; nothing was downloaded or installed"
sf_pass

# --- 2. download -------------------------------------------------------------------------
note "downloading $url/out/ to $stage"
rm -f "$stage/SHA256SUMS"
# sync, so a second run downloads only what changed; once a build is installed its graph
# tars are not needed again (and --remove-tars may have deleted them).
skip=()
[ "$installed" = 0 ] || skip=(--exclude 'tiles-*.tar')
aws_ s3 sync "$url/out/" "$stage/" ${skip[@]+"${skip[@]}"} --only-show-errors
[ -s "$stage/SHA256SUMS" ] || die "$url/out/ has no SHA256SUMS: the box did not finish its upload"
if [ ${#skip[@]} -gt 0 ]; then
	(cd "$stage" && sha256sum --quiet --ignore-missing -c SHA256SUMS)
else
	(cd "$stage" && sha256sum --quiet -c SHA256SUMS)
fi || die "a file in $stage does not match SHA256SUMS; download it again"
checked=$build
read_manifest
[ "$build" = "$checked" ] || die "$url/out/ changed during the download (build $checked, now $build); run this again"

# --- 3. safety dump ----------------------------------------------------------------------
# Like every other plain copy of the database, these leave within a week: earlier runs' safety
# dumps older than 6.5 days are deleted on every import, whether or not it takes one.
while IFS= read -r -d '' old; do
	rm -f -- "$old" && note "deleted an earlier run's safety dump, over 6.5 days old: $old"
done < <(find "$HOME/cloud-runs" "$stage" -maxdepth 3 -type f -name 'before-import-*.dump' \
	-mmin +9360 -print0 2>/dev/null)
if [ "$installed" = 0 ] && [ "$safety" = 1 ]; then
	dump="$stage/before-import-$(date -u +%Y%m%dT%H%M%SZ).dump"
	note "safety dump of the database to $dump"
	# The same tables left out as the nightly backup (config.procrastinate.BACKUP_EXCLUDED_TABLES):
	# sessions, client addresses and riders' Garmin and Wahoo tokens do not belong in a file that
	# sits in a home folder.
	(umask 077 && compose exec -T postgis pg_dump -U "$pguser" -d "$pgdb" -Fc \
		--exclude-table-data='*.cached_membership' --exclude-table-data='*.app_session' \
		--exclude-table-data='*.django_session' --exclude-table-data='*.rate_limit_window' \
		--exclude-table-data='*.stress_tile_cache' --exclude-table-data='*.bikeshare_feed_cache' \
		--exclude-table-data='*.signed_out_send' --exclude-table-data='*.garmin_link' \
		--exclude-table-data='*.wahoo_link' \
		</dev/null >"$dump")
fi

# --- 4. install --------------------------------------------------------------------------
if [ "$installed" = 0 ]; then
	note "unpacking the graphs under $data_root/tiles"
	for variant in standard no-trail ebike weekend offroad mtb paved paved-weekend; do
		# Neither link names it (checked above), so a directory here is an unpack that stopped.
		$SUDO rm -rf "${data_root:?}/tiles/$variant/$build"
		$SUDO tar -C "$data_root/tiles" --numeric-owner -xf "$stage/tiles-$variant.tar"
	done
	note "restoring the box's segment table as the staging schema"
	compose exec -T postgis pg_restore --no-owner -U "$pguser" -d "$pgdb" <"$stage/staging.dump" ||
		die "pg_restore did not exit 0. Nothing is served from staging; drop it (docker compose exec -T postgis psql -U $pguser -d $pgdb -c 'DROP SCHEMA staging CASCADE') and run this again"
	echo "$build" >"$stage/installed"
	if [ "$remove_tars" = 1 ]; then
		rm -f "$stage"/tiles-*.tar
	fi
fi

# --- 5. dry run --------------------------------------------------------------------------
# The box's reports, for Review's queues: unpacked again on every run (a re-run after a stopped
# one, or a newer download), and none at all where this build sent none, so a queue read from
# a report says "No report from this build" rather than showing another build's.
$SUDO rm -rf "${data_root:?}/rebuild/cloud-reports/$build"
if [ -f "$stage/reports.tar" ]; then
	$SUDO mkdir -p "$data_root/rebuild/cloud-reports/$build"
	$SUDO tar -C "$data_root/rebuild/cloud-reports/$build" --numeric-owner -xf "$stage/reports.tar"
fi
# The build's own clipped OSM extract, for the after-build steps (OPERATIONS.md, "After a
# rebuild"): DATA_ROOT/rebuild/cloud-extracts/<build>/source.osm.pbf. Older runs sent none.
# Only this build's copy is kept: earlier builds' extracts are removed.
$SUDO rm -rf "${data_root:?}/rebuild/cloud-extracts"
if [ -f "$stage/extract.tar" ]; then
	$SUDO mkdir -p "$data_root/rebuild/cloud-extracts/$build"
	$SUDO tar -C "$data_root/rebuild/cloud-extracts/$build" --numeric-owner -xf "$stage/extract.tar"
	note "the build's OSM extract: $data_root/rebuild/cloud-extracts/$build/source.osm.pbf"
	if [ "$remove_tars" = 1 ]; then rm -f "$stage/extract.tar"; fi
fi
# The box's extras, each named on MANIFEST.txt's extras= line and checked against SHA256SUMS
# above. A failure here is a warning: the graphs never wait on them.
for extra_file in $(manifest extras); do
	[[ "$extra_file" =~ ^[a-z0-9][a-z0-9.-]*$ ]] || die "MANIFEST.txt names an odd extra: $extra_file"
	[ -f "$stage/$extra_file" ] || die "the result names $extra_file, which is not in $stage; run this again"
done
# New elevation tiles (a new area's): only added, never over a tile here; routers read them
# after the swap's restart.
if [ -f "$stage/elevation-new.tar" ]; then
	if ! members=$(tar -tf "$stage/elevation-new.tar"); then
		note "WARNING: could not read elevation-new.tar; not unpacked"
	elif grep -qv '^elevation/[A-Za-z0-9._/-]*$' <<<"$members" || grep -qF .. <<<"$members"; then
		note "WARNING: elevation-new.tar holds a file outside elevation/; not unpacked"
	else
		# The tar holds files only: a folder it adds would be root's, and the rebuild (uid
		# 10001) could not write the next tile there. Each new folder takes elevation/'s owner.
		new_dirs=()
		while IFS= read -r dir; do
			$SUDO test -e "$data_root/$dir" || new_dirs+=("$data_root/$dir")
		done < <(xargs -n1 dirname <<<"$members" | LC_ALL=C sort -u)
		if $SUDO tar -C "$data_root" --numeric-owner --skip-old-files -xf "$stage/elevation-new.tar"; then
			[ "${#new_dirs[@]}" = 0 ] || $SUDO chown --reference="$data_root/elevation" "${new_dirs[@]}" ||
				note "WARNING: could not give the new elevation folders elevation/'s owner: ${new_dirs[*]}"
			note "added the box's new elevation tiles to $data_root/elevation (tiles here are kept)"
			if [ "$remove_tars" = 1 ]; then rm -f "$stage/elevation-new.tar"; fi
		else
			note "WARNING: could not unpack elevation-new.tar into $data_root/elevation"
		fi
	fi
fi
# Climbs, intervals and the places files, built on the box: unpacked (again on every run) for
# the data PR, which copies them into the checkout (OPERATIONS.md, "Rebuilding on the cloud box").
rm -rf "$stage/after-build"
if [ -f "$stage/after-build.tar" ]; then
	if mkdir -p "$stage/after-build" && tar -C "$stage/after-build" -xf "$stage/after-build.tar"; then
		note "built on the box, for the data PR (copy from the checkout):"
		[ ! -f "$stage/after-build/climbs.json" ] ||
			note "  cp $stage/after-build/climbs.json frontend/src/climb-data/climbs.json"
		[ ! -f "$stage/after-build/intervals.json" ] ||
			note "  cp $stage/after-build/intervals.json frontend/src/interval-data/intervals.json"
		if [ -d "$stage/after-build/places" ]; then
			while IFS= read -r rel; do
				note "  cp $stage/after-build/places/$rel $rel"
			done < <(cd "$stage/after-build/places" && find . -type f -printf '%P\n' | LC_ALL=C sort)
		fi
		[ ! -f "$stage/after-build/places-report.txt" ] ||
			note "  the places report (read its CHECK lines first): $stage/after-build/places-report.txt"
		if [ "$remove_tars" = 1 ]; then rm -f "$stage/after-build.tar"; fi
	else
		note "WARNING: could not unpack after-build.tar into $stage/after-build"
	fi
fi
review=()
if [ -d "$data_root/rebuild/cloud-reports/$build/reports" ]; then
	review=(--review-reports-dir "cloud-reports/$build/reports")
fi
import_cmd ${review[@]+"${review[@]}"} ${extra[@]+"${extra[@]}"}
note "installed. Nothing served has changed. To swap it in: scripts/cloud/import-result.sh --swap $url"
