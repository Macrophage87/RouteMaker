#!/usr/bin/env bash
# Several cloud builds, one after another, on the box. Run at home; the PC can be off once `start`
# has said so. docs/OPERATIONS.md, "Several builds in a row".
#
#   scripts/cloud/queue.sh start [--check] FILE   check every run, then start the first
#   scripts/cloud/queue.sh status                 what is done, running, queued and failed
#   scripts/cloud/queue.sh stop                   start nothing after the run under way
#   scripts/cloud/queue.sh busy INSTANCE          for launch.sh: exit 0 when a queue has that box
#
# FILE has one run a line, in order: its name, then launch.sh's options for it. Blank lines and
# lines that begin with # are skipped. Each run's inputs must be in S3 already (send-inputs.sh, or
# its --restamp for the same dump).
#
#   ohio-valley-20270104   --beta --keep --census
#   great-lakes-20270104   --beta --keep --disk-gb 200
#
# The options a line may have: --beta, --pack-graphs, --contours, --photon, --basemap, --census,
# --keep, --refire, --fresh, --rebuild-memory, --contours-memory, --deadline-hours (46 at most),
# --places-limit-min, --report-wait-min, --disk-gb, --rate-areas, --graph-parallelism,
# --conflation-workers, --extract-writers. Not --notes.
#
# start makes every check first, then writes the list to S3 (<transfer folder>/queue-<id>.txt, never
# changed after) and launches the first run with launch.sh. A run that has its result is left out,
# so the same file goes on after a failure; a run whose rebuild failed needs --refire on its line.
# `stop` writes queue-<id>.stop, and nothing else does; `status` reads what each run writes itself.
# The box does the rest (box-queue.sh). Nothing is installed: results wait for import-result.sh.
#
# Options:
#   --check            start: the checks alone; nothing is written or started
#   --box spot|on-demand  as launch.sh's [$CLOUD_BOX, or spot]
#   --profile NAME     the AWS CLI profile [$CLOUD_PROFILE]
#   --live-dir DIR     the checkout whose commits are read [this repository]
#   -h, --help
# The box, the bucket and the regions come from launch.sh's variables (CLOUD_INSTANCE_ID,
# CLOUD_ONDEMAND_INSTANCE_ID, CLOUD_BUCKET, CLOUD_PREFIX, CLOUD_BOX_REGION, CLOUD_BUCKET_REGION).
# Environment (for tests): CLOUD_AWS [aws], CLOUD_GIT [git], CLOUD_LAUNCH [launch.sh beside this].
set -Eeuo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=scripts/lib/script-format.sh
. "$here/../lib/script-format.sh"
die() { sf_fail_open; echo "queue: $*" >&2; exit 2; }
note() { echo "queue: $*"; }

action="" file="" check=0 box_kind=${CLOUD_BOX:-spot} profile=${CLOUD_PROFILE:-} live_dir=$(cd "$here/../.." && pwd)
while [ $# -gt 0 ]; do
	case "$1" in
		--check) check=1; shift ;;
		--box) [ $# -ge 2 ] || die "$1 needs a value"; box_kind=$2; shift 2 ;;
		--profile) [ $# -ge 2 ] || die "$1 needs a value"; profile=$2; shift 2 ;;
		--live-dir) [ $# -ge 2 ] || die "$1 needs a value"; live_dir=$2; shift 2 ;;
		-h | --help) sed -n '2,/^set -E/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
		-*) die "unknown option $1" ;;
		*)
			if [ -z "$action" ]; then action=$1
			elif [ "$action$file" = start ] || [ "$action$file" = busy ]; then file=$1
			else die "too much given: $1"; fi
			shift ;;
	esac
done
case "$action" in
	start | busy) [ -n "$file" ] || die "$action takes one more word (--help)" ;;
	status | stop) ;;
	*) die "usage: queue.sh start FILE, queue.sh status or queue.sh stop" ;;
