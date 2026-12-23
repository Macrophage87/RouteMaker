#!/usr/bin/env bash
# Runs a whole cloud rebuild from home with one command: sends the inputs, starts the box,
# runs the rebuild on it through Session Manager, waits for the result, stops the box and
# installs the result here (staging only, unless --swap). Run at home, from the live
# stack's checkout. It drives the other three scripts and adds nothing to them:
# docs/OPERATIONS.md, "Rebuilding on the cloud box" and "The launcher".
#
#   scripts/cloud/launch.sh [options] [RUN_URL]
#   scripts/cloud/launch.sh [options] --attach RUN_URL
#
#   RUN_URL   s3://<bucket>/<prefix>/<run>; without it, the run's folder is made from
#             --bucket, --prefix and --run. Nothing in the repository names the bucket,
#             the account or the instance: they come from the options or the environment.
#
# Steps:
#   1. checks, before anything is sent, each a numbered "Test N of Y ... PASS/FAIL" line:
#      the box can be described (so the sign-in, the instance id and the region are right)
#      and is stopped (or --use-running), the run has no result yet (RUN_URL/out/SHA256SUMS),
#      the box's shutdown behavior is Stop (SKIPPED when it cannot be read), S3 answers three
#      times in a row, and sudo (asked for once, here, and kept fresh for the run, so the
#      install at the end never waits for a password); then send-inputs.sh (skipped with
#      --no-send, to carry on a run whose inputs are sent; it retries and checks each file).
#      A send that stopped (a drop, a PC restart) carries on with the same command and the
#      run's URL, printed before the send: the same dump, only what S3 lacks sent.
#      The whole run's output is kept in
#      ~/cloud-runs/<run>/logs/launch-<utc>.log; its last line says PASSED or FAILED and
#      names that log
#   2. reads the commit from RUN_URL/in/MANIFEST.txt, and checks that every file
#      RUN_URL/in/SHA256SUMS names is there with that sha256: the box never starts before
#      every input has arrived
#   3. `aws ec2 start-instances` on the box, if it is stopped, and waits until it is
#      running and its SSM agent is online
#   4. `aws ssm send-command` (AWS-RunShellScript): on the box, as root, installs the idle
#      stop (box-idle-stop.sh) and the AWS CLI if it is missing (snap) and schedules a
#      power-off for when the command's time is up (a dead-man switch, should this end
#      die), then as ubuntu clones the
#      repository to ~/RouteMaker if it is missing, checks out the run's commit there and
#      runs box-rebuild.sh from it, its output appended to ~/cloud-rebuild.log on the box;
#      it does nothing when the run already has a result
#   5. says you can walk away once box-rebuild.sh holds its lock on the box (asked over
#      SSM), never before; waits for RUN_URL/out/SHA256SUMS (box-rebuild.sh uploads it
#      last), watching the command (get-command-invocation) and the box: a failed
#      command, or a box that stops with no result (a failed rebuild powers itself off; so does a spot reclaim), ends
#      the wait with the reason and the last lines of the box's output
#   6. stops the box, then import-result.sh: install and its dry run; with --swap, the
#      swap after it
# --attach RUN_URL: for a run already running on the box (this end died, or the terminal
# closed, while box-rebuild.sh carries on): no send, no start and no rebuild command, only
# steps 5 and 6, after one SSM check that box-rebuild.sh holds its lock on the box (refused,
# the box left as it is, when it does not). The wait watches the result and the box's state; the box is stopped only once the
# result is there, never if the wait is given up or interrupted, since the rebuild is still
# running on it.
# However it ends, a box this script started and that is still running is stopped (never
# terminated): its disk keeps the run's state, and `launch.sh --no-send RUN_URL` carries
# on where it stopped (add --refire after a failed rebuild); every failure prints that
# command with this run's URL.
#
# Options:
#   --box spot|on-demand which box runs it [$CLOUD_BOX, or spot]: two standing boxes made
#                        from the same launch template, one bought as spot (cheap, can be
#                        reclaimed) and one on-demand (dearer, never reclaimed); everything
#                        else is the same for both
#   --instance-id ID     the spot box [$CLOUD_INSTANCE_ID]
#   --on-demand-instance-id ID
#                        the on-demand box [$CLOUD_ONDEMAND_INSTANCE_ID]
#   --box-region R       the box's region [$CLOUD_BOX_REGION, or us-east-1]
#   --bucket-region R    the bucket's region [$CLOUD_BUCKET_REGION, or us-west-2]
#   --bucket NAME        [$CLOUD_BUCKET]
#   --prefix P           the transfer folder in the bucket
#                        [$CLOUD_PREFIX, or rebuild-checkpoints/transfer]
#   --run NAME           the run's name [cloud-<today, UTC>]
#   --profile NAME       the AWS CLI profile [$CLOUD_PROFILE] (`aws login --remote` first)
#   --live-dir DIR       the live stack's checkout, for send-inputs.sh and import-result.sh
#   --repo-url URL       the box's clone of the repository
#                        [https://github.com/Macrophage87/RouteMaker.git]
#   --allow-dirty        passed to send-inputs.sh
#   --no-send            the inputs are in RUN_URL/in/ already; carry that run on
#   --attach RUN_URL     wait for and finish a run already running on the box (above)
#   --refire             passed to box-rebuild.sh: fire a new job after a failed one; it
#                        resumes what the failed job checkpointed, where unchanged
#   --fresh              with --refire, passed to box-rebuild.sh: the new job starts over
#   --beta               passed to box-rebuild.sh as --beta-bundle (the beta server's bundle;
#                        install it there with import-result.sh --beta)
#   --contours           passed to box-rebuild.sh: also build the topo lines on the box
#   --photon             passed to box-rebuild.sh: also build the place search index on the
#                        box (downloads GraphHopper's dump; only after the owner's yes,
#                        docs/DEPLOYMENT.md "Photon")
#   --census             passed to box-rebuild.sh: also make the Census setting file (people,
#                        homes and jobs near each road; downloads the Census files of the
#                        build's states before it, which the build counts against its own roads;
#                        only after the owner's yes)
#   --notes              passed to box-rebuild.sh: Claude writes the noteless ratings' notes on
#                        the box, signed in as the box (billed to the owner's organization;
#                        only after the owner's yes). Its ids come from CLOUD_NOTES_RULE_ID,
#                        CLOUD_NOTES_ORG_ID, and CLOUD_NOTES_WORKSPACE_ID and
#                        CLOUD_NOTES_SERVICE_ACCOUNT_ID where set (none secret; docs/OPERATIONS.md,
#                        "Notes for the noteless ratings on the box"). This month's spend as home
#                        last saw it (the largest in a notes-cost.txt under ~/cloud-runs) goes as
#                        --notes-spent-usd, as the bucket's copy expires in 14 days. The box
#                        writes the notes after its upload, so the box is stopped only once
#                        RUN_URL/notes/notes.done is there, or the box has powered itself off,
#                        or CLOUD_LAUNCH_NOTES_WAIT_S [4 hours] has passed (a warning)
#   --swap               after the install and its dry run, swap (import-result.sh --swap)
#   --use-running        use a box that is already running; the launcher does not stop
#                        it, but box-rebuild.sh still powers it off at the end
#   --timeout-hours N    give up waiting for the result after N hours [30]
#   --keep-resuming N    spot box only: when the box stops with no result and no failure log
#                        in RUN_URL/failed/ from this run (a spot reclaim), or AWS does not
#                        start it, wait 10 minutes and carry the run on by itself (--no-send, never
#                        --refire: box-rebuild.sh puts the job that lost its worker back and it
#                        resumes from its checkpoints, while --refire forgets that job and the
#                        new one is refused while it is still `doing`), up to N more times
#                        (0 to 20) [20 on the spot box: a reclaimed run resumes itself, the
#                        owner's rule; 0 stops the box and prints the command instead]
#   --dry-run            print the commands and the box's script, run nothing
#   -h, --help
# Environment (for tests): CLOUD_AWS [aws], CLOUD_SEND, CLOUD_IMPORT [the scripts beside
# this one], CLOUD_LAUNCH_POLL_S [60], CLOUD_LAUNCH_START_POLL_S [10],
# CLOUD_LAUNCH_START_WAIT_S [900], CLOUD_LAUNCH_TIMEOUT_S [--timeout-hours in seconds],
# CLOUD_LAUNCH_RESUME_WAIT_S [600, the wait before --keep-resuming carries the run on].
set -Eeuo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=scripts/lib/script-format.sh
. "$here/../lib/script-format.sh"
die() { sf_fail_open; echo "launch: $*" >&2; exit 2; }
note() { echo "launch: $(date -u +%H:%M:%SZ) $*"; }
instance=${CLOUD_INSTANCE_ID:-}
ondemand_instance=${CLOUD_ONDEMAND_INSTANCE_ID:-}
box_kind=${CLOUD_BOX:-spot}
box_region=${CLOUD_BOX_REGION:-us-east-1}
bucket_region=${CLOUD_BUCKET_REGION:-us-west-2}
bucket=${CLOUD_BUCKET:-}
prefix=${CLOUD_PREFIX:-rebuild-checkpoints/transfer}
profile=${CLOUD_PROFILE:-}
repo_url=https://github.com/Macrophage87/RouteMaker.git
run="" url="" live_dir="" allow_dirty=0 send=1 refire=0 beta=0 swap=0 use_running=0
timeout_hours=30 dry_run=0 attach=0 keep_resuming="" resumed=0
fresh=0 contours=0 photon=0 census=0 notes=0
given=("$@")
while [ $# -gt 0 ]; do
	case "$1" in
		--box) [ $# -ge 2 ] || die "$1 needs a value"; box_kind=$2; shift 2 ;;
		--instance-id) [ $# -ge 2 ] || die "$1 needs a value"; instance=$2; shift 2 ;;
		--on-demand-instance-id) [ $# -ge 2 ] || die "$1 needs a value"; ondemand_instance=$2; shift 2 ;;
		--box-region) [ $# -ge 2 ] || die "$1 needs a value"; box_region=$2; shift 2 ;;
		--bucket-region) [ $# -ge 2 ] || die "$1 needs a value"; bucket_region=$2; shift 2 ;;
		--bucket) [ $# -ge 2 ] || die "$1 needs a value"; bucket=$2; shift 2 ;;
		--prefix) [ $# -ge 2 ] || die "$1 needs a value"; prefix=$2; shift 2 ;;
		--run) [ $# -ge 2 ] || die "$1 needs a value"; run=$2; shift 2 ;;
		--profile) [ $# -ge 2 ] || die "$1 needs a value"; profile=$2; shift 2 ;;
		--live-dir) [ $# -ge 2 ] || die "$1 needs a value"; live_dir=$2; shift 2 ;;
		--repo-url) [ $# -ge 2 ] || die "$1 needs a value"; repo_url=$2; shift 2 ;;
		--timeout-hours) [ $# -ge 2 ] || die "$1 needs a value"; timeout_hours=$2; shift 2 ;;
		--keep-resuming) [ $# -ge 2 ] || die "$1 needs a value"; keep_resuming=$2; shift 2 ;;
		--resumed) resumed=1; shift ;; # internal: a --keep-resuming re-run of this run
		--allow-dirty) allow_dirty=1; shift ;;
		--no-send) send=0; shift ;;
		--attach)
			[ $# -ge 2 ] || die "$1 needs the RUN_URL of the run on the box"
			[ -z "$url" ] || die "one RUN_URL only"
			attach=1; send=0; url=$2; shift 2 ;;
		--refire) refire=1; shift ;;
		--fresh) fresh=1; shift ;;
		--beta) beta=1; shift ;;
		--contours) contours=1; shift ;;
		--photon) photon=1; shift ;;
		--census) census=1; shift ;;
		--notes) notes=1; shift ;;
		--swap) swap=1; shift ;;
		--use-running) use_running=1; shift ;;
		--dry-run) dry_run=1; shift ;;
		-h | --help) sed -n '2,/^set -E/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
		-*) die "unknown option $1" ;;
		*) [ -z "$url" ] || die "one RUN_URL only"; url=$1; shift ;;
	esac
