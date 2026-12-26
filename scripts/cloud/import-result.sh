#!/usr/bin/env bash
# Brings a cloud rebuild's result home and swaps it in. Run at home, from the live stack's
# checkout. Pairs with scripts/cloud/send-inputs.sh and scripts/cloud/box-rebuild.sh;
# docs/OPERATIONS.md, "Rebuilding on the cloud box".
#
#   scripts/cloud/import-result.sh [options] RUN_URL          install, then a dry run
#   scripts/cloud/import-result.sh [options] --swap RUN_URL   the swap, then the routers
#   scripts/cloud/import-result.sh --preflight-only [options] RUN_URL   step 1's checks alone
#   scripts/cloud/import-result.sh --beta [options] RUN_URL   on the beta server (below)
#   scripts/cloud/import-result.sh --approve-beta RUN_URL     at home: the owner's go for the beta
#
#   RUN_URL   the same s3://<bucket>/rebuild-checkpoints/transfer/<run> as the other two
#
# Without --swap (changes nothing that is served):
#   1. checks first, each a numbered "Test N of 6" line, from the run's MANIFEST.txt and the
#      bucket's listing: the result is finished; the box built the commit this checkout is on
#      (or --allow-sha-mismatch); no rebuild is queued or running here; there is no staging
#      schema and no graph is serving or keeping the box's build id; there is room for the
#      download in --stage, the graphs under DATA_ROOT/tiles, the safety dump and the staging
#      restore, summed for each disk they share (on WSL usually one); then sudo, asked for once
#      and kept fresh. --preflight-only stops here, having downloaded and changed nothing. The run's output is kept in ~/cloud-runs/<run>/logs/, and its last
#      line says PASSED or FAILED and names that log
#   2. downloads RUN_URL/out/ to --stage and checks every file against SHA256SUMS; and
#      RUN_URL/notes/ (box-rebuild.sh --notes) to --stage/notes when it has its SHA256SUMS,
#      checked the same way (a failure there a warning)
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
#      DATA_ROOT/rebuild/cloud-extracts/<build>, for the after-build steps (the served build's
#      stays there too). New elevation
#      tiles (elevation-new.tar) are added under DATA_ROOT/elevation, never over a tile here,
#      and the files built on the box (after-build.tar: climbs, intervals, places) are unpacked
#      to --stage/after-build, with the cp lines for the data PR. A place search index built
#      on the box (photon.tar, --photon) is unpacked to DATA_ROOT/photon.next once its Photon
#      image is the one compose.yaml serves and its boxes are this deployment's
#      (RM_COVERAGE_AREAS, compared as numbers); the topo lines (contours.pmtiles, --contours)
#      wait in --stage for the swap
# The swap says how many changed roads have no ruling yet; it does not wait for them.
# Run it again after a failure and it carries on: a build directory left by an unpack
# that stopped is unpacked again, and once step 4 has finished it goes straight to step 5.
#
# The second stage, --swap: `import_cloud_build --confirm` (the rebuild's own swap;
# `rollback_rebuild` undoes it), then restarts the routers and draws the stress tiles
# again, as after any rebuild. It also installs the box's extras: the topo lines copied in
# as basemap/.contours.pmtiles.part and renamed over contours.pmtiles (the old one kept as
# DATA_ROOT/contours.pmtiles.previous, outside basemap/ so ship-data.sh never sends it), and
# the place search index: photon stopped, photon -> photon.prev, photon.next -> photon, then
# `up -d --force-recreate photon` (a plain `up -d` keeps serving the old folder) and test
# searches, each place found checked to be inside the map's boxes. Each is a warning when it
# fails. Then run the post-swap closure probes (OPERATIONS.md,
# "Bicycle closures in the tiles", step 3). Options after `--` go to import_cloud_build,
# e.g. `--swap RUN_URL -- --accept-later-overrides`.
#
# On the beta server (--beta), for a run the box made with --beta-bundle: the beta's own
# "New data only" update (docs/BETA-RUNBOOK.md), with S3 in place of ship-data.sh's rsync.
#   Without --swap: downloads RUN_URL/beta/ to --incoming and runs receive-data.sh verify.
#   The download replaces whatever bundle --incoming held (home's or an earlier run's): files
#   beta/ does not hold are deleted, and any whose time differs is downloaded again.
#   Four numbered checks come first: the bundle is whole; it was built at this checkout's commit;
#   its areas (a new one: this release knows it, and its elevation tiles and base map come too);
#   room for the download, the install and the database copy, in GB. A download that drops is
#   tried again and keeps every finished file; a file that fails its checksum is fetched once
#   more. It needs no sudo, touches nothing under DATA_ROOT, and ends with its size and speed.
#   The box's topo lines and place search index, when it made them, are downloaded from
#   RUN_URL/out/ to <incoming>.box-extras and checked against out/SHA256SUMS.
#   With --swap: refuses unless the owner's go (--approve-beta, below) names this run's bundle
#   and says home's ratings did not change after the box read them (or --accept-later-overrides),
#   or --go gives this bundle's code; refuses a map older than the one served (--allow-older-map),
#   and unless what is in --incoming was downloaded from this run, and,
#   where continuous deployment is installed, unless it is paused with no pass running and
#   no deploy left half done. Nor near the nightly backup or during a pre-draw, unless this map's
#   graphs are in already. Then receive-data.sh verify, `db --update-data --stage-only`
#   (the bundle's live tables restored beside the served ones while the beta serves), the topo
#   lines and the place search index as the swap at home does (sudo),
#   `files` (sudo; each graph's old build stays as `previous`), `db --update-data` (sudo;
#   after its own safety dump, one short transaction renames the staged tables in; resets
#   override and junction_override to home's and empties the beta's stress_edit history, as
#   every data update does; the api and worker are never stopped), restarts the four routers
#   one at a time (and starts the trail
#   routers whose tiles are there, then writes the settings rows: sync_upstreams, then warms
#   them: scripts/beta/warm-routers.sh). For a map with a new area (--set-areas) it then writes
#   the map's areas to .env's RM_COVERAGE_AREAS and starts the api and worker again (away for
#   about 40 seconds), putting the old areas back if the api does not come up. It asks the
#   all-way stops again (mark_all_way_stops --again), starts the
#   stress-tile pre-draw in the background, and runs the local smoke test, retried while the
#   app and routers start. Then run smoke-test.sh --public yourself. Rollback is the
#   runbook's (rollback A for the tiles, the pre-update dump for the database).
#   Which areas each build was made for is kept in <state>/map-areas, for rollback-map.
#   With --swap --no-sudo: for a caller that may not use sudo. The owner first pastes one line,
#   --root-wait (the download prints it): it asks for his password, starts a job as root that
#   waits, and gives the window back. The swap signals the job when the staging is done; the job
#   does only the topo lines, the place search index and `files`. The rest needs no sudo.
#   It holds the deploy agent's lock from its checks to its end, so the router timer
#   (restart-routers.sh) never restarts a router under it. It exits 3, without its
#   "installed." line, when a trail router it started is not running: start that router and
#   run smoke-test.sh --local --trails before resuming deployment.
#
# The owner's go for the beta (--approve-beta, at home, after the install and dry run above):
# writes RUN_URL/beta-go.txt with the run, build, the sha256 of beta/'s MANIFEST.txt and
# SHA256SUMS, and home's ratings now (scripts/cloud/ratings-fingerprint.sql) against the launch's
# (in/MANIFEST.txt's ratings=, or else read_at). The command is the go; it asks nothing.
#
# Options:
#   --beta                  the beta server's mode (above)
#   --check-go              --beta: check the owner's go against RUN_URL/beta/, and that the map
#                           is not older than the one served, and stop
#   --go CODE               --beta: the approval code on the box's change report, in place of
#                           beta-go.txt. It cannot tell whether home's ratings changed after the
#                           box read them, so it needs --accept-later-overrides too
#   --allow-older-map       --beta: swap even though the map is older than the one served, or one
#                           of the two builds cannot be read
#   --accept-later-overrides  --beta: swap even though home's ratings changed after the box
#                           read them (at home it goes after --, to import_cloud_build)
#   --set-areas             --beta: this map has a new area and the beta is to serve it: --swap
#                           writes the map's areas to .env. Without it such a map is refused
#   --no-sudo               --beta --swap: hand the root steps to the waiting job (above)
#   --root-wait             --beta, run with sudo, after the download: start that job. It waits
#                           12 hours at most; echo stop > <state>/map-files.go ends it sooner
#   --junction-ratings      --beta --swap: the bundle's rated junctions too, which change riders'
#                           routes; without it the beta keeps its own (receive-data.sh)
#   --incoming DIR          --beta: where the bundle is downloaded [$RM_INCOMING]
#   --state DIR             --beta: the runbook's state directory [$RM_STATE, or
#                           ~/routemaker-beta-state]
#   --live-dir DIR          the live stack's checkout: compose.yaml and .env [this repository]
#   --stage DIR             where the result is downloaded [~/cloud-runs/<run>/out]
#   --profile NAME          the AWS CLI profile (`aws login --remote --profile NAME` first)
#   --swap                  the second stage above, after an install and its dry run
#   --preflight-only        step 1's numbered checks, then stop: nothing downloaded or changed
#   --no-safety-dump        skip step 3 (rollback_rebuild still works without it)
#   --remove-tars           delete the downloaded tars once they are unpacked
#   --allow-sha-mismatch    install a build made from another commit than this checkout's
#                           (with --beta, passed to receive-data.sh)
#   --allow-other-areas     --swap: swap in a build made for other areas than .env's
#                           RM_COVERAGE_AREAS (a trial sent with send-inputs.sh --areas), or one
#                           whose in/MANIFEST.txt cannot be read. Without
#                           it such a build installs (staging, for rating) but is never swapped
#   -h, --help
# Environment (for tests): CLOUD_AWS [aws], CLOUD_DOCKER [docker], CLOUD_SUDO [sudo],
# CLOUD_GIT [git], CLOUD_RECEIVE, CLOUD_BETA_COMPOSE, CLOUD_SMOKE [the scripts/beta/ ones],
# CLOUD_WARM [scripts/beta/warm-routers.sh], CLOUD_MEMINFO [/proc/meminfo, the --beta router
# gate's], RM_CD_PAVED_MIN_MIB [11004],
# CLOUD_SMOKE_TRIES [20], CLOUD_SMOKE_WAIT_S [15], CLOUD_ROUTER_WAIT_S [180, the longest wait for a restarted router to answer],
# CLOUD_PHOTON_WAIT_S [300, the longest wait for a recreated photon to answer],
# CLOUD_SYNC_TRIES [10], CLOUD_SYNC_WAIT_S [30], CLOUD_API_WAIT_S [300], CLOUD_NOW_HM [the UTC time
# now, HHMM], CLOUD_ROOT_DIR [/run/routemaker-map-files], CLOUD_ROOT_WAIT_S [43200].
set -Eeuo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=scripts/lib/script-format.sh
. "$here/../lib/script-format.sh"
die() { sf_fail_open; echo "import-result: $*" >&2; exit 2; }
note() { echo "import-result: $*"; }
live_dir=$(cd "$here/../.." && pwd)
stage="" profile="" swap=0 preflight=0 safety=1 allow_mismatch=0 remove_tars=0 url="" extra=()
beta=0 incoming=${RM_INCOMING:-} beta_state=${RM_STATE:-$HOME/routemaker-beta-state}
approve=0 check_go=0 accept_late=0 junction_opt=() go_code="" allow_older=0 allow_areas=0
set_areas=0 no_sudo=0 root_wait=0 root_job=0
given=("$@")
while [ $# -gt 0 ]; do
	case "$1" in
		--live-dir) [ $# -ge 2 ] || die "$1 needs a value"; live_dir=$2; shift 2 ;;
		--stage) [ $# -ge 2 ] || die "$1 needs a value"; stage=$2; shift 2 ;;
		--profile) [ $# -ge 2 ] || die "$1 needs a value"; profile=$2; shift 2 ;;
		--swap) swap=1; shift ;;
		--preflight-only) preflight=1; shift ;;
		--no-safety-dump) safety=0; shift ;;
		--allow-sha-mismatch) allow_mismatch=1; shift ;;
		--remove-tars) remove_tars=1; shift ;;
		--beta) beta=1; shift ;;
		--approve-beta) approve=1; shift ;;
		--check-go) check_go=1; shift ;;
		--accept-later-overrides) accept_late=1; shift ;;
		--go)
			[ $# -ge 2 ] || die "$1 needs a value"
			go_code=${2,,}
			[[ "$go_code" =~ ^[0-9a-f]{12}$ ]] || die "--go takes the 12-character approval code from the change report, not '$2'"
			shift 2 ;;
		--allow-older-map) allow_older=1; shift ;;
		--allow-other-areas) allow_areas=1; shift ;;
		--set-areas) set_areas=1; shift ;;
		--no-sudo) no_sudo=1; shift ;;
		--root-wait) root_wait=1; shift ;;
		--root-job) root_job=1; shift ;; # internal: the waiting job --root-wait starts
		--junction-ratings) junction_opt=(--junction-ratings); shift ;;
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
[ "$preflight" = 0 ] || [ "$approve$beta$swap" = 000 ] ||
	die "--preflight-only is the install's checks, without --swap, --beta or --approve-beta"