esac
[ "$check" = 0 ] || [ "$action" = start ] || die "--check is start's"

AWS=${CLOUD_AWS:-aws}
GIT=${CLOUD_GIT:-git}
LAUNCH=${CLOUD_LAUNCH:-$here/launch.sh}
bucket=${CLOUD_BUCKET:-}
[ -n "$bucket" ] || die "set CLOUD_BUCKET (docs/OPERATIONS.md, \"The launcher\")"
prefix=${CLOUD_PREFIX:-rebuild-checkpoints/transfer}
prefix=${prefix#/}; prefix=${prefix%/}
folder="s3://$bucket/$prefix"
case "$box_kind" in
	spot) instance=${CLOUD_INSTANCE_ID:-} ;;
	on-demand) instance=${CLOUD_ONDEMAND_INSTANCE_ID:-} ;;
	*) die "--box is spot or on-demand, not $box_kind" ;;
esac
common=()
[ -z "$profile" ] || common=(--profile "$profile")
q_aws() { "$AWS" ${common[@]+"${common[@]}"} --region "${CLOUD_BUCKET_REGION:-us-west-2}" "$@"; }
# shellcheck source=scripts/cloud/queue-state.sh
. "$here/queue-state.sh"
text_of() { q_aws s3 cp "$folder/$1" - --only-show-errors 2>/dev/null; }
# The box's state, and why it stopped; "unknown" when AWS does not say.
box_state() {
	"$AWS" ${common[@]+"${common[@]}"} --region "${CLOUD_BOX_REGION:-us-east-1}" ec2 describe-instances --instance-ids "$1" \
		--query 'Reservations[0].Instances[0].[State.Name,StateReason.Code]' --output text 2>/dev/null || echo unknown
}
# Whether an object of a run was written since the queue began (its id is that time, in UTC).
since_start() {
	local at
	at=$(q_aws s3api head-object --bucket "$bucket" --key "$prefix/$1" --query LastModified --output text 2>/dev/null) || return 1
	at=$(tr -dc 0-9 <<<"$at")
	[ "${at:0:14}" -ge "$(tr -dc 0-9 <<<"$id")" ]
}