done

if [ -z "$url" ]; then
	[ -n "$bucket" ] || die "give RUN_URL, or --bucket (or CLOUD_BUCKET) for the run's folder"
	prefix=${prefix#/}; prefix=${prefix%/}
	url="s3://$bucket/${prefix:+$prefix/}${run:-cloud-$(date -u +%Y%m%d)}"
fi
url=${url%/}
case "$url" in s3://?*/?*) ;; *) die "RUN_URL must be s3://<bucket>/.../<run>, not $url" ;; esac
run=${url##*/}
[[ "$run" =~ ^[a-z0-9][a-z0-9-]{0,62}$ ]] || die "the run name '$run' must be lowercase letters, digits and hyphens"
[[ "$url" =~ ^s3://[a-z0-9.-]+/[A-Za-z0-9._/-]+$ ]] || die "RUN_URL has a character it should not: $url"
[ -z "$ondemand_instance" ] || [[ "$ondemand_instance" =~ ^i-[0-9a-f]{8,17}$ ]] ||
	die "--on-demand-instance-id must look like i-0123456789abcdef0, not $ondemand_instance"
[ -z "$ondemand_instance" ] || [ "$ondemand_instance" != "$instance" ] ||
	die "the on-demand box and the spot box are the same instance, $instance"
if [ "$notes" = 1 ]; then
	[ -n "${CLOUD_NOTES_RULE_ID:-}" ] && [ -n "${CLOUD_NOTES_ORG_ID:-}" ] ||
		die "--notes needs CLOUD_NOTES_RULE_ID and CLOUD_NOTES_ORG_ID: the box's federation rule (docs/OPERATIONS.md, \"Notes for the noteless ratings on the box\")"
	for v in CLOUD_NOTES_RULE_ID CLOUD_NOTES_ORG_ID CLOUD_NOTES_WORKSPACE_ID CLOUD_NOTES_SERVICE_ACCOUNT_ID; do
		[[ "${!v:-}" =~ ^[A-Za-z0-9_-]*$ ]] || die "$v is not an id (letters, digits, - and _): ${!v}"
	done
fi
case "$box_kind" in
	spot) [ -n "$instance" ] || die "no box: give --instance-id (or CLOUD_INSTANCE_ID)" ;;
	on-demand)
		[ -n "$ondemand_instance" ] ||
			die "no on-demand box: give --on-demand-instance-id (or CLOUD_ONDEMAND_INSTANCE_ID); OPERATIONS.md, \"The launcher\", says how to make one"
		instance=$ondemand_instance ;;
	*) die "--box is spot or on-demand, not $box_kind" ;;
esac
[[ "$instance" =~ ^i-[0-9a-f]{8,17}$ ]] || die "--instance-id must look like i-0123456789abcdef0, not $instance"
for r in "$box_region" "$bucket_region"; do
	[[ "$r" =~ ^[a-z]{2}(-[a-z]+)+-[0-9]$ ]] || die "'$r' is not a region name like us-east-1"
done
[[ "$timeout_hours" =~ ^[1-9][0-9]?$ ]] && [ "$timeout_hours" -le 47 ] ||
	die "--timeout-hours must be a whole number from 1 to 47"
[[ "$repo_url" =~ ^https://[A-Za-z0-9._/-]+$ ]] || die "--repo-url must be an https URL"
# A spot run resumes itself after a reclaim unless told not to; the on-demand box is never reclaimed.
if [ -z "$keep_resuming" ]; then
	if [ "$box_kind" = spot ]; then keep_resuming=20; else keep_resuming=0; fi
fi
[[ "$keep_resuming" =~ ^[0-9]{1,2}$ ]] && [ "$keep_resuming" -le 20 ] ||
	die "--keep-resuming must be a whole number from 0 to 20"
[ "$keep_resuming" = 0 ] || [ "$box_kind" = spot ] ||
	die "--keep-resuming is for the spot box: the on-demand box is never reclaimed"
[ "$fresh" = 0 ] || [ "$refire" = 1 ] || die "--fresh goes with --refire"
if [ "$attach" = 1 ]; then
	[ "$refire" = 0 ] && [ "$use_running" = 0 ] && [ "$dry_run" = 0 ] ||
		die "--attach starts nothing: it takes no --refire, --use-running or --dry-run"
fi

AWS=${CLOUD_AWS:-aws}
# shellcheck disable=SC2034 # read by sf_sudo_first (scripts/lib/script-format.sh)
SUDO=${CLOUD_SUDO-sudo}
SEND=${CLOUD_SEND:-$here/send-inputs.sh}
IMPORT=${CLOUD_IMPORT:-$here/import-result.sh}
POLL_S=${CLOUD_LAUNCH_POLL_S:-60}
START_POLL_S=${CLOUD_LAUNCH_START_POLL_S:-10}
START_WAIT_S=${CLOUD_LAUNCH_START_WAIT_S:-900}
TIMEOUT_S=${CLOUD_LAUNCH_TIMEOUT_S:-$((timeout_hours * 3600))}
RESUME_WAIT_S=${CLOUD_LAUNCH_RESUME_WAIT_S:-600}
# The box's notes step waits 3 hours at most for its batches (CLOUD_NOTES_WAIT_S there).
NOTES_WAIT_S=${CLOUD_LAUNCH_NOTES_WAIT_S:-14400}
# The command may run a little longer than the launcher waits; SSM allows 48 hours at most.
exec_timeout=$((timeout_hours * 3600 + 3600))

common=()
[ -z "$profile" ] || common+=(--profile "$profile")
passed=()
[ -z "$profile" ] || passed+=(--profile "$profile")
[ -z "$live_dir" ] || passed+=(--live-dir "$live_dir")

# Every AWS call goes through here: printed (and not run) with --dry-run. The box's own
# region for EC2 and SSM; S3 in the bucket's region.
quoted() {
	local a line=""
	for a in "$@"; do
		if [[ "$a" =~ ^[A-Za-z0-9_./:=@,+-]+$ ]]; then line+=" $a"; else line+=" '${a//\'/\'\\\'\'}'"; fi
	done
	echo "${line# }"
}
show() { echo "  $(quoted "$@")"; }
aws_box() {
	if [ "$dry_run" = 1 ]; then show aws "${common[@]}" --region "$box_region" "$@"; return 0; fi
	"$AWS" "${common[@]}" --region "$box_region" "$@"
}
aws_s3() {
	if [ "$dry_run" = 1 ]; then show aws "${common[@]}" --region "$bucket_region" s3 "$@"; return 0; fi
	"$AWS" "${common[@]}" --region "$bucket_region" s3 "$@"
}
aws_s3api() {
	if [ "$dry_run" = 1 ]; then show aws "${common[@]}" --region "$bucket_region" s3api "$@"; return 0; fi
	"$AWS" "${common[@]}" --region "$bucket_region" s3api "$@"
}
# The other scripts call `aws` without a region; theirs is the bucket's. Both names, so
# an AWS_REGION already in the environment does not win over it.
script() {
	if [ "$dry_run" = 1 ]; then
		show AWS_REGION="$bucket_region" AWS_DEFAULT_REGION="$bucket_region" "$@"
		return 0
	fi
	AWS_REGION=$bucket_region AWS_DEFAULT_REGION=$bucket_region "$@"
}
# The command that carries this run on, for every message that ends a run part way.
# The options given are kept (the box, the regions, --live-dir, --timeout-hours, --beta...),
# less those that name the run, which the URL replaces, and those that only applied once.
kept=()
i=0
while [ "$i" -lt "${#given[@]}" ]; do
	a=${given[$i]}
	case "$a" in
		--run | --bucket | --prefix) i=$((i + 2)) ;;
		--no-send | --refire | --fresh | --dry-run | --resumed) i=$((i + 1)) ;;
		--attach | --keep-resuming) i=$((i + 2)) ;;
		--box | --instance-id | --on-demand-instance-id | --box-region | --bucket-region | --profile | --live-dir | --repo-url | --timeout-hours)
			kept+=("$a" "${given[$((i + 1))]}"); i=$((i + 2)) ;;
		-*) kept+=("$a"); i=$((i + 1)) ;;
		*) i=$((i + 1)) ;; # RUN_URL
	esac