[ "$approve" = 0 ] || [ "$beta$swap" = 00 ] || die "--approve-beta runs at home, without --beta or --swap"
[ "$beta" = 1 ] || [ "$check_go$accept_late" = 00 ] ||
	die "--check-go and --accept-later-overrides are --beta's (at home: --swap RUN_URL -- --accept-later-overrides)"
[ "$beta" = 1 ] || [ "$go_code$allow_older" = 0 ] || die "--go and --allow-older-map are --beta's"
[ "$beta" = 1 ] || [ ${#junction_opt[@]} = 0 ] || die "--junction-ratings is --beta's (home has its ratings already)"
[ "$beta" = 1 ] || [ "$set_areas$no_sudo$root_wait$root_job" = 0000 ] || die "--set-areas, --no-sudo and --root-wait are --beta's"
[ "$no_sudo" = 0 ] || [ "$swap" = 1 ] || die "--no-sudo goes with --beta --swap (the download needs no sudo)"
[ "$root_wait$root_job" = 00 ] || [ "$swap$check_go" = 00 ] || die "--root-wait goes without --swap: run it first, with sudo"
[ "$swap" = 1 ] || [ "$allow_areas" = 0 ] || die "--allow-other-areas is --swap's: an install without --swap serves nothing"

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
# A swap serves the build, so its areas (in/MANIFEST.txt's areas=, which send-inputs.sh --areas
# can set apart from .env) must be the ones this deployment serves. A run whose in/MANIFEST.txt
# names no areas (sent before areas existed) built the home area alone; one that cannot be read
# says nothing about its areas, so the swap stops.
# Sets `built` to the areas the run was built for: from file $1 when it is there, else from
# in/MANIFEST.txt. Fails when that cannot be read.
read_built_areas() {
	local sent
	if [ -s "${1:-}" ]; then built=$(cat "$1"); return 0; fi
	sent=$(aws_ s3 cp "$url/in/MANIFEST.txt" - --only-show-errors) || return 1
	built=$(sed -n 's/^areas=//p' <<<"$sent" | tail -n1)
	built=${built:-dc-baltimore}
	[[ "$built" =~ ^[a-z]+(-[a-z]+)*(,[a-z]+(-[a-z]+)*)*$ ]] || die "$url/in/MANIFEST.txt names odd areas: $built"
}
served_areas() { local v; v=$(env_value RM_COVERAGE_AREAS | tr -d "' "); echo "${v:-dc-baltimore}"; }
sorted_areas() { tr ',' '\n' <<<"$1" | sort -u | paste -sd, -; }
areas_check() {
	local served
	if ! read_built_areas "${1:-}"; then
		[ "$allow_areas" = 1 ] ||
			die "cannot read $url/in/MANIFEST.txt, which names the areas the map was built for. Signed in to AWS? Right --profile? If the file is gone (the bucket keeps runs 14 days), pass --allow-other-areas once you know the areas match"
		note "WARNING: cannot read $url/in/MANIFEST.txt; the map's areas are not checked (--allow-other-areas)"
		return 0
	fi
	served=$(served_areas)
	[ "$(sorted_areas "$built")" != "$(sorted_areas "$served")" ] || return 0
	[ "$allow_areas" = 1 ] ||
		die "run $run was made for the areas $built and $env_file serves $served; set RM_COVERAGE_AREAS to the build's areas first, or pass --allow-other-areas"
	note "WARNING: run $run was made for $built and $env_file serves $served (--allow-other-areas)"
}

# --- room on disk, by the disk each need lands on ---
# The disk a path is on, by its nearest folder that exists (--stage may not yet).
declare -A room_need room_path room_what
room_add() {
	local at=$1 bytes=$2 what=$3 dev
	[ "$bytes" -gt 0 ] || return 0
	until [ -e "$at" ]; do at=$(dirname "$at"); done
	dev=$(stat -c %d "$at") || die "cannot stat $at"
	room_need[$dev]=$((${room_need[$dev]:-0} + bytes))
	room_path[$dev]=${room_path[$dev]:-$at}
	room_what[$dev]="${room_what[$dev]:+${room_what[$dev]}, }$what $((bytes / 1073741824)) GB"
}
gb() { awk -v b="$1" 'BEGIN { printf "%.1f", b / 1073741824 }'; }
room_check() { # what to do when a disk is short
	local dev need at free
	for dev in "${!room_need[@]}"; do
		need=${room_need[$dev]} at=${room_path[$dev]}
		free=$(df -B1 --output=avail "$at" | tail -n1 | tr -d ' ')
		# What the caller deletes first counts as free (the beta's earlier bundle).
		[ "$dev" != "${room_freed_dev:-}" ] || free=$((free + room_freed))
		[ "$free" -gt $((need + need / 10)) ] ||
			die "the disk under $at has $((free / 1073741824)) GB free and needs $((need / 1073741824)) GB (${room_what[$dev]}) and a margin; $1"
	done
}

# --- the box's extras (--contours, --photon) ----------------------------------------------
# Shared by home and the beta. Every failure here is a WARNING: the map never waits on them.
pcompose() { if [ "$beta" = 1 ]; then "$bcompose" "$@"; else compose "$@"; fi; }
extra_warn() { note "WARNING: $*"; }
photon_check() { python3 "$here/photon_check.py" "$@"; }
# This deployment's own boxes, as import_photon.sh would trim to them.
here_boxes() {
	RM_COVERAGE_AREAS=${target_areas:-$(env_value RM_COVERAGE_AREAS)} bash "$live_dir/scripts/import_photon.sh" --print-boxes | tr '\n' ' '
}
# $1: a folder with the run's out/ MANIFEST.txt and photon.tar, both checked against
# SHA256SUMS. Unpacks the index to DATA_ROOT/photon.next, marked with this run.
photon_unpack() {
	local from=$1 image want boxes mine members next="${data_root:?}/photon.next"
	[ -f "$from/photon.tar" ] || return 0
	image=$(sed -n 's/^photon_image=//p' "$from/MANIFEST.txt" | tail -n1)
	boxes=$(sed -n 's/^photon_boxes=//p' "$from/MANIFEST.txt" | tail -n1)
	want=$(sed -n 's/^ *image: *\(.*photon-docker.*\)$/\1/p' "$live_dir/compose.yaml" | head -n1)
	if [ -z "$image" ] || [ "$image" != "$want" ]; then
		extra_warn "the box's place search index was built with ${image:-no named image}, and compose.yaml serves ${want:-no photon image}; not unpacked"
		return 0
	fi
	if ! mine=$(here_boxes) || ! photon_check same-boxes "$boxes" "$mine"; then
		extra_warn "the box's place search index covers $boxes, and this deployment's areas (${target_areas:-$(env_value RM_COVERAGE_AREAS)}) are $mine; not unpacked"
		return 0
	fi
	if [ "$($SUDO cat "$next/.cloud-run" 2>/dev/null)" = "$url" ] ||
		[ "$($SUDO cat "$data_root/photon/.cloud-run" 2>/dev/null)" = "$url" ]; then
		note "the box's place search index is unpacked or served already"
		return 0
	fi
	# One built here by hand (DEPLOYMENT.md, "Photon", step 2) is never replaced.
	if $SUDO test -e "$next"; then
		extra_warn "$next is there and is not from this run (built by hand?); the box's index is not unpacked"
		return 0
	fi
	if ! members=$(tar -tf "$from/photon.tar") || grep -qvE '^\./([A-Za-z0-9._-]+/?)*$' <<<"$members" ||
		grep -qE '(^|/)\.\.(/|$)' <<<"$members"; then
		extra_warn "photon.tar holds an odd path; not unpacked"
		return 0
	fi
	# Twice the tar's size free under DATA_ROOT (the database's disk too), or it waits.
	if [ "$(df -B1 --output=avail "$data_root" | tail -n1 | tr -d ' ')" -lt $(($(stat -c %s "$from/photon.tar") * 2)) ]; then
		extra_warn "too little room under $data_root for the place search index ($(du -h "$from/photon.tar" | cut -f1)); not unpacked"
		return 0
	fi
	$SUDO rm -rf "$next"
	if $SUDO mkdir -p "$next" && $SUDO tar -C "$next" --numeric-owner -xf "$from/photon.tar" &&
		$SUDO test -d "$next/photon_data/node_1" && echo "$url" | $SUDO tee "$next/.cloud-run" >/dev/null; then
		note "the box's place search index is unpacked to $next; --swap serves it"
		if [ "$remove_tars" = 1 ]; then rm -f "${from:?}/photon.tar"; fi
	else
		$SUDO rm -rf "$next"
		extra_warn "could not unpack photon.tar into $next"
	fi
}
# The topo lines: copied in under a .part name, then renamed over the served file in one step
# (the edge never serves half a file); the old one kept as a hard link outside basemap/.
contours_install() {
	local new=$1 dir="${data_root:?}/basemap"
	local part="$dir/.contours.pmtiles.part" old="$data_root/contours.pmtiles.previous"
	[ -s "$new" ] || return 0
	# Served already (a second --swap): the old file kept from the first stays as it is.
	if $SUDO cmp -s "$new" "$dir/contours.pmtiles"; then
		note "the box's topo lines are served already"
		return 0
	fi
	if ! $SUDO test -d "$dir"; then
		extra_warn "no $dir; the topo lines are not installed (they are at $new)"
		return 0
	fi
	if ! { $SUDO cp "$new" "$part" && $SUDO chown --reference="$dir" "$part" && $SUDO chmod 644 "$part"; }; then
		$SUDO rm -f "$part"
		extra_warn "could not copy $new into $dir; the topo lines are not installed"
		return 0
	fi
	if $SUDO test -e "$dir/contours.pmtiles" && ! $SUDO ln -f "$dir/contours.pmtiles" "$old" &&
		! $SUDO cp -p "$dir/contours.pmtiles" "$old"; then
		$SUDO rm -f "$part"
		extra_warn "could not keep the old topo lines as $old; the new ones are not installed"
		return 0
	fi
	if $SUDO mv -f "$part" "$dir/contours.pmtiles"; then
		note "the box's topo lines are served (the old file is $old)"
	else
		$SUDO rm -f "$part"
		extra_warn "could not rename $part over $dir/contours.pmtiles; the old topo lines are still served"
	fi
}
# The place search index: DEPLOYMENT.md's swap (stop, photon -> photon.prev, photon.next ->
# photon), then a recreate, so the container mounts the new folder, and test searches.
photon_swap() {
	local live="${data_root:?}/photon" back dc
	local next="$live.next" prev="$live.prev"
	[ "$($SUDO cat "$next/.cloud-run" 2>/dev/null)" = "$url" ] || return 0
	if [ "$beta" = 1 ]; then dc=$bcompose; else dc="cd $live_dir && docker compose"; fi
	back="$dc stop photon; sudo rm -rf $live; sudo mv $prev $live; $dc up -d --force-recreate photon"
	note "swapping in the box's place search index (search is down for about a minute)"
	if ! pcompose stop photon </dev/null; then
		extra_warn "could not stop photon; the old place search index is still served ($next waits)"
		return 0
	fi
	if $SUDO test -e "$prev"; then
		note "removing the earlier swap's $prev"
		if ! $SUDO rm -rf "$prev"; then
			pcompose up -d --force-recreate photon </dev/null || true
			extra_warn "could not remove $prev; the old place search index is still served"
			return 0
		fi
	fi
	# prepare_data_root.sh's empty folder goes (rmdir refuses anything else); a served one is kept.
	if $SUDO test -d "$live" && ! $SUDO rmdir "$live" 2>/dev/null && ! $SUDO mv "$live" "$prev"; then
		pcompose up -d --force-recreate photon </dev/null || true
		extra_warn "could not move $live aside; the old place search index is still served"
		return 0
	fi
	# The marker stays in the served folder: a second run of the import knows it is served.
	if ! $SUDO mv "$next" "$live"; then
		extra_warn "could not move $next into place; put the old one back: $back"
		return 0
	fi
	if ! pcompose up -d --force-recreate photon </dev/null; then
		extra_warn "photon did not start on the new index; to go back: $back"
		return 0
	fi
	photon_searches || extra_warn "the new place search index failed its test searches (above); to go back: $back"
}
photon_get() { pcompose exec -T photon curl -sf "http://localhost:2322$1" </dev/null; }
# For each of this deployment's boxes: the place nearest its middle, then a search for that
# place's name; both must find a place inside the map's boxes.
photon_searches() {
	local boxes wait=${CLOUD_PHOTON_WAIT_S:-300} start=$SECONDS lon lat hit name q ok=0 all=0
	boxes=$(here_boxes) || return 1
	until photon_get /status >/dev/null 2>&1; do
		[ $((SECONDS - start)) -lt "$wait" ] || { note "photon does not answer ${wait}s after its start"; return 1; }
		sleep 3
	done
	while read -r lon lat; do
		all=$((all + 1))
		if ! hit=$(photon_get "/reverse?lon=$lon&lat=$lat&radius=25&limit=1" | photon_check hit "$boxes"); then
			note "test search: no place in the map near $lon,$lat"
			continue
		fi
		name=$(cut -d' ' -f3- <<<"$hit")
		q=$(photon_check quote "$name")
		if [ -n "$name" ] && hit=$(photon_get "/api?q=$q&limit=1" | photon_check hit "$boxes"); then
			note "test search: \"$name\" found at $(cut -d' ' -f1-2 <<<"$hit")"
			ok=$((ok + 1))
		else
			note "test search: \"$name\" (near $lon,$lat) is not found inside the map"
		fi
	done < <(photon_check centers "$boxes")
	note "place search: $ok of $all test searches found a place inside the map"
	[ "$all" -gt 0 ] && [ "$ok" = "$all" ]
}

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
	bx="${incoming%/}.box-extras"
	incoming_mark=.routemaker-incoming
	target_areas="" new_areas=""
	bundle_value() { sed -n "s/^$1=//p" "$2/MANIFEST.txt" | tail -n1; }
	current_build() { basename "$(readlink "$data_root/tiles/standard/current" 2>/dev/null)" 2>/dev/null || true; }
	# Does the base map whose stamp is file $1 hold every box of the areas $2?
	basemap_covers() {
		local want have
		want=$(RM_COVERAGE_AREAS=$2 sh "$here/../fetch_basemap.sh" --print-stamps | sed -n 's/^\.region\.source .*bbox=//p' | tr ';' '\n' | LC_ALL=C sort) || return 1
		have=$(sed -n 's/.*bbox=//p' "$1" 2>/dev/null | tail -n1 | tr ';' '\n' | LC_ALL=C sort)
		[ -n "$want" ] && [ -z "$(LC_ALL=C comm -23 <(echo "$want") <(echo "$have"))" ]
	}
	# The map's areas against .env's, with the bundle's MANIFEST.txt in $2. $1: stop (nothing is
	# installed) or warn (the download, which serves nothing). A map with a new area needs that
	# area's elevation tiles and base map, a release that knows it, and --set-areas, which sets
	# new_areas (the swap writes it to .env) and target_areas (the place search index's boxes).
	beta_areas() {
		local how=$1 dir=$2 served a gained="" lost="" stamp parts areas_dir="$here/../../src/config/areas"
		refuse() { if [ "$how" = stop ]; then die "$*; nothing was changed"; else note "WARNING: --swap will refuse this map: $*"; fi; }
		if [ "$allow_areas" = 1 ] || ! read_built_areas "$dir/.cloud-areas"; then
			if [ "$how" = stop ]; then areas_check "$dir/.cloud-areas"; else note "WARNING: the map's areas are not checked"; fi
			return 0
		fi
		served=$(served_areas)
		parts=" $(bundle_value parts "$dir") "
		# The bundle's own base map replaces the served one, so it is the one that must do.
		stamp="$data_root/basemap/.region.source"
		if [[ "$parts" == *" basemap "* ]]; then
			stamp="$dir/basemap/.region.source"
			[ -e "$stamp" ] || { mkdir -p "$dir/basemap" && aws_ s3 cp "$url/beta/basemap/.region.source" "$stamp" --only-show-errors; } ||
				{ refuse "cannot read the bundle's basemap/.region.source"; return 0; }
			basemap_covers "$stamp" "$built" || { refuse "the bundle's base map does not cover the map's areas ($built)"; return 0; }
		fi
		[ "$(sorted_areas "$built")" != "$(sorted_areas "$served")" ] || return 0
		for a in ${built//,/ }; do [[ ",$served," == *",$a,"* ]] || gained+=" $a"; done
		for a in ${served//,/ }; do [[ ",$built," == *",$a,"* ]] || lost+=" $a"; done
		[ -z "$lost" ] ||
			{ refuse "run $run was made for the areas $built and $env_file serves $served: it has no$lost, which riders use now"; return 0; }
		for a in $gained; do
			case "$a" in dc-baltimore | southwest-florida) continue ;; esac
			[ -d "$areas_dir" ] || { note "WARNING: no $areas_dir here, so whether this release knows $a is not checked"; continue; }
			[ -f "$areas_dir/$a.json" ] ||
				{ refuse "this release does not know the area $a; ship the release the map was built from first (auto-release.sh ship-held vX.Y.Z --no-map)"; return 0; }
		done
		[[ "$parts" == *" elevation "* ]] ||
			{ refuse "the map has the new area$gained and its bundle no elevation tiles (an older box-rebuild.sh made it)"; return 0; }
		basemap_covers "$stamp" "$built" ||
			{ refuse "the map has the new area$gained, and neither its bundle nor $data_root/basemap has a base map of it. Launch with --basemap, or fetch it here (docs/OPERATIONS.md, \"The base map\", with RM_COVERAGE_AREAS=$built)"; return 0; }
		[ "$set_areas" = 1 ] ||
			{ refuse "run $run was made for the areas $built and $env_file serves $served. To serve$gained too, add --set-areas: the swap then writes RM_COVERAGE_AREAS once the map is in"; return 0; }
		[ -w "$env_file" ] || { refuse "--set-areas cannot write $env_file"; return 0; }
		target_areas=$built new_areas=$built
		note "the map adds$gained; the swap writes RM_COVERAGE_AREAS=$built (--set-areas)"
	}
	# Which areas a build was made for, for rollback-map (scripts/beta/auto-release.sh): one line
	# a build, the newest 10 kept.
	remember_areas() { # build areas
		local f="$beta_state/map-areas"
		[ -n "$1" ] && mkdir -p "$beta_state" || return 0
		{ awk -v b="$1" '$1 != b' "$f" 2>/dev/null || true; echo "$1 $2"; } | tail -n 10 >"$f.part" && mv "$f.part" "$f"
	}
	write_areas() { # areas
		local line="RM_COVERAGE_AREAS=$1"
		if grep -q '^RM_COVERAGE_AREAS=' "$env_file"; then sed -i "s/^RM_COVERAGE_AREAS=.*/$line/" "$env_file"
		else [ -z "$(tail -c1 "$env_file")" ] || echo >>"$env_file"; echo "$line" >>"$env_file"; fi
		[ "$(env_value RM_COVERAGE_AREAS)" = "$1" ]
	}
	api_up() { # the api and worker started on .env as it is, and the api healthy
		local start=$SECONDS
		"$bcompose" up -d api worker </dev/null || return 1
		until [ "$("$bcompose" ps api --format '{{.Health}}' </dev/null 2>/dev/null)" = healthy ]; do
			[ $((SECONDS - start)) -lt "${CLOUD_API_WAIT_S:-300}" ] || return 1
			sleep 3
		done
	}
	switch_areas() {
		local before
		before=$(served_areas)
		note "serving the map's areas: RM_COVERAGE_AREAS=$new_areas (the api is away for about 40 seconds)"
		if write_areas "$new_areas" && api_up; then return 0; fi
		note "the api did not come up on the new areas; putting $before back"
		if write_areas "$before" && api_up; then
			note "WARNING: the new map is served with the old areas ($before). Look at: $bcompose logs --tail 50 api"
		else
			note "WARNING: the api is not healthy with the old areas either. Look at: $bcompose logs --tail 50 api"
		fi
		return 1
	}
	# Room for what is still to come, summed for each disk: the download, then the install's
	# copy, the database's second copy (receive-data.sh asks 3 times the live tables) and its
	# safety dump (about the bundle's own dump), and the box's extras.
	beta_room() { # download-bytes bundle-dir dump-bytes extras-download-bytes extras-install-bytes
		local live
		live=$("$bcompose" exec -T postgis psql -U "$pguser" -d "$pgdb" -AtX -c "select coalesce(sum(pg_total_relation_size(c.oid)), 0)::bigint from pg_class c join pg_namespace n on n.oid = c.relnamespace where n.nspname = '$live_schema' and c.relkind in ('r', 'm')" </dev/null 2>/dev/null) || live=""
		[[ "$live" =~ ^[0-9]+$ ]] || { note "WARNING: postgis did not say how large the live tables are; their copy is not counted"; live=0; }
		room_need=() room_path=() room_what=()
		room_add "$incoming" "$1" download
		room_add "$incoming" "$4" "topo lines and place search"
		room_add "$data_root" "$(bundle_value bytes "$2" | grep -E '^[0-9]+$' || echo 0)" install
		room_add "$data_root" "$5" "their install"
		room_add "$data_root/postgres" $((live * 3)) "database copy"
		if [ "$no_sudo" = 1 ]; then room_add "$beta_state" "$3" "safety dump"; else room_add "$data_root/backups" "$3" "safety dump"; fi
	}
	live_schema=$(env_value ROUTEMAKER_LIVE_SCHEMA); live_schema=${live_schema:-live}
	case "$pguser$pgdb$live_schema" in *[!A-Za-z0-9_]*) die "odd database, user or schema name in $env_file" ;; esac
	room_help="grow the disk, or remove what nothing serves (graph builds under $data_root/tiles that no current or previous link names, $data_root/photon.prev)"
	# The nightly backup reads every table for minutes and would hold up the table rename.
	near_backup() {
		local m="" h="" now
		read -r m h < <(sed -n 's/^NIGHTLY_BACKUP_CRON = "\([0-9]\{1,2\}\) \([0-9]\{1,2\}\) \* \* \*"$/\1 \2/p' "$live_dir/src/config/procrastinate.py" 2>/dev/null | tail -n1) || true
		now=${CLOUD_NOW_HM:-$(date -u +%H%M)}
		now=$((10#${now:0:2} * 60 + 10#${now:2:2}))
		# From 90 minutes before it (the staging and the files take about that long) to 30 after.
		[ $(((now - (10#${h:-7} * 60 + 10#${m:-0}) + 90 + 1440) % 1440)) -lt 120 ]
	}
	# The root steps, inline with sudo or in the job --root-wait starts. The topo lines and the
	# place search index come first: `files` moves the graphs' links, which the table rename must
	# follow within seconds.
	root_part() {
		if [ "$(cat "$bx/.cloud-run" 2>/dev/null)" = "$url" ]; then
			contours_install "$bx/contours.pmtiles"
			photon_unpack "$bx"
		fi
		photon_swap
		sudo_receive files
	}
	root_dir=${CLOUD_ROOT_DIR:-/run/routemaker-map-files}
	root_go="$beta_state/map-files.go"
	root_line() {
		local opts=(--state "$beta_state" --incoming "$incoming" --live-dir "$live_dir" ${sha_opt[@]+"${sha_opt[@]}"})
		[ "$set_areas" = 0 ] || opts+=(--set-areas)
		printf 'sudo'; printf ' %q' "$live_dir/scripts/cloud/import-result.sh" --beta --root-wait "${opts[@]}" "$url"; echo
	}
	holds_bundle() { [ -s "$incoming/MANIFEST.txt" ] && [ "$(cat "$incoming/.cloud-run" 2>/dev/null)" = "$url" ]; }
	bundle_sum() { cat "$incoming/MANIFEST.txt" "$incoming/SHA256SUMS" | sha256sum | cut -d' ' -f1; }
	root_waiting() { [ "$(sed -n 2p "$root_dir/ready" 2>/dev/null)" = "$(bundle_sum)" ] && ! flock -n "$root_dir/lock" true; }
	if [ "$root_wait$root_job" != 00 ]; then
		[ "$(id -u)" = 0 ] || [ -n "${CLOUD_ROOT_DIR:-}" ] || die "run this with sudo: $(root_line)"
		holds_bundle || die "$incoming does not hold this run's bundle: run the download (without --swap) first"
	fi
	if [ "$root_wait" = 1 ]; then
		umask 022
		mkdir -p "$root_dir"
		flock -n "$root_dir/lock" true || die "a job is waiting or running already ($root_dir/log)"
		rm -f "${root_dir:?}/ready" "${root_dir:?}/rc"
		args=()
		for a in "${given[@]}"; do [ "$a" = --root-wait ] || args+=("$a"); done
		# A session of its own: it outlives this window.
		setsid --fork bash "$0" --root-job "${args[@]}" </dev/null >"$root_dir/log" 2>&1
		for _ in $(seq 50); do
			! root_waiting || { note "started. You can close this window: the job waits (12 hours at most) until the swap asks for it. Its log: $root_dir/log"; exit 0; }
			sleep 0.2
		done
		die "the job did not start: $(tail -n 3 "$root_dir/log")"
	fi
	if [ "$root_job" = 1 ]; then
		umask 022
		exec 5>>"$root_dir/lock"
		flock -n 5 || die "a job is waiting or running already"
		trap 'rc=$?; rm -f "${root_dir:?}/ready"; echo "$rc" >"$root_dir/rc.part"; mv "$root_dir/rc.part" "$root_dir/rc"; note "the job ended $rc at $(date -u +%H:%M:%SZ)"' EXIT
		SUDO=""
		sum=$(bundle_sum)
		[ "$set_areas" = 0 ] || target_areas=$(cat "$incoming/.cloud-areas")
		token=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
		printf '%s\n%s\n' "$token" "$sum" >"$root_dir/ready.part"
		mv "$root_dir/ready.part" "$root_dir/ready"
		note "waiting for the swap since $(date -u +%H:%M:%SZ)"
		root_deadline=$((SECONDS + ${CLOUD_ROOT_WAIT_S:-43200}))
		while :; do
			case "$(head -c 64 "$root_go" 2>/dev/null)" in
				"$token") break ;;
				stop) note "stopped before anything was done"; exit 99 ;;
			esac
			[ "$SECONDS" -lt "$root_deadline" ] || { note "nothing asked for it in time; nothing was done"; exit 98; }
			sleep 1
		done
		{ [ "$(bundle_sum)" = "$sum" ] && holds_bundle; } || die "the bundle in $incoming changed since this job was started; nothing was done"
		note "installing the files at $(date -u +%H:%M:%SZ)"
		root_part
		exit 0
	fi
	# The same steps by the waiting job: its result, and its warnings.
	root_part_by_job() {
		local rc
		root_waiting || die "the waiting job is gone (its log: $root_dir/log); nothing served has changed. Paste its line again, then run --swap again: $(root_line)"
		note "the waiting job installs the files; its log is $root_dir/log"
		(umask 077; sed -n 1p "$root_dir/ready" >"$root_go")
		until [ -s "$root_dir/rc" ]; do
			if flock -n "$root_dir/lock" true && sleep 1 && [ ! -s "$root_dir/rc" ]; then
				rm -f "${root_go:?}"; note "the waiting job died without a result"; return 1
			fi
			sleep 1
		done
		rm -f "${root_go:?}"
		rc=$(cat "$root_dir/rc")
		if [ "$rc" = 0 ]; then grep -E 'WARNING|topo lines are|place search:' "$root_dir/log" || true
		else tail -n 20 "$root_dir/log" >&2; fi
		return "$rc"
	}
	# The owner's go (--approve-beta at home): for this run, for the bundle in $1 (its
	# MANIFEST.txt and SHA256SUMS), and home's ratings unchanged since the box read them. Or
	# --go: the code on the change report (box-rebuild.sh), which is the start of the same sha256.
	go_check() {
		local dir=$1 go approve_cmd="scripts/cloud/import-result.sh --approve-beta $url" late sum
		sum=$(cat "$dir/MANIFEST.txt" "$dir/SHA256SUMS" | sha256sum | cut -d' ' -f1)
		if [ -n "$go_code" ]; then
			[ "${sum:0:12}" = "$go_code" ] ||
				die "the code $go_code is not for the map in $url/beta/; use the one on that run's own change report, or the bundle has changed since"
			[ "$accept_late" = 1 ] ||
				die "--go also needs --accept-later-overrides: any ratings changed on the PC since this build started will wait for the next map"
			note "the owner's go by code $go_code. Ratings changed on the PC after this build started, if any, wait for the next map (--accept-later-overrides)"
			return 0
		fi
		go=$(mktemp)
		aws_ s3 cp "$url/beta-go.txt" "$go" --only-show-errors >/dev/null 2>&1 || : >"$go"
		go_text=$(cat "$go"); rm -f "$go"
		[ -n "$go_text" ] || die "no owner's go for $run; after review, at home: $approve_cmd"
		gv() { sed -n "s/^$1=//p" <<<"$go_text" | tail -n1; }
		[ "$(gv run)" = "$run" ] || die "the go names run '$(gv run)', not $run; at home: $approve_cmd"
		[ "$(gv bundle_sha256)" = "$sum" ] ||
			die "the go is for another bundle than this run's beta/; at home: $approve_cmd"
		late=$(gv late_ratings)
		case "$late" in
			no) ;;
			yes) [ "$accept_late" = 1 ] || die "home's ratings changed after the box read them ($(gv ratings_now)); rebuild, or pass --accept-later-overrides" ;;
			*) die "the go has no ratings record; at home: $approve_cmd" ;;
		esac
		note "the owner's go for build $(gv build), given $(gv approved_at)$([ "$late" = yes ] && echo "; home's later ratings wait for the next map (--accept-later-overrides)")"
	}
	# Build ids on stdin, one a line, oldest first (-2 before -10); fails on none or on another name.
	by_age() {
		local id keyed=""
		while read -r id; do
			[[ "$id" =~ ^([0-9]{8}T[0-9]{6}Z)(-([0-9]+))?$ ]] || return 1
			keyed+="${BASH_REMATCH[1]} ${BASH_REMATCH[3]:-0} $id"$'\n'
		done
		[ -n "$keyed" ] || return 1
		printf '%s' "$keyed" | LC_ALL=C sort -k1,1 -k2,2n | cut -d' ' -f3
	}
	# Refuses a map (the bundle in $1) older than the one served: the newest build a graph's
	# `current` link names, which receive-data.sh moves and rollback-map trades. The same build
	# passes, so a swap that stopped can be run again.
	older_check() {
		local new live why link
		new=$(sed -n 's/^tiles=//p' "$1/MANIFEST.txt" | tr ' ' '\n' | sed 's/^[^=]*=//' | by_age | sed -n 1p) || new=""
		live=$(for link in "$data_root"/tiles/*/current; do
			[ ! -L "$link" ] || basename "$(readlink "$link")"
		done | by_age | tail -n1) || live=""
		if [ -z "$new" ]; then
			why="cannot tell which build this run's map is (MANIFEST.txt's tiles= line)"
		elif [ -z "$live" ]; then
			why="cannot tell which build the beta serves (the current links under $data_root/tiles)"
		elif [ "$(printf '%s\n' "$new" "$live" | by_age | sed -n 1p)" != "$live" ]; then
			why="this map, build $new, is older than the one the beta serves, $live"
		else
			return 0
		fi
		[ "$allow_older" = 1 ] || die "$why; to install it anyway, add --allow-older-map"
		note "$why; going ahead (--allow-older-map)"
	}
	if [ "$check_go" = 1 ]; then
		gd=$(mktemp -d)
		aws_ s3 cp "$url/beta/MANIFEST.txt" "$gd/MANIFEST.txt" --only-show-errors &&
			aws_ s3 cp "$url/beta/SHA256SUMS" "$gd/SHA256SUMS" --only-show-errors ||
			{ rm -rf "$gd"; die "$url/beta/ has no finished bundle"; }
		beta_areas stop "$gd"
		go_check "$gd"
		older_check "$gd"
		rm -rf "${gd:?}"
		exit 0
	fi
	# The box's extras from RUN_URL/out/, each checked against out/SHA256SUMS.
	beta_fetch_extras() {
		local f wanted=()
		rm -rf "${bx:?}"
		mkdir -p "$bx"
		if ! { aws_ s3 cp "$url/out/MANIFEST.txt" "$bx/MANIFEST.txt" --only-show-errors &&
			aws_ s3 cp "$url/out/SHA256SUMS" "$bx/SHA256SUMS" --only-show-errors; } 2>/dev/null; then
			rm -rf "${bx:?}"
			return 0
		fi
		for f in $(sed -n 's/^extras=//p' "$bx/MANIFEST.txt" | tail -n1); do
			case "$f" in contours.pmtiles | photon.tar) wanted+=("$f") ;; esac
		done
		# Room for the files and the index unpacked beside them, with a margin of 1 GB.
		local size need=1073741824
		for f in ${wanted[@]+"${wanted[@]}"}; do
			size=$(aws_ s3 ls "$url/out/$f" | awk 'NR == 1 { print $3 }')
			need=$((need + ${size:-0} * 2))
		done
		if [ "$(df -B1 --output=avail "$bx" | tail -n1 | tr -d ' ')" -lt "$need" ]; then
			extra_warn "too little room for the box's extras ($((need / 1073741824)) GB); the beta goes without them"
			rm -rf "${bx:?}"
			return 0
		fi
		for f in ${wanted[@]+"${wanted[@]}"}; do
			note "downloading the box's $f from $url/out/"
			if ! aws_ s3 cp "$url/out/$f" "$bx/$f" --only-show-errors ||
				! awk -v f="$f" '$2 == f || $2 == "*" f { n++ } END { exit n != 1 }' "$bx/SHA256SUMS"; then
				extra_warn "could not download $f, or out/SHA256SUMS does not list it; the beta goes without it"
				rm -f "${bx:?}/${f:?}"
			fi
		done
		if ! (cd "$bx" && sha256sum --quiet --ignore-missing -c SHA256SUMS); then
			extra_warn "the box's extras do not match out/SHA256SUMS; the beta goes without them"
			rm -rf "${bx:?}"
			return 0
		fi
		echo "$url" >"$bx/.cloud-run"
	}

	if [ "$swap" = 0 ]; then
		# Checked first, so a run with no beta bundle leaves whatever is in --incoming alone.
		aws_ s3 ls "$url/beta/MANIFEST.txt" >/dev/null 2>&1 ||
			die "$url/beta/ has no finished bundle: the box ran without --beta-bundle, its bundle failed, or its upload did not finish"
		# The sync below deletes what this run's beta/ does not hold, so --incoming must be a
		# bundle folder: empty, marked by an earlier download, or holding a bundle (ship-data.sh's
		# from home, or a cloud run's). Never $HOME or / by a slip.
		case "$incoming" in / | "$(realpath -m "$HOME")") die "--incoming may not be $incoming" ;; esac
		if [ -d "$incoming" ] && [ -n "$(ls -A "$incoming")" ] && [ ! -e "$incoming/$incoming_mark" ] &&
			[ ! -e "$incoming/MANIFEST.txt" ] && [ ! -e "$incoming/SHA256SUMS" ] &&
			[ ! -e "$incoming/.cloud-run" ] && [ ! -d "$incoming/.rsync-partial" ]; then
			die "$incoming holds files but no bundle; it is not \$RM_INCOMING? Empty it or name the right folder"
		fi
		sf_begin import-result 4
		pre=$(mktemp -d)
		trap 'rc=$?; rm -rf "${pre:?}"; sf_finish "$rc"' EXIT
		sf_test "the bundle in $url/beta/ is whole (MANIFEST.txt, SHA256SUMS, and every file it counts)"
		aws_ s3 cp "$url/beta/MANIFEST.txt" "$pre/MANIFEST.txt" --only-show-errors &&
			aws_ s3 cp "$url/beta/SHA256SUMS" "$pre/SHA256SUMS" --only-show-errors &&
			aws_ s3 ls --recursive "$url/beta/" >"$pre/listing" ||
			die "$url/beta/ has no finished bundle: the box ran without --beta-bundle, or its upload did not finish"
		# "date time size key", the key whole (the fonts' folders have spaces in their names).
		prefix=${url#s3://}
		prefix="${prefix#*/}/beta/"
		get=0 dump_bytes=0 total=0
		while read -r _ _ size key; do
			name=${key#"$prefix"}
			[ -n "$name" ] && [ "$name" != "$key" ] || continue
			printf '%s\n' "$name" >>"$pre/names"
			total=$((total + size))
			[ "$name" != db/routemaker.dump ] || dump_bytes=$size
			[ "$(stat -c %s "$incoming/$name" 2>/dev/null)" = "$size" ] || get=$((get + size))
		done <"$pre/listing"
		counted=$(bundle_value files "$pre")
		there=$(grep -cvxE 'MANIFEST\.txt|SHA256SUMS' "$pre/names") || there=0
		[ -z "$counted" ] || [ "$there" = "$counted" ] ||
			die "$url/beta/ holds $there files and its MANIFEST.txt counts $counted: an unfinished upload, or the bucket's 14-day rule"
		sf_pass
		sf_test "this checkout is on the commit the bundle was built at"
		sent_sha=$(bundle_value git_sha "$pre")
		here_sha=$("$GIT" -c safe.directory="$live_dir" -C "$live_dir" rev-parse HEAD 2>/dev/null) || here_sha=unknown
		if [ -z "$sent_sha" ] || [ "$sent_sha" = "$here_sha" ]; then sf_pass
		elif [ "$allow_mismatch" = 1 ]; then sf_skip "WARNING: built at $sent_sha, this checkout is $here_sha (--allow-sha-mismatch)"
		else die "the bundle was built at $sent_sha and this checkout is $here_sha. Ship that release first (auto-release.sh ship-held vX.Y.Z --no-map), or pass --allow-sha-mismatch if only scripts or docs differ; nothing was downloaded"; fi
		sf_test "the map's areas against this server's (a WARNING here is what --swap refuses)"
		beta_areas warn "$pre"
		sf_pass
		sf_test "room for the download, the install and the database copy"
		# What the bundle there now holds and this one does not goes first, so its room counts.
		mkdir -p "$incoming"
		touch "$incoming/$incoming_mark"
		(cd "$incoming" && find . -type f ! -name "$incoming_mark" -printf '%P\n') | LC_ALL=C sort |
			LC_ALL=C comm -23 - <(LC_ALL=C sort "$pre/names") >"$pre/stale"
		room_freed=0 room_freed_dev=$(stat -c %d "$incoming")
		while IFS= read -r name; do room_freed=$((room_freed + $(stat -c %s "$incoming/$name"))); done <"$pre/stale"
		extras=0 extras_in=0
		for f in contours.pmtiles photon.tar; do
			size=$(aws_ s3 ls "$url/out/$f" 2>/dev/null | awk 'NR == 1 { print $3 }') || size=0
			extras=$((extras + ${size:-0}))
			extras_in=$((extras_in + ${size:-0}))
			# The index is unpacked beside the served one; photon_unpack asks twice the tar.
			[ "$f" != photon.tar ] || extras_in=$((extras_in + ${size:-0}))
		done
		beta_room "$get" "$pre" "$dump_bytes" "$extras" "$extras_in"
		for dev in "${!room_need[@]}"; do note "${room_path[$dev]}: needs $(gb "${room_need[$dev]}") GB (${room_what[$dev]})"; done
		room_check "$room_help. Nothing was downloaded or deleted"
		sf_pass

		note "downloading $url/beta/ to $incoming: $(gb "$get") of $(gb "$total") GB still to fetch"
		if [ -s "$incoming/MANIFEST.txt" ]; then
			note "replacing the bundle there before (created $({ bundle_value created_utc "$incoming"; bundle_value created "$incoming"; } | grep . || echo "at an unknown time")); files this run does not hold are deleted"
		fi
		# The old manifest and checksums first, so a download that stops is one verify refuses.
		rm -f "${incoming:?}/SHA256SUMS" "${incoming:?}/MANIFEST.txt" "${incoming:?}/.cloud-run" "${incoming:?}/.cloud-areas"
		while IFS= read -r name; do rm -f -- "${incoming:?}/${name:?}"; done <"$pre/stale"
		# $RM_INCOMING holds one bundle at a time, whether ship-data.sh sent it from home or a
		# cloud run: --delete removes an earlier bundle's files (an unlisted leftover is otherwise
		# only skipped by receive-data.sh, but a stale file of the same name and size was kept by
		# a plain sync and failed verify, 2026-12-19), and --exact-timestamps downloads any file
		# whose time differs from the object's, newer or older. The mark is kept.
		# Run again after a drop: each finished file has its object's time and size, so only the
		# rest is fetched (a file cut part way starts over).
		sync_down() {
			local try=1 tries=${CLOUD_SYNC_TRIES:-10}
			until aws_ s3 sync "$url/beta/" "$incoming/" --delete --exact-timestamps --exclude "$incoming_mark" --only-show-errors; do
				[ "$try" -lt "$tries" ] || die "the download stopped $tries times; finished files are kept. Run the same command again to carry on"
				try=$((try + 1))
				note "the download stopped; carrying on in ${CLOUD_SYNC_WAIT_S:-30} s (try $try of $tries; finished files are kept)"
				sleep "${CLOUD_SYNC_WAIT_S:-30}"
			done
		}
		began=$SECONDS
		sync_down
		took=$((SECONDS - began))
		[ -s "$incoming/MANIFEST.txt" ] && [ -s "$incoming/SHA256SUMS" ] ||
			die "$url/beta/ has no finished bundle: the box ran without --beta-bundle, or its upload did not finish"
		cmp -s "$pre/MANIFEST.txt" "$incoming/MANIFEST.txt" && cmp -s "$pre/SHA256SUMS" "$incoming/SHA256SUMS" ||
			die "$url/beta/ changed during the download; run this again"
		note "downloaded $(gb "$get") GB in $took s ($((get / 1000000 / (took > 0 ? took : 1))) MB/s)"
		began=$SECONDS
		if ! receive_ verify 2>&1 | tee "$pre/verify"; then
			# sha256sum --quiet names each bad file, "<path>: FAILED". Deleted, they are fetched
			# again; kept, a sync would take their size and time for whole files.
			sed -n 's/: FAILED\( open or read\)\{0,1\}$//p' "$pre/verify" >"$pre/bad"
			[ -s "$pre/bad" ] || die "the bundle did not verify (above)"
			note "$(wc -l <"$pre/bad") file(s) failed their checksum; fetching them once more"
			while IFS= read -r name; do rm -f -- "${incoming:?}/${name:?}"; done <"$pre/bad"
			sync_down
			receive_ verify || die "the bundle still does not verify: the copy in the bucket is damaged. Do not install it"
		fi
		note "verified in $((SECONDS - began)) s"
		if read_built_areas; then echo "$built" >"$incoming/.cloud-areas"; fi
		echo "$url" >"$incoming/.cloud-run"
		beta_fetch_extras
		other_dir=""
		[ "$incoming" = "$(realpath -m "${RM_INCOMING:-$incoming}")" ] || other_dir="--incoming $incoming "
		note "downloaded and verified. To install it: scripts/cloud/import-result.sh --beta ${profile:+--profile $profile }$other_dir$([ "$set_areas" = 0 ] || echo "--set-areas ")--swap $url"
		note "to install it from an account that may not use sudo (--no-sudo), the owner first pastes: $(root_line)"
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
	holds_bundle || die "$incoming does not hold this run's bundle: run this without --swap first"
	beta_areas stop "$incoming"
	go_check "$incoming"
	older_check "$incoming"
	old_build=$(current_build)
	new_build=$(bundle_value tiles "$incoming" | tr ' ' '\n' | sed -n 's/^standard=//p')
	# Once this map's graphs are in, the sooner its tables follow the better, whatever the hour.
	if [ "$old_build" != "$new_build" ]; then
		! near_backup || die "the nightly backup is near, and it would hold up the table rename: run this again from 30 minutes after it. Nothing was changed"
		! grep -q '[p]redraw_stress_tiles' <<<"$("$bcompose" top worker </dev/null 2>/dev/null)" ||
			die "a stress-tile pre-draw is running; run this again after it. Nothing was changed"
		beta_room 0 "$incoming" "$(stat -c %s "$incoming/db/routemaker.dump" 2>/dev/null || echo 0)" 0 \
			$(($(stat -c %s "$bx/contours.pmtiles" 2>/dev/null || echo 0) + $(stat -c %s "$bx/photon.tar" 2>/dev/null || echo 0) * 2))
		room_check "$room_help. Nothing was changed"
	fi
	db_opts=()
	if [ "$no_sudo" = 1 ]; then
		root_waiting || die "no job is waiting for the root steps. The owner pastes this once, on the server: $(root_line)"
		mkdir -p "$beta_state/cd/backups"
		chmod 700 "$beta_state/cd/backups"
		db_opts=(--backups-dir "$beta_state/cd/backups")
	fi
	receive_ verify
	# The staging swap (the owner, 2026-11-02): the slow restore runs beside the served tables
	# first, while the beta serves; the tile links and the rename then follow within seconds.
	# The api and worker are never stopped.
	# The night agent's ratings that this swap resets, kept as a record (the agent puts its own
	# back the next night).
	(umask 077; mkdir -p "$beta_state"; "$bcompose" exec -T api ./manage.py rerate_drafts --export </dev/null >"$beta_state/rerate-export-before-$new_build.json" 2>/dev/null) ||
		note "WARNING: could not export the re-rate drafts (rerate_drafts --export); going on"
	note "staging the new database tables beside the served ones (the beta keeps serving)"
	receive_ db --update-data ${junction_opt[@]+"${junction_opt[@]}"} --stage-only ||
		die "staging the database failed; nothing served has changed. Look at the error above, then run --swap again"
	note "installing the graphs (each one's old build stays as \`previous\`)"
	remember_areas "$old_build" "$(served_areas)"
	files_failed="the files did not install (above). The old map's tables are still served; some graphs may be the new ones, held back until a router restarts. Run --swap again; no rollback-map"
	if [ "$no_sudo" = 1 ]; then
		root_part_by_job || die "$files_failed. First the owner pastes again: $(root_line)"
		db_update() { receive_ "$@"; }
	else
		root_part || die "$files_failed"
		db_update() { sudo_receive "$@"; }
	fi
	if ! db_update db --update-data ${db_opts[@]+"${db_opts[@]}"} ${junction_opt[@]+"${junction_opt[@]}"}; then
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
	paved_min_mib=${RM_CD_PAVED_MIN_MIB:-11004}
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
	areas_rc=0
	remember_areas "$new_build" "$(served_areas)"
	if [ -n "$new_areas" ]; then
		if switch_areas; then remember_areas "$new_build" "$new_areas"; else areas_rc=1; fi
	fi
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
	rm -rf "${bx:?}"
	# The router's stop signs are the map's, so each all-way stop is asked again.
	note "asking the all-way stops again (mark_all_way_stops --again)"
	"$bcompose" exec -T api ./manage.py mark_all_way_stops --again </dev/null >"$beta_state/all-way-stops.log" 2>&1 ||
		note "WARNING: the all-way stops were not all asked: $(tail -n 1 "$beta_state/all-way-stops.log")"
	note "drawing the stress tiles again, in the background: $beta_state/predraw.log"
	mkdir -p "$beta_state"
	# Not holding the deploy lock (fd 8) for the pre-draw's hour.
	# scripts/beta/predraw.sh raises the worker's memory cap for the pre-draw and puts it back
	# (the first pre-draw after the four-area map was OOM-killed at 512M, 2026-12-19); an
	# older checkout without it runs the plain exec.
	predraw_sh=${CLOUD_PREDRAW:-$live_dir/scripts/beta/predraw.sh}
	if [ -x "$predraw_sh" ]; then
		predraw_cmd=(env "RM_PREDRAW_COMPOSE=$bcompose" "DOCKER=$DOCKER" "$predraw_sh")
	else
		predraw_cmd=("$bcompose" exec -T worker ./manage.py predraw_stress_tiles)
	fi
	# shellcheck disable=SC2016 # $? is the inner shell's
	( umask 077; exec 8>&-; setsid nohup sh -c '"$@"; echo "predraw exit $?"' \
		sh "${predraw_cmd[@]}" </dev/null >"$beta_state/predraw.log" 2>&1 & )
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
	if [ "$areas_rc" != 0 ]; then
		note "the map is in, but its new areas are not served (the WARNING above). Once the cause is put right, run --swap again; leave deployment paused"
		exit 1
	fi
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
# The pre-flight alone creates nothing in --stage: it reads the MANIFEST from a scratch copy.
manifest_file="$stage/MANIFEST.txt"
if [ "$preflight" = 1 ]; then
	scratch=$(mktemp -d)
	manifest_file="$scratch/MANIFEST.txt"
else
	mkdir -p "$stage"
fi
manifest() { sed -n "s/^$1=//p" "$manifest_file" | tail -n1; }
read_manifest() {
	build=$(manifest build)
	read_at=$(manifest read_at)
	commit=$(manifest commit)
	[[ "$build" =~ ^[0-9]{8}T[0-9]{6}Z(-[0-9]+)?$ ]] || die "MANIFEST.txt names no build id"
	[[ "$read_at" =~ ^[0-9]{8}T[0-9]{6}Z$ ]] || die "MANIFEST.txt names no read_at"
	if [ "$(manifest job_status)" = failed-after-swap ]; then
		note "WARNING: build $build is whole, but its job failed after its swap, so what comes after it (the drift report, the maps for no signal) may be missing: $(manifest job_reason)"
	fi
}
import_cmd() {
	compose exec -T rebuild ./manage.py import_cloud_build "$build" --overrides-read-at "$read_at" "$@" </dev/null
}

# --- the owner's go for the beta (--approve-beta) ------------------------------------------
if [ "$approve" = 1 ]; then
	[ -f "$stage/MANIFEST.txt" ] || die "nothing installed from $run here; review it first: scripts/cloud/import-result.sh $url"
	read_manifest
	[ "$(cat "$stage/installed" 2>/dev/null)" = "$build" ] ||
		die "build $build is not installed here; review it first: scripts/cloud/import-result.sh $url"
	gd=$(mktemp -d)
	trap 'rm -rf "$gd"' EXIT
	aws_ s3 cp "$url/beta/MANIFEST.txt" "$gd/MANIFEST.txt" --only-show-errors &&
		aws_ s3 cp "$url/beta/SHA256SUMS" "$gd/SHA256SUMS" --only-show-errors ||
		die "$url/beta/ has no finished bundle (the box ran without --beta-bundle?)"
	tiles=$(sed -n 's/^tiles=//p' "$gd/MANIFEST.txt" | tail -n1)
	[ -n "$tiles" ] && ! grep -qv "=$build\$" <<<"${tiles// /$'\n'}" ||
		die "$url/beta/ is not build $build (tiles: ${tiles:-none}); not approved"
	now=$(psql_ "$(cat "$here/ratings-fingerprint.sql")") || die "could not read home's ratings"
	launch=""
	if aws_ s3 cp "$url/in/MANIFEST.txt" "$gd/in.txt" --only-show-errors >/dev/null 2>&1 &&
		[ "$(sed -n 's/^read_at=//p' "$gd/in.txt" | tail -n1)" = "$read_at" ]; then
		launch=$(sed -n 's/^ratings=//p' "$gd/in.txt" | tail -n1)
	fi
	# A fingerprint made another way (its first word, fp=N; none before fp=2) never matches
	# one made now, so the go then compares times only, as for a launch with no fingerprint.
	fp_way() { case "$1" in fp=*) echo "${1%% *}" ;; *) echo fp=1 ;; esac; }
	if [ -n "$launch" ] && [ "$(fp_way "$launch")" != "$(fp_way "$now")" ]; then
		note "the launch's ratings fingerprint ($(fp_way "$launch")) was made another way than now's ($(fp_way "$now")); comparing times only"
		launch=""
	fi
	newest=${now##*newest=}
	late=no
	if [ -n "$launch" ] && [ "$launch" != "$now" ]; then late=yes; fi
	if [ "$newest" != none ] && [[ "$newest" > "$read_at" ]]; then late=yes; fi
	{
		echo "run=$run"
		echo "build=$build"
		echo "bundle_sha256=$(cat "$gd/MANIFEST.txt" "$gd/SHA256SUMS" | sha256sum | cut -d' ' -f1)"
		echo "read_at=$read_at"
		echo "ratings_launch=${launch:-none}"
		echo "ratings_now=$now"
		echo "late_ratings=$late"
		echo "approved_at=$(date -u +%Y%m%dT%H%M%SZ)"
	} >"$gd/beta-go.txt"
	aws_ s3 cp "$gd/beta-go.txt" "$url/beta-go.txt" --only-show-errors || die "could not write $url/beta-go.txt"
	[ "$late" = no ] ||
		note "WARNING: home's ratings changed after the box read them ($read_at); the beta refuses this map unless given --accept-later-overrides"
	note "go recorded for build $build. On the beta: auto-release.sh ship-held vX.Y.Z --map $url"
	exit 0
fi

if [ "$swap" = 1 ]; then
	[ -f "$stage/MANIFEST.txt" ] || die "nothing installed from $run yet: run this without --swap first"
	read_manifest
	[ "$(cat "$stage/installed" 2>/dev/null)" = "$build" ] ||
		die "the install of $build did not finish: run this without --swap first"
	areas_check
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
	contours_install "$stage/contours.pmtiles"
	photon_swap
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
aws_ s3 cp "$url/out/MANIFEST.txt" "$manifest_file" --only-show-errors ||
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
			named=$($SUDO readlink "$data_root/tiles/$variant/$link" 2>/dev/null) || named=
			# <build>-1 is a spot fixed copy of it (manage.py spot_fix_routers).
			[ "$named" != "$build" ] && [ "${named%-*}" != "$build" ] ||
				die "$variant's $link link already names $named; $build was swapped in before"
		done
	done
fi
sf_pass
# Sizes from the bucket's listing, so a full disk is found before hours of download. Each need
# is charged to the disk it lands on, and needs on one disk are summed: on WSL --stage and
# DATA_ROOT are usually the same disk, and each passing alone said nothing about the sum.
sf_test "room on disk for the download, the graphs, the safety dump and the restore"
# Listed whole (subfolders too: the download takes everything under out/), by each object's key.
everything=$(aws_ s3 ls --recursive "$url/out/") || die "cannot list $url/out/"
prefix=${url#s3://}
prefix="${prefix#*/}/out/"
want=0 graphs=0 dump_size=0 unpacked=0
while read -r _ _ size key; do
	name=${key#"$prefix"}
	[ -n "$name" ] && [ "$name" != "$key" ] || continue
	case "$name" in
		tiles-*.tar) graphs=$((graphs + size)) ;;
		staging.dump) dump_size=$size ;;
		reports.tar | extract.tar) unpacked=$((unpacked + size)) ;;
	esac
	# Once a build is installed its graph tars are not downloaded again.
	if [ "$installed" = 1 ]; then case "$name" in tiles-*.tar) continue ;; esac; fi
	[ -e "$stage/$name" ] || want=$((want + size))
done <<<"$everything"
room_add "$stage" "$want" download
room_add "$data_root/rebuild" "$unpacked" "reports and extract"
if [ "$installed" = 0 ]; then
	for variant in standard no-trail ebike weekend offroad mtb paved paved-weekend; do
		# A directory left by an unpack that stopped is removed before unpacking again.
		if [ -d "$data_root/tiles/$variant/$build" ]; then
			graphs=$((graphs - $($SUDO du -sb "$data_root/tiles/$variant/$build" | cut -f1)))
		fi
	done
	room_add "$data_root/tiles" "$graphs" graphs
	# The staging restore: its table and indexes, about three times the dump (a guess).
	room_add "$data_root/postgres" $((dump_size * 3)) "staging restore"
	if [ "$safety" = 1 ]; then
		# The last safety dump's size, else the database's (larger than its dump, so safe).
		last=$({ find "$HOME/cloud-runs" "$stage" -maxdepth 3 -type f -name 'before-import-*.dump' \
			-printf '%T@ %s\n' 2>/dev/null || true; } | sort -n | tail -n1 | cut -d' ' -f2)
		[ -n "$last" ] || last=$(psql_ "SELECT pg_database_size(current_database())") || last=0
		room_add "$stage" "${last:-0}" "safety dump"
	fi
fi
room_check "make room first (old runs' files under ~/cloud-runs), or skip the safety dump with --no-safety-dump"
sf_pass
sf_test "sudo, for the graphs' files under DATA_ROOT"
sf_sudo_first "the graphs' files under DATA_ROOT" || die "sudo was not given; nothing was downloaded or installed"
sf_pass
if [ "$preflight" = 1 ]; then
	rm -rf "${scratch:?}"
	note "pre-flight only: nothing was downloaded or changed"
	exit 0
fi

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
# The notes the box wrote after its upload (box-rebuild.sh --notes), when RUN_URL/notes/ has its
# SHA256SUMS: to <stage>/notes, every file checked. A failure is a warning: the map never waits.
if aws_ s3 ls "$url/notes/SHA256SUMS" >/dev/null 2>&1; then
	rm -rf "$stage/notes"
	if mkdir -p "$stage/notes" &&
		aws_ s3 cp "$url/notes/" "$stage/notes/" --recursive --exclude notes.done --only-show-errors &&
		[ -s "$stage/notes/SHA256SUMS" ] && (cd "$stage/notes" && sha256sum --quiet -c SHA256SUMS); then
		note "the box's notes are in $stage/notes"
	else
		rm -rf "$stage/notes"
		note "WARNING: $url/notes/ did not download whole or does not match its SHA256SUMS; no notes from it (run this again to try once more)"
	fi
fi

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
		--exclude-table-data='*.survey_answer_code' --exclude-table-data='*.survey_day_salt' \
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
# Kept: this build's copy, and the served build's, which spot_fix_routers reads until the swap.
served=$($SUDO readlink "$data_root/tiles/standard/current" 2>/dev/null) || served=
for old in $($SUDO ls "$data_root/rebuild/cloud-extracts" 2>/dev/null); do
	[ "$old" != "$build" ] && { [ "$old" = "$served" ] || [ "$old" = "${served%-*}" ]; } ||
		$SUDO rm -rf "${data_root:?}/rebuild/cloud-extracts/$old"
done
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
photon_unpack "$stage"
[ ! -s "$stage/contours.pmtiles" ] || note "the box's topo lines wait in $stage/contours.pmtiles; --swap serves them"
# The box's Census setting file (--census): already in this build's table; a build made here
# reads it only from DATA_ROOT/reference, so it is left for the owner to copy in.
[ ! -s "$stage/setting.json" ] ||
	note "the box's Census setting file is in this build; for builds made here: sudo cp $stage/setting.json $data_root/reference/setting.json"
# The rated stretches with no note of ours and their facts (box-rebuild.sh's after step), for
# whatever writes the notes (OPERATIONS.md, "The noteless ratings list from the box").
[ ! -s "$stage/noteless-ratings.jsonl.gz" ] ||
	note "the box's list of ratings with no note: $stage/noteless-ratings.jsonl.gz (counts in noteless-ratings-summary.json; notes a rider cannot read, hidden or proposed, in unshown-notes.jsonl.gz)"
# The notes Claude wrote for them on the box (--notes): an override file to read, then load only
# after the owner confirms it (OPERATIONS.md, "Notes for the noteless ratings on the box").
[ ! -s "$stage/notes/noteless-notes.json" ] ||
	note "the box's notes for those ratings: $stage/notes/noteless-notes.json ($(cat "$stage/notes/notes-cost.txt" 2>/dev/null || echo 'no cost line')); read it; load_access_overrides takes it (dry run first), --confirm only after the owner confirms that file"
review=()
if [ -d "$data_root/rebuild/cloud-reports/$build/reports" ]; then
	review=(--review-reports-dir "cloud-reports/$build/reports")
fi
import_cmd ${review[@]+"${review[@]}"} ${extra[@]+"${extra[@]}"}
note "installed. Nothing served has changed. To swap it in: scripts/cloud/import-result.sh ${profile:+--profile $profile }--swap $url"