# --- the last queue, from its list and what its runs wrote ----------------------------------
id="" box="" stopped=0 over=1 current=-1 why="" failed=0 state="" ended_by=""
q_names=() q_opts=() q_done=()
look() {
	local rc=0 all list word name rest
	all=$(q_aws s3 ls "$folder/queue-" 2>/dev/null) || rc=$?
	[ "$rc" != 1 ] || return 0
	[ "$rc" = 0 ] || die "cannot list $folder/: signed in? the permissions in OPERATIONS.md?"
	all=$(awk '{ print $NF }' <<<"$all")
	id=$(sed -nE 's/^queue-([0-9]{8}T[0-9]{6}Z)\.txt$/\1/p' <<<"$all" | sort | tail -n1)
	[ -n "$id" ] || return 0
	[[ $'\n'"$all"$'\n' != *$'\n'"queue-$id.stop"$'\n'* ]] || stopped=1
	list=$(text_of "queue-$id.txt") || die "cannot read $folder/queue-$id.txt"
	box=$(sed -n 's/^box=//p' <<<"$list")
	while read -r word name _ rest; do
		[ "$word" = run ] || continue
		rc=0
		run_state "$folder/$name" "$rest" </dev/null || rc=$?
		[ "$rc" != 2 ] || die "cannot read $folder/$name/"
		q_names+=("$name") q_opts+=("$rest") q_done+=("$rc")
		if [ "$rc" != 0 ] && [ "$current" = -1 ]; then current=$((${#q_names[@]} - 1)); fi
	done <<<"$list"
	[ "$current" != -1 ] || return 0
	read -r state ended_by <<<"$(box_state "$box")"
	if since_start "${q_names[current]}/failed/REASON.txt"; then
		why=$(text_of "${q_names[current]}/failed/REASON.txt") || why="step=unknown"
		failed=1
		# A failed upload goes on once the box is started again.
		if [[ "$why" == *step=upload* ]] && [[ "$state" == @(pending|running) ]]; then failed=0; fi
	fi
	[ "$stopped" = 1 ] || [ "$failed" = 1 ] || over=0
}
# A run whose finished build, or its beta bundle, is on one box's disk alone.
on_the_box() { # NAME
	echo "its finished build is on the box $(owner_of "$1") and not all of it is in S3. Start that box (EC2, Instances, Start): it uploads it by itself, unless its queue was stopped; then run on it: scripts/cloud/box-rebuild.sh $folder/$1"
}
owner_of() { text_of "$1/owner.txt" | sed -n 's/^box=//p' | tail -n1; }

show() {
	local i name words line
	[ -n "$id" ] || { echo "No queue."; return 0; }
	if [ "$current" = -1 ]; then words="finished"
	elif [ "$stopped" = 1 ]; then words="STOPPED from home: nothing more is started"
	elif [ "$failed" = 1 ]; then words="STOPPED at ${q_names[current]}"
	else
		case "$state $ended_by" in
			pending* | running*) words="running" ;;
			*Server.Spot*) words="WAITING: AWS took the box back, and the queue goes on by itself when the box returns" ;;
			unknown*) words="under way, as far as S3 shows; AWS does not say how the box is" ;;
			*) words="STOPPED: the box is $state, not by a spot reclaim, and no reason arrived. Nothing goes on by itself: queue.sh stop, then start the same file again" ;;
		esac
	fi
	echo "Queue $id on $box: $words"
	for i in "${!q_names[@]}"; do
		name=${q_names[i]} line=""
		if [ "${q_done[i]}" = 0 ]; then words="done" line=" Result: $folder/$name"
		elif [ "$i" = "$current" ] && [ "$failed" = 1 ]; then words=FAILED
		elif [ "$i" = "$current" ] && since_start "$name/status.txt"; then
			words=unfinished
			[[ "$state" != @(pending|running) ]] || words=RUNNING
		elif [ "$over" = 1 ]; then words="not started"
		else words=queued; fi
		printf '%s of %s  %-11s %s%s%s\n' "$((i + 1))" "${#q_names[@]}" "$words" "$name" "${q_opts[i]:+ (${q_opts[i]})}" "$line"
		case "$words $why" in
			RUNNING* | unfinished*) echo "        the box said: $(text_of "$name/status.txt" | sed -n 1p)" ;;
			FAILED*step=upload*) echo "        $(on_the_box "$name")" ;;
			FAILED*) sed 's/^/        /' <<<"$why" ;;
		esac
	done
}
put_() { # TEXT NAME
	q_aws s3 cp - "$folder/$2" --only-show-errors <<<"$1" || die "could not write $folder/$2: run this again"
}
stop_queue() { put_ "stopped $(date -u +%Y%m%dT%H%M%SZ)" "queue-$id.stop"; stopped=1 over=1; }

case "$action" in
	status) look; show; exit 0 ;;
	busy) look; [ "$over" = 0 ] && [ "$box" = "$file" ] && exit 0 || exit 1 ;;
	stop)
		sf_begin queue 1
		trap 'sf_finish $?' EXIT
		sf_test "a queue is there to stop"
		look
		[ "$current" != -1 ] && [ "$stopped" = 0 ] || die "no queue is under way"
		stop_queue
		sf_pass
		show
		note "a run under way goes on to its end, and then the box powers off; after a spot reclaim it does not go on. To end it now, stop the box (EC2, Instances, Stop)"
		exit 0 ;;
esac