done
resume() {
	quoted scripts/cloud/launch.sh --no-send "${kept[@]}" "$@" "$url"
}
# The same launch again, for a send that stopped (a drop, a PC restart): send-inputs.sh keeps
# the stage and what arrived, and carries a part-sent file on.
again() { quoted scripts/cloud/launch.sh "${kept[@]}" "$url"; }
# On the spot box, where else the run can go when spot room is short.
more_room() {
	[ "$box_kind" = spot ] && [ -n "$ondemand_instance" ] || return 0
	echo ". If spot room stays short, the on-demand box takes the run (it starts the rebuild over there; its inputs are sent already). Stop the spot box $instance first, and any loop that resumes it, so only one box works on the run: $(resume --box on-demand)"
}
# --keep-resuming: after a spot reclaim (or no spot room to start), wait, then run this
# script again on the inputs already sent, with one try fewer, and without --refire (the
# job the reclaim interrupted resumes from its checkpoints). A failure log in
# RUN_URL/failed/ means the rebuild itself failed: that is for a person to read, so no.
# Returns only when it does not carry the run on; the caller then fails as before.
carry_on() { # why
	[ "$keep_resuming" -gt 0 ] && [ "$box_kind" = spot ] && [ "$attach" = 0 ] && [ "$dry_run" = 0 ] ||
		return 0
	# Only a log written since the first launch of this chain counts: an older one is a
	# failure a person has read already. Not knowing (S3 unreadable) is not carrying on.
	local listing rc=0 newest
	listing=$(aws_s3 ls "$url/failed/" 2>/dev/null) || rc=$?
	case "$rc" in
		0 | 1) ;;
		*)
			note "--keep-resuming: cannot read $url/failed/ (aws exited $rc), so a failed rebuild cannot be ruled out; not carrying on"
			return 0 ;;
	esac
	newest=$(awk '$NF ~ /^rebuild-.*\.log\.gz$/ {print $1" "$2}' <<<"$listing" | sort | tail -n1)
	if [ -n "$newest" ] && [ "$(date -d "$newest" +%s 2>/dev/null || echo 0)" -ge "$chain_began" ]; then
		note "--keep-resuming: $url/failed/ has a failure log from this run, so this is a failed rebuild, not a reclaim; not carrying on"
		return 0
	fi
	trap 'exit 130' INT # it may come from where the start ignores them
	trap 'exit 143' TERM HUP
	stop_box
	note "$1; --keep-resuming: carrying the run on in $((RESUME_WAIT_S / 60)) minutes ($((keep_resuming - 1)) more tries after that)"
	sleep "$RESUME_WAIT_S"
	trap - EXIT
	CLOUD_LAUNCH_CHAIN_BEGAN=$chain_began exec bash "$0" --no-send --resumed "${kept[@]}" \
		--keep-resuming "$((keep_resuming - 1))" "$url"
}
# When the first launch of a --keep-resuming chain began (failure logs older than it are old).
chain_began=${CLOUD_LAUNCH_CHAIN_BEGAN:-$(date +%s)}
box_state() { aws_box ec2 describe-instances --instance-ids "$instance" \
	--query 'Reservations[0].Instances[0].State.Name' --output text; }

# --- the box's script --------------------------------------------------------------------
# Runs as root through AWS-RunShellScript. The values are fixed here and checked above;
# the script travels base64-encoded, so no quoting survives the trip through JSON.
box_args=()
[ "$refire" = 0 ] || box_args+=(--refire)
[ "$fresh" = 0 ] || box_args+=(--fresh)
[ "$beta" = 0 ] || box_args+=(--beta-bundle)
[ "$contours" = 0 ] || box_args+=(--contours)
[ "$photon" = 0 ] || box_args+=(--photon)
[ "$census" = 0 ] || box_args+=(--census)
if [ "$notes" = 1 ]; then
	box_args+=(--notes)
	for pair in "--notes-rule:${CLOUD_NOTES_RULE_ID:-}" "--notes-org:${CLOUD_NOTES_ORG_ID:-}" \
		"--notes-workspace:${CLOUD_NOTES_WORKSPACE_ID:-}" \
		"--notes-service-account:${CLOUD_NOTES_SERVICE_ACCOUNT_ID:-}"; do
		[ -z "${pair#*:}" ] || box_args+=("${pair%%:*}" "${pair#*:}")
	done
	# This month's spend as home last saw it: the largest "$X spent in <this month>" in the
	# notes-cost.txt files import-result.sh fetched. The bucket's spend.json, under
	# rebuild-checkpoints/, expires after 14 days; the box takes the larger of the two.
	month=$(date -u +%Y-%m)
	home_spent=$(find "${CLOUD_RUNS:-$HOME/cloud-runs}" -maxdepth 5 -type f -name notes-cost.txt \
		-exec cat {} + 2>/dev/null |
		sed -n "s/.*\\\$\([0-9][0-9]*\(\.[0-9][0-9]*\)\{0,1\}\) spent in $month\b.*/\1/p" |
		sort -g | tail -n1) || home_spent=""
	if [[ "$home_spent" =~ ^[0-9]{1,6}(\.[0-9]{1,4})?$ ]]; then
		box_args+=(--notes-spent-usd "$home_spent")
	fi
fi
ubuntu_script() {
	printf 'run_url=%q commit=%q repo_url=%q bucket_region=%q marker=%q\n' \
		"$url" "$1" "$repo_url" "$bucket_region" "$2"
	printf 'box_args=('
	[ "${#box_args[@]}" = 0 ] || printf '%q ' "${box_args[@]}"
	printf ')\n'
	cat <<'EOF'
set -euo pipefail
export PATH="$PATH:/snap/bin" AWS_REGION="$bucket_region" AWS_DEFAULT_REGION="$bucket_region"
# SSM may run a command again after the box restarts. One for an older run must not touch
# the run the box is on now (box-rebuild.sh would power it off at its end)...
current=$(cut -d' ' -f2 "$marker" 2>/dev/null || true)
if [ "$current" != "$run_url" ]; then
	echo "launch: the box is on ${current:-no run}, not $run_url; nothing to do"
	exit 0
fi
# ...and a run that has its result is done.
if aws s3 ls "$run_url/out/SHA256SUMS" >/dev/null 2>&1; then
	echo "launch: $run_url already has its result; nothing to do"
	exit 0
fi
cd "$HOME"
if [ ! -d RouteMaker/.git ]; then
	echo "launch: cloning $repo_url into ~/RouteMaker (one-time setup)"
	git clone --quiet "$repo_url" RouteMaker
fi
cd RouteMaker
git fetch --quiet --tags origin
git checkout --quiet --detach "$commit"
echo "launch: running scripts/cloud/box-rebuild.sh ${box_args[*]} $run_url at commit $commit; its log is ~/cloud-rebuild.log"
rc=0
scripts/cloud/box-rebuild.sh "${box_args[@]}" "$run_url" >>"$HOME/cloud-rebuild.log" 2>&1 </dev/null || rc=$?
echo "launch: box-rebuild.sh exited $rc; the end of ~/cloud-rebuild.log:"
tail -n 40 "$HOME/cloud-rebuild.log"
exit "$rc"
EOF
}
# The run marker: "<when launched> <RUN_URL>" of the newest launch, so a command SSM runs
# again later knows whether it is still the box's run.
launched=$(date +%s)
marker_path=${CLOUD_LAUNCH_MARKER:-/var/lib/routemaker-launch/current}
# The box's idle stop (box-idle-stop.sh), installed by every command: WATCH is the folder of
# the runs' folders, whose in/ it watches for inputs arriving.
idle_root=${CLOUD_LAUNCH_IDLE_ROOT:-}
root_script() {
	printf 'ubuntu_b64=%q deadman_min=%q marker=%q launched=%q run_url=%q\n' \
		"$(ubuntu_script "$1" "$marker_path" | base64 | tr -d '\n')" "$((exec_timeout / 60))" \
		"$marker_path" "$launched" "$url"
	printf 'idle_b64=%q idle_root=%q watch=%q bucket_region=%q\n' \
		"$(gzip -9c <"$here/box-idle-stop.sh" | base64 | tr -d '\n')" "$idle_root" "${url%/*}" "$bucket_region"
	cat <<'EOF'
set -euo pipefail
export PATH="$PATH:/snap/bin"
newest=$(cut -d' ' -f1 "$marker" 2>/dev/null || echo 0)
if [[ "$newest" =~ ^[0-9]+$ ]] && [ "$newest" -gt "$launched" ]; then
	echo "launch: a newer launch ($(cat "$marker")) owns this box; this older command does nothing"
	exit 0
fi
mkdir -p "$(dirname "$marker")"
echo "$launched $run_url" >"$marker"
chmod 0644 "$marker"
# The dead-man switch: should the launcher at home die, the box still powers off (a stop,
# with the launch template's shutdown behaviour) when the command's time is up.
shutdown -P "+$deadman_min" "RouteMaker launch: the command's time is up" ||
	echo "launch: WARNING: could not schedule the power-off"
# The idle stop, first: a box whose job never starts stops itself. A failure is a warning.
if ! (g=$(mktemp /tmp/routemaker-idle.XXXXXX) && trap 'rm -f "$g"' EXIT &&
	echo "$idle_b64" | base64 -d | gzip -dc >"$g" &&
	CLOUD_IDLE_ROOT=$idle_root bash "$g" install "$watch" "$bucket_region" >/dev/null 2>&1); then
	echo "launch: WARNING: could not install the idle stop (box-idle-stop.sh)"
fi
if ! command -v aws >/dev/null 2>&1; then
	echo "launch: installing the AWS CLI (one-time setup)"
	snap install aws-cli --classic
fi
f=$(mktemp /tmp/routemaker-launch.XXXXXX)
echo "$ubuntu_b64" | base64 -d >"$f"
chmod 0644 "$f"
exec sudo -iu ubuntu bash "$f"
EOF
}