# --- start ----------------------------------------------------------------------------------
[ -r "$file" ] || die "cannot read $file"
names=() options=()
while IFS= read -r line || [ -n "$line" ]; do
	line=${line%$'\r'}
	read -r name opts <<<"$line" || true
	case "$name" in '' | '#'*) continue ;; esac
	name=${name%/}
	[[ "$name" != s3://* ]] || [ "${name%/*}" = "$folder" ] || die "$name is not in $folder/"
	names+=("${name##*/}")
	options+=("$(tr -s ' \t' ' ' <<<"$opts" | sed 's/ $//')")
done <"$file"
trap 'sf_finish $?' EXIT
sf_begin queue $((2 + ${#names[@]}))
[ "$check" = 1 ] || sf_log_to "${CLOUD_RUNS:-$HOME/cloud-runs}/queue-logs/queue-$(date -u +%Y%m%dT%H%M%SZ).log"

sf_test "the list of runs in $file (${#names[@]})"
[ ${#names[@]} -gt 0 ] || die "$file lists no run"
[ -n "$instance" ] || die "no $box_kind box: set CLOUD_INSTANCE_ID or CLOUD_ONDEMAND_INSTANCE_ID"
[ -z "$(printf '%s\n' "${names[@]}" | sort | uniq -d)" ] || die "$file lists $(printf '%s\n' "${names[@]}" | sort | uniq -d | head -n1) twice"
for i in "${!names[@]}"; do
	name=${names[i]}
	[[ "$name" =~ ^[a-z0-9][a-z0-9-]{0,62}$ ]] || die "the run name '$name' must be lowercase letters, digits and hyphens"
	read -r -a opts <<<"${options[i]}"
	for ((j = 0; j < ${#opts[@]}; j++)); do
		o=${opts[j]} v=${opts[j + 1]:-} ok=1
		case "$o" in
			--beta | --pack-graphs | --contours | --photon | --basemap | --census | --keep | --refire | --fresh) continue ;;
			--rebuild-memory) [[ "$v" =~ ^[1-9][0-9]{0,5}[MG]$ ]] || ok=0 ;;
			--contours-memory) [[ "$v" =~ ^(auto|[1-9][0-9]{0,5}[MG])$ ]] || ok=0 ;;
			--deadline-hours) [[ "$v" =~ ^[1-9][0-9]?$ ]] && [ "$v" -le 46 ] || ok=0 ;;
			--places-limit-min | --report-wait-min | --disk-gb) [[ "$v" =~ ^[1-9][0-9]{0,3}$ ]] || ok=0 ;;
			--graph-parallelism | --conflation-workers | --extract-writers) [[ "$v" =~ ^[1-9][0-9]?$ ]] || ok=0 ;;
			--rate-areas) [[ "$v" =~ ^[a-z]+(-[a-z]+)*(,[a-z]+(-[a-z]+)*)*$ ]] || ok=0 ;;
			*) die "$name: a queue does not take $o (--help lists what it takes)" ;;
		esac
		[ "$ok" = 1 ] || die "$name: $o does not take '$v'"
		j=$((j + 1))
	done
	[[ " ${options[i]} " != *" --fresh "* ]] || [[ " ${options[i]} " == *" --refire "* ]] || die "$name: --fresh goes with --refire"
	[[ " ${options[i]} " != *" --pack-graphs "* ]] || [[ " ${options[i]} " == *" --beta "* ]] || die "$name: --pack-graphs goes with --beta"
	[[ " ${options[i]} " != *" --contours-memory "* ]] || [[ " ${options[i]} " == *" --contours "* ]] || die "$name: --contours-memory goes with --contours"
done
sf_pass

sf_test "no other queue is under way"
look
[ "$over" = 1 ] || die "the queue $id is not over: see queue.sh status. End it first with queue.sh stop"
sf_pass

# launch.sh asks the same of the first run; the others would be found wrong hours from now.
lines="" first="" first_opts="" first_commit=""
for i in "${!names[@]}"; do
	name=${names[i]} opts=" ${options[i]} "
	sf_test "$name: its inputs are whole, and its commit knows queues"
	rc=0
	run_state "$folder/$name" "$opts" || rc=$?
	case "$rc" in
		0) sf_skip "it has its result already; left out"; continue ;;
		2) die "cannot read $folder/$name/" ;;
		3) die "$name: $(on_the_box "$name"). To go on without its beta bundle, take --beta off its line" ;;
	esac
	sums=$(text_of "$name/in/SHA256SUMS") ||
		die "$folder/$name/in/ has no SHA256SUMS: send its inputs first (send-inputs.sh)"
	while read -r sum input; do
		[ -n "$input" ] || continue
		got=$(q_aws s3api head-object --bucket "$bucket" --key "$prefix/$name/in/$input" --query Metadata.sha256 --output text 2>/dev/null) ||
			die "$input is not in $folder/$name/in/: send its inputs again"
		[ "$got" = None ] || [ "$got" = "$sum" ] || die "$input in $folder/$name/in/ is not the file its SHA256SUMS names"
	done <<<"$sums"
	commit=$(text_of "$name/in/MANIFEST.txt" | sed -n 's/^commit=//p' | tail -n1) || commit=""
	[[ "$commit" =~ ^[0-9a-f]{40}$ ]] || die "$folder/$name/in/MANIFEST.txt names no commit"
	"$GIT" -c safe.directory="$live_dir" -C "$live_dir" cat-file -e "$commit:scripts/cloud/queue-state.sh" 2>/dev/null ||
		die "$name builds $commit, which this checkout does not have (git fetch) or which is older than queues (send-inputs.sh --restamp makes it a run of this commit)"
	reason=$(text_of "$name/failed/REASON.txt") || reason="step=none"
	case "$reason" in
		*step=upload*)
			[[ "$opts" != *" --refire "* ]] || die "$name is built, and only its upload failed: take --refire off its line, which would build it again"
			[ "$(owner_of "$name")" = "$instance" ] || die "$name: $(on_the_box "$name")" ;;
		*step=wait*)
			[[ "$opts" == *" --refire "* ]] ||
				die "the rebuild of $name failed ($folder/$name/failed/REASON.txt says why): add --refire to its line to go on from what it saved, or leave the line out" ;;
	esac
	sf_pass
	lines+="run $name $commit ${options[i]}"$'\n'
	[ -n "$first" ] || first=$name first_opts=${options[i]} first_commit=$commit