# --- the end, however it comes -----------------------------------------------------------
started=0 stopped=0
stop_box() {
	[ "$started" = 1 ] && [ "$stopped" = 0 ] || return 0
	stopped=1
	local s
	s=$(box_state 2>/dev/null) || s=unknown
	case "$s" in
		stopping | stopped) note "the box $instance is $s" || true ;;
		*)
			# Running, or unknown (signed out?): try the stop first, talk after, so a closed
			# terminal cannot get in its way.
			if aws_box ec2 stop-instances --instance-ids "$instance" --output text >/dev/null 2>&1; then
				note "stopped the box $instance (a stop, never a terminate; its disk keeps the run)" || true
			else
				note "WARNING: could not stop $instance ($s); stop it in the console (EC2, Instances, Stop)" || true
			fi ;;
	esac
}
# shellcheck disable=SC2329 # invoked by the traps below
on_exit() {
	local rc=$?
	trap - EXIT
	# The import step's copy of its output (step 6), however the run ends.
	[ -z "${import_log:-}" ] || rm -f "$import_log"
	stop_box
	sf_finish "$rc"
	exit "$rc"
}
trap on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
fail() { sf_fail_open; echo "launch: $*" >&2; exit 1; }

# The owner's format: numbered checks first (with the sudo prompt among them), a log of the
# whole run at home, and PASSED or FAILED with that log's path at the end.
if [ "$dry_run" = 1 ]; then
	sf_begin launch 0
	note "--dry-run: these are the commands, in order; nothing is run"
else
	if [ "$attach" = 1 ]; then sf_begin launch 3; else sf_begin launch 6; fi
	sf_log_to "${CLOUD_RUNS:-$HOME/cloud-runs}/$run/logs/launch-$(date -u +%Y%m%dT%H%M%SZ).log"
fi
note "run $run at $url; the $box_kind box $instance in $box_region, the bucket in $bucket_region"

# --- 1. checks, then the inputs ---------------------------------------------------------
wait_for() { # what, seconds, test command...
	local what=$1 limit=$2 waited=0
	shift 2
	until "$@"; do
		[ "$waited" -lt "$limit" ] || fail "$what after $((limit / 60)) minutes; giving up. Then: $(resume)$(more_room)"
		sleep "$START_POLL_S"
		waited=$((waited + START_POLL_S))
	done
}
is_stopped() { [ "$(box_state 2>/dev/null)" = stopped ]; }
is_running() { [ "$(box_state 2>/dev/null)" = running ]; }
ssm_online() {
	[ "$(aws_box ssm describe-instance-information \
		--filters "Key=InstanceIds,Values=$instance" \
		--query 'InstanceInformationList[0].PingStatus' --output text 2>/dev/null)" = Online ]
}
# Whether box-rebuild.sh runs on the box, asked over SSM: it holds its lock
# (~ubuntu/cloud-runs/.box-rebuild.lock) for as long as it runs. Read from /proc/locks, never
# by taking the lock (a `flock -n` here could make a starting box-rebuild.sh think another
# copy runs). 0 running, 1 not, 2 no answer.
box_rebuild_running() { # comment
	local id out tries=0
	local check='l=/home/ubuntu/cloud-runs/.box-rebuild.lock; if i=$(stat -c %i $l 2>/dev/null) && grep -q \":$i \" /proc/locks; then echo box-rebuild-running; else echo box-rebuild-idle; fi'
	id=$(aws_box ssm send-command --instance-ids "$instance" --document-name AWS-RunShellScript \
		--comment "RouteMaker $1 $run" --parameters "{\"commands\":[\"$check\"]}" \
		--query Command.CommandId --output text 2>/dev/null) || return 2
	[ -n "$id" ] && [ "$id" != None ] || return 2
	while [ "$tries" -lt 30 ]; do
		out=$(aws_box ssm get-command-invocation --command-id "$id" --instance-id "$instance" \
			--query '[Status,StandardOutputContent]' --output text 2>/dev/null) || out=""
		case "$out" in
			Success*box-rebuild-running*) return 0 ;;
			Success*box-rebuild-idle*) return 1 ;;
			Failed* | Cancelled* | TimedOut*) return 2 ;;
		esac
		sleep "$START_POLL_S"
		tries=$((tries + 1))
	done
	return 2
}
# Before send-inputs.sh asks for sudo and uploads gigabytes: a wrong id, region or
# sign-in, or a box another run is using, fails here.
if [ "$attach" = 1 ]; then
	sf_test "the box $instance answers (sign-in, instance id, region)"
	state=$(box_state) ||
		die "cannot describe $instance in $box_region: signed in (aws login --remote${profile:+ --profile $profile})? the right --instance-id and --box-region?"
	sf_pass
	sf_test "the box carries this run on, or the run has its result"
	if ! aws_s3 ls "$url/out/SHA256SUMS" >/dev/null 2>&1; then
		case "$state" in
			pending | running) ;;
			*) die "the box $instance is $state and $url has no result yet: nothing to attach to. Carry the run on: $(resume)" ;;
		esac
		wait_for "the box is not running" "$START_WAIT_S" is_running
		wait_for "the box's SSM agent is not online" "$START_WAIT_S" ssm_online
		rc=0
		box_rebuild_running "attach check" || rc=$?
		case "$rc" in
			0) ;;
			1) die "box-rebuild.sh is not running on the box $instance (nothing holds its lock) and $url has no result: nothing to attach to. The box is left as it is. Carry the run on: $(resume)" ;;
			*) die "could not ask the box $instance over SSM whether box-rebuild.sh runs (signed in? its SSM agent?); nothing is waited for. Look with Session Manager (tail ~/cloud-rebuild.log), or try --attach again" ;;
		esac
	fi
	sf_pass
	sf_test "sudo, for the install at the end"
	sf_sudo_first "the install at the end (import-result.sh)" || die "sudo was not given; nothing was waited for"
	sf_pass
	note "--attach: waiting for the run already on the box; nothing is sent or started"