done
[ -n "$first" ] || { note "every run in $file has its result; nothing to start"; exit 0; }
if [ "$check" = 1 ]; then note "checks only: nothing was written or started"; exit 0; fi

# One that failed, too: its box may come back later, and must leave its runs to this queue.
[ "$current" = -1 ] || [ "$stopped" = 1 ] || stop_queue
at=$(date +%s)
id=$(date -u -d "@$at" +%Y%m%dT%H%M%SZ)
put_ "box=$instance
at=$at
${lines%$'\n'}" "queue-$id.txt"
note "starting $first; the box starts the others by itself"
read -r -a opts <<<"$first_opts"
args=(--no-send --no-import --queued "$folder/queue-$id.txt" --timeout-hours 47 --box "$box_kind" --live-dir "$live_dir" --allow-commit "$first_commit")
rc=0
# Ctrl-C (or a closed window) goes to launch.sh as well, which ends by itself; then the rest here.
trap : INT TERM HUP
"$LAUNCH" "${args[@]}" ${common[@]+"${common[@]}"} ${opts[@]+"${opts[@]}"} "$folder/$first" || rc=$?
trap - INT TERM HUP
if [ "$rc" = 0 ]; then
	note "the PC can be off now. To look: scripts/cloud/queue.sh status"
elif [ "$(owner_of "$first")" = "$instance" ] && since_start "$first/owner.txt"; then
	note "launch.sh ended, but the box has the queue: see scripts/cloud/queue.sh status"
else
	stop_queue
	note "$first was not started (launch.sh, above), so nothing runs. Fix that and give the same command again"
fi
exit "$rc"