elif [ "$dry_run" = 1 ]; then
	box_state
	aws_s3 ls "$url/out/SHA256SUMS"
else
	sf_test "the box $instance answers (sign-in, instance id, region)"
	state=$(box_state) ||
		die "cannot describe $instance in $box_region: signed in (aws login --remote${profile:+ --profile $profile})? the right --instance-id and --box-region? the permissions in OPERATIONS.md?"
	sf_pass
	sf_test "the box is free for this run ($state)"
	case "$state" in
		stopped | stopping) ;;
		pending | running)
			# A --keep-resuming re-run: the persistent spot request started this run's box
			# again by itself after the reclaim.
			[ "$use_running" = 1 ] || [ "$resumed" = 1 ] ||
				die "the box $instance is already $state. If it is carrying this run on (it resumes itself after a spot reclaim), follow it with: $(quoted scripts/cloud/launch.sh "${kept[@]}" --attach "$url"). If another run is using it, wait for that one; otherwise stop it, or pass --use-running (the launcher then does not stop it; box-rebuild.sh still powers it off at the end)" ;;
		*) die "the box $instance is $state; it cannot be started" ;;
	esac
	sf_pass
	sf_test "the run has no result yet"
	rc=0
	aws_s3 ls "$url/out/SHA256SUMS" >/dev/null 2>&1 || rc=$?
	case "$rc" in
		0) die "$url already has a result. Install it with scripts/cloud/import-result.sh $url, or name a new run (--run)" ;;
		1) ;; # nothing there
		*) die "cannot read $url (aws exited $rc): signed in? the right --bucket-region? the permissions in OPERATIONS.md?" ;;
	esac
	sf_pass
	# The box stops itself (box-rebuild.sh's power-off, the idle stop): with any shutdown
	# behavior but Stop, that would terminate it and lose its disk.
	sf_test "the box's own power-off stops it, never terminates it"
	rc=0
	behavior=$(aws_box ec2 describe-instance-attribute --instance-id "$instance" \
		--attribute instanceInitiatedShutdownBehavior \
		--query InstanceInitiatedShutdownBehavior.Value --output text 2>/dev/null) || rc=$?
	case "$rc:$behavior" in
		0:stop) sf_pass ;;
		0:*) die "the box's shutdown behavior is '$behavior', so a power-off would terminate it. Set it to Stop in EC2 (Instance settings, Change shutdown behavior)" ;;
		*) sf_skip "needs ec2:DescribeInstanceAttribute" ;;
	esac
	# Before hours of upload: S3 answers three times in a row, each within the timeouts. A
	# head-object of a key nobody writes needs no s3:ListBucket (the launcher lacks it): 0 or
	# 254 (S3's own 403/404) is an answer; 255 is no connection.
	sf_test "S3 answers three times in a row"
	nb=${url#s3://}; nb=${nb%%/*}
	for try in 1 2 3; do
		rc=0
		aws_s3api head-object --bucket "$nb" --key "${url#s3://"$nb"/}/in/.s3-check" \
			--cli-connect-timeout 10 --cli-read-timeout 20 >/dev/null 2>&1 || rc=$?
		[ "$rc" = 0 ] || [ "$rc" = 254 ] ||
			die "S3 did not answer (try $try of 3, aws exited $rc); nothing was sent. Check the network and launch again"
	done
	sf_pass
	sf_test "sudo, for the inputs now and the install at the end"
	sf_sudo_first "the inputs (send-inputs.sh) and the install at the end (import-result.sh)" ||
		die "sudo was not given; nothing was sent or started"
	sf_pass
fi
if [ "$attach" = 1 ]; then
	:
elif [ "$send" = 1 ]; then
	note "sending the inputs (send-inputs.sh). If this stops (a PC restart), carry on with: $(again)"
	sargs=("${passed[@]}")
	[ "$allow_dirty" = 0 ] || sargs+=(--allow-dirty)
	script "$SEND" "${sargs[@]}" "$url" ||
		fail "send-inputs.sh failed; the box was not started. Carry on with: $(again)"
else
	note "--no-send: using the inputs already in $url/in/"
fi

# --- 2. the commit -----------------------------------------------------------------------
if [ "$attach" = 1 ]; then
	commit="" # the box has it already
elif [ "$dry_run" = 1 ]; then
	aws_s3 cp "$url/in/MANIFEST.txt" -
	commit="<the commit in MANIFEST.txt>"
else
	manifest=$(aws_s3 cp "$url/in/MANIFEST.txt" - 2>/dev/null) ||
		die "$url/in/ has no MANIFEST.txt: the inputs were not sent. Send them: scripts/cloud/launch.sh${profile:+ --profile $profile} $url"
	commit=$(sed -n 's/^commit=//p' <<<"$manifest" | tail -n1)
	[[ "$commit" =~ ^[0-9a-f]{40}$ ]] || die "$url/in/MANIFEST.txt names no commit"
	note "the box builds commit $commit"
fi

# --- 2b. every input has arrived, before the box starts ---------------------------------
# SHA256SUMS (sent last) is there, and each file it names is there with that sha256 (kept
# with each file by send-inputs.sh; a file sent before it kept one can only be found).
inputs_arrived() {
	local sums sum name got bucket key
	bucket=${url#s3://}; bucket=${bucket%%/*}; key=${url#s3://"$bucket"/}/in
	sums=$(aws_s3 cp "$url/in/SHA256SUMS" - 2>/dev/null) ||
		{ echo "$url/in/ has no SHA256SUMS (the upload did not finish)"; return 1; }
	while read -r sum name; do
		[ -n "$name" ] || continue
		got=$(aws_s3api head-object --bucket "$bucket" --key "$key/$name" \
			--query Metadata.sha256 --output text 2>/dev/null) ||
			{ echo "$name is not in $url/in/"; return 1; }
		[ "$got" = None ] || [ "$got" = "$sum" ] ||
			{ echo "$name in $url/in/ is not the file SHA256SUMS names"; return 1; }
	done <<<"$sums"
}
if [ "$dry_run" = 1 ]; then
	aws_s3 cp "$url/in/SHA256SUMS" -
	aws_s3api head-object --bucket "<bucket>" --key "<each file it names>" --query Metadata.sha256 --output text
elif [ "$attach" = 0 ]; then
	why=$(inputs_arrived) ||
		fail "not every input has arrived: $why. The box was not started. Send them again: $(again)"
	note "every input has arrived in $url/in/ (checked against SHA256SUMS)"
fi

# --- 3. the box --------------------------------------------------------------------------
if [ "$attach" = 1 ]; then
	:
elif [ "$dry_run" = 1 ]; then
	aws_box ec2 start-instances --instance-ids "$instance"
	aws_box ssm describe-instance-information --filters "Key=InstanceIds,Values=$instance" \
		--query 'InstanceInformationList[0].PingStatus' --output text
else
	# Again: sending took a while.
	state=$(box_state) || die "cannot describe $instance any more (signed out?). Then: $(resume)"
	if [ "$state" = stopping ]; then
		note "the box is stopping; waiting for it to stop before starting it"
		wait_for "the box did not stop" "$START_WAIT_S" is_stopped
		state=stopped
	fi
	case "$state" in
		stopped)
			note "starting the box $instance"
			# No signal between the start and `started=1`, or the trap would not stop it.
			trap '' INT TERM HUP
			if ! aws_box ec2 start-instances --instance-ids "$instance" --output text >/dev/null; then
				carry_on "AWS did not start $instance"
				fail "AWS did not start $instance ($([ "$box_kind" = spot ] && echo "no spot room just now is the usual reason" || echo "no on-demand room of that type in its zone just now, or the sign-in"))$(more_room). Try again later: $(resume)"
			fi
			started=1
			trap 'exit 130' INT
			trap 'exit 143' TERM HUP ;;
		pending | running)
			if [ "$use_running" = 0 ] && [ "$resumed" = 1 ]; then
				# Restarted by AWS after the reclaim: this run's box, so stopped as a started one.
				started=1
				note "the box $instance is $state again (AWS restarted it after the reclaim); carrying the run on there"
			else
				[ "$use_running" = 1 ] ||
					die "the box $instance was started while the inputs were sent: another run may be using it. Then: $(resume)"
				note "--use-running: using the box as it is; the launcher does not stop it (box-rebuild.sh powers it off at the end)"
			fi ;;
		*) die "the box $instance is $state; it cannot be started" ;;
	esac
	note "waiting for the box to run and for its SSM agent"
	wait_for "the box is not running" "$START_WAIT_S" is_running
	wait_for "the box's SSM agent is not online" "$START_WAIT_S" ssm_online
	note "the box is up"
fi

# --- 4. the rebuild ----------------------------------------------------------------------
b64=$(root_script "$commit" | base64 | tr -d '\n')
params="{\"commands\":[\"echo $b64 | base64 -d >/tmp/rm-root.sh && bash /tmp/rm-root.sh\"],\"executionTimeout\":[\"$exec_timeout\"]}"
if [ "$dry_run" = 1 ]; then
	aws_box ssm send-command --instance-ids "$instance" --document-name AWS-RunShellScript \
		--comment "RouteMaker rebuild $run" --parameters "<the script below, base64>" \
		--query Command.CommandId --output text
	echo "  The box runs, as root:"
	root_script "$commit" | sed 's/^ubuntu_b64=[^ ]* /ubuntu_b64=<the script below> /; s/^/    | /'
	echo "  and as ubuntu:"
	ubuntu_script "$commit" "$marker_path" | sed 's/^/    | /'
	aws_box ssm get-command-invocation --command-id "<command-id>" --instance-id "$instance" \
		--query Status --output text
	aws_s3 ls "$url/out/SHA256SUMS"
	echo "  (every ${POLL_S}s, for at most $timeout_hours hours)"
	if [ "$notes" = 1 ]; then
		aws_s3 ls "$url/notes/notes.done"
		echo "  (every ${POLL_S}s, for at most $((NOTES_WAIT_S / 60)) minutes, or until the box powers off)"
	fi
	aws_box ec2 stop-instances --instance-ids "$instance"
	iargs=("${passed[@]}")
	script "$IMPORT" "${iargs[@]}" "$url"
	[ "$swap" = 0 ] || script "$IMPORT" "${iargs[@]}" --swap "$url"
	exit 0
fi
if [ "$attach" = 1 ]; then
	command_id=""
else
	note "starting the rebuild on the box (box-rebuild.sh; hours)"
	command_id=$(aws_box ssm send-command --instance-ids "$instance" --document-name AWS-RunShellScript \
		--comment "RouteMaker rebuild $run" --parameters "$params" \
		--query Command.CommandId --output text) || fail "ssm send-command failed"
	[ -n "$command_id" ] && [ "$command_id" != None ] || fail "ssm send-command returned no command id"
	note "command $command_id sent; waiting for the rebuild to start on the box"
fi

# --- 5. the wait -------------------------------------------------------------------------
box_output() {
	[ -n "$command_id" ] || { echo "  box | (attached: read ~/cloud-rebuild.log on the box)"; return 0; }
	aws_box ssm get-command-invocation --command-id "$command_id" --instance-id "$instance" \
		--query '[StandardOutputContent,StandardErrorContent]' --output text 2>/dev/null |
		tail -n 40 | sed 's/^/  box | /' || true
}
# A failed box-rebuild.sh uploads its logs to RUN_URL/failed/ before it powers off: say
# where, and show the end of the newest rebuild log, so a failure is read from here.
failed_log() {
	local name
	name=$(aws_s3 ls "$url/failed/" 2>/dev/null | awk '{print $NF}' | grep '^rebuild-.*\.log\.gz$' |
		sort | tail -n1) || name=""
	if [ -z "$name" ]; then
		echo "launch: no log reached $url/failed/ (the box stopped before it could send one)" >&2
		return 0
	fi
	echo "launch: the rebuild's log is $url/failed/$name (and box-rebuild-*.log.gz beside it); its end:" >&2
	{ aws_s3 cp "$url/failed/$name" - 2>/dev/null | gzip -dc 2>/dev/null | tail -n 40 |
		sed 's/^/  log | /'; } >&2 || true
}
began=$(date +%s)
deadline=$((began + TIMEOUT_S))
last_report=$began
failing=0
# Walking away is said only once box-rebuild.sh holds its lock on the box (asked over SSM
# while the command runs, up to 15 times), never when the checks pass.
confirm_tries=0
[ "$attach" = 0 ] || confirm_tries=15
while :; do
	if aws_s3 ls "$url/out/SHA256SUMS" >/dev/null 2>&1; then
		break
	fi
	if [ "$attach" = 1 ]; then
		status=attached
	else
		status=$(aws_box ssm get-command-invocation --command-id "$command_id" --instance-id "$instance" \
			--query Status --output text 2>/dev/null) || status=""
	fi
	state=$(box_state 2>/dev/null) || state=""
	if [ -z "$status" ] || [ -z "$state" ]; then
		# Usually a sign-in that ran out (a command just sent can also be unknown for a moment).
		# The box carries on regardless, and powers off at the end.
		failing=$((failing + 1))
		if [ "$failing" = 3 ] || [ $((failing % 10)) = 0 ]; then
			note "WARNING: AWS calls are failing (signed out? run \`aws login --remote${profile:+ --profile $profile}\` in another window); still waiting"
		fi
	else
		failing=0
	fi
	if [ "$status" = InProgress ] && [ "$confirm_tries" -lt 15 ]; then
		confirm_tries=$((confirm_tries + 1))
		if box_rebuild_running "job check"; then
			confirm_tries=15
			note "the rebuild is running on the box. You can walk away; if this window closes, resume with: $(quoted scripts/cloud/launch.sh "${kept[@]}" --attach "$url")"
		elif [ "$confirm_tries" = 15 ]; then
			note "WARNING: could not confirm that box-rebuild.sh runs on the box; keep this window open"
		fi
	fi
	case "$status" in
		Failed | Cancelled | TimedOut | Cancelling)
			aws_s3 ls "$url/out/SHA256SUMS" >/dev/null 2>&1 && break
			echo "launch: the rebuild command ended $status on the box. Its output:" >&2
			box_output >&2
			failed_log
			# A reclaim often shows first as the command failing (exit 143) while the box stops.
			case "$state" in
				stopping | stopped)
					if [ "$started" = 1 ]; then
						aws_box ec2 stop-instances --instance-ids "$instance" --output text >/dev/null 2>&1 || true
					fi
					stopped=1
					carry_on "the rebuild command ended $status and the box is $state" ;;
			esac
			fail "no result. Read ~/cloud-rebuild.log on the box (Session Manager), then carry the run on: $(resume) (with --refire after a failed rebuild: $(resume --refire))" ;;
		Success)
			aws_s3 ls "$url/out/SHA256SUMS" >/dev/null 2>&1 && break
			box_output >&2
			fail "box-rebuild.sh finished but $url/out/ has no SHA256SUMS. Read ~/cloud-rebuild.log on the box, then: $(resume)" ;;
	esac
	case "$state" in
		stopping | stopped | shutting-down | terminated)
			aws_s3 ls "$url/out/SHA256SUMS" >/dev/null 2>&1 && break
			box_output >&2
			failed_log
			# A spot reclaim stops the box too, and a persistent request starts it again when
			# AWS has room, to sit idle. Our own stop, even on a stopped box, is meant to make
			# it a stop of ours, which is not restarted (OPERATIONS.md, "The launcher"). Only
			# for a box this launcher started: one it was given is not its to stop.
			if [ "$started" = 1 ]; then
				aws_box ec2 stop-instances --instance-ids "$instance" --output text >/dev/null 2>&1 ||
					note "WARNING: could not stop $instance again; check in the console that it stays stopped"
			fi
			stopped=1
			case "$state" in stopping | stopped) carry_on "the box $state with no result" ;; esac
			fail "the box $state with no result: a failed rebuild (it powers itself off; its log is in $url/failed/ and under ~/cloud-runs/$run/ on the box)$([ "$box_kind" = spot ] && echo " or a spot reclaim"). Carry the run on: $(resume) (after a failed rebuild: $(resume --refire))$(more_room)" ;;
	esac
	now=$(date +%s)
	[ "$now" -lt "$deadline" ] ||
		fail "no result after $((TIMEOUT_S / 3600)) hours (command ${status:-unknown}); $([ "$started" = 1 ] && echo "stopping the box" || echo "the box is not this launcher's to stop, so it is left running: stop it in the console when done"). Its state is kept; carry the run on: $(resume)"
	if [ $((now - last_report)) -ge 600 ]; then
		el=$((now - began))
		note "still rebuilding: $((el / 3600))h$(printf %02d $((el % 3600 / 60)))m, command ${status:-unknown}, box ${state:-unknown}"
		last_report=$now
	fi
	sleep "$POLL_S"
done
note "the result is at $url/out/"

# --- 5b. the notes (--notes) -------------------------------------------------------------
# box-rebuild.sh writes them after the upload, so the box is left to finish them: until
# RUN_URL/notes/notes.done (sent last, however the step went), the box powering itself off, or
# NOTES_WAIT_S. The notes are a warning at most: none of these fails the run.
if [ "$notes" = 1 ]; then
	note "waiting for the box's notes (written after the upload; $((NOTES_WAIT_S / 60)) minutes at most)"
	notes_deadline=$(($(date +%s) + NOTES_WAIT_S))
	while :; do
		if aws_s3 ls "$url/notes/notes.done" >/dev/null 2>&1; then
			note "the notes step has ended on the box: $url/notes/"
			break
		fi
		state=$(box_state 2>/dev/null) || state=""
		case "$state" in
			stopping | stopped | shutting-down | terminated)
				note "WARNING: the box is $state with no notes.done; import-result.sh fetches whatever reached $url/notes/"
				break ;;
		esac
		if [ "$(date +%s)" -ge "$notes_deadline" ]; then
			note "WARNING: no notes.done after $((NOTES_WAIT_S / 60)) minutes; stopping the box anyway. Its notes step carries on where it stopped the next time box-rebuild.sh $url runs on the box (docs/OPERATIONS.md, \"Notes for the noteless ratings on the box\")"
			break
		fi
		sleep "$POLL_S"
	done
fi

# --- 6. home -----------------------------------------------------------------------------
# An attached run's box is this run's, now done: stopped as a started one is.
[ "$attach" = 0 ] || started=1
stop_box
note "installing the result here (import-result.sh, then its dry run; nothing served changes)"
# Its output is read as well as shown: "done: installed as staging" is said only when the
# real install ran, which ends with its own "import-result: installed." line (cloud-20261016b
# ran with the import step switched off and still said it).
import_log=$(mktemp "${TMPDIR:-/tmp}/routemaker-import.XXXXXX")
script "$IMPORT" "${passed[@]}" "$url" | tee "$import_log" ||
	fail "import-result.sh failed; fix what it says and run scripts/cloud/import-result.sh $url"
installed=0
grep -q '^import-result: installed\.' "$import_log" && installed=1
if [ "$installed" = 0 ] && [ "$dry_run" = 0 ]; then
	note "the import step did not install the result here (it did not report \"installed\"); install it with scripts/cloud/import-result.sh${profile:+ --profile $profile} $url"
elif [ "$swap" = 1 ]; then
	note "--swap: swapping the result in (import-result.sh --swap)"
	script "$IMPORT" "${passed[@]}" --swap "$url" || fail "the swap failed; see import-result.sh's message above"
	note "done: swapped. Now the post-swap closure probes (OPERATIONS.md, \"Bicycle closures in the tiles\", step 3)"
elif [ "$dry_run" = 1 ]; then
	note "dry run: nothing was installed"
else
	note "done: installed as staging. Read the dry run above, then: scripts/cloud/import-result.sh${profile:+ --profile $profile} --swap $url"
fi
[ "$beta" = 0 ] || note "and on the beta server: scripts/cloud/import-result.sh --beta $url"
