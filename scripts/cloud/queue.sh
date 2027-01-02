#!/usr/bin/env bash
# Several cloud builds, one after another, on the box. Run at home; the PC can be off once `start`
# has said so. docs/OPERATIONS.md, "Several builds in a row".
#
#   scripts/cloud/queue.sh start [--check] FILE   check every run, then start the first
#   scripts/cloud/queue.sh status                 what is done, running, queued and failed
#   scripts/cloud/queue.sh stop                   start nothing after the run under way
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
# start makes every check first, each a numbered line: the file; that no other queue is under way;
# for each run that its inputs are whole, and that its commit can work in a queue. A run that has
# its result already is left out, so the same file started again after a failure goes on from the
# run that failed (add --refire to that line). Then it writes the queue to S3 (<transfer
# folder>/queue.txt) and launches the first run (launch.sh, whose own checks follow). Nothing
# is installed here: each result waits in its run's folder for import-result.sh.
#
# On the box (box-queue.sh) a run begins only once the one before has uploaded its result. One that
# fails, or that does not fit on the disk, ends the queue: the box powers off with that run's
# files, and no later run is started. A spot reclaim does not: the box goes on when it is back.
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
			elif [ "$action$file" = start ]; then file=$1
			else die "too much given: $1"; fi
			shift ;;
	esac
done
case "$action" in
	start) [ -n "$file" ] || die "start takes the file that lists the runs (--help)" ;;
	status | stop) [ "$check" = 0 ] || die "--check is start's" ;;
	*) die "usage: queue.sh start FILE, queue.sh status or queue.sh stop" ;;
esac

AWS=${CLOUD_AWS:-aws}
GIT=${CLOUD_GIT:-git}
LAUNCH=${CLOUD_LAUNCH:-$here/launch.sh}
bucket=${CLOUD_BUCKET:-}
[ -n "$bucket" ] || die "set CLOUD_BUCKET (docs/OPERATIONS.md, \"The launcher\")"
prefix=${CLOUD_PREFIX:-rebuild-checkpoints/transfer}
prefix=${prefix#/}; prefix=${prefix%/}
folder="s3://$bucket/$prefix"
record="$folder/queue.txt"
case "$box_kind" in
	spot) instance=${CLOUD_INSTANCE_ID:-} ;;
	on-demand) instance=${CLOUD_ONDEMAND_INSTANCE_ID:-} ;;
	*) die "--box is spot or on-demand, not $box_kind" ;;
esac
common=()
[ -z "$profile" ] || common=(--profile "$profile")
s3_() { "$AWS" ${common[@]+"${common[@]}"} --region "${CLOUD_BUCKET_REGION:-us-west-2}" "$@"; }
box_state() {
	"$AWS" ${common[@]+"${common[@]}"} --region "${CLOUD_BOX_REGION:-us-east-1}" ec2 describe-instances \
		--instance-ids "$1" --query 'Reservations[0].Instances[0].State.Name' --output text 2>/dev/null || echo unknown
}
clock() { TZ=America/New_York date -d "@$1" '+%b %-d, %-I:%M %p %Z' 2>/dev/null || echo "$1"; }
q=""
field() { sed -n "s/^$1=//p" <<<"$q" | tail -n1; }
# The record, '' when there is none. No answer from S3 is not "no queue".
read_queue() {
	local rc=0
	q=""
	s3_ s3 ls "$record" >/dev/null 2>&1 || rc=$?
	[ "$rc" != 1 ] || return 0
	[ "$rc" = 0 ] && q=$(s3_ s3 cp "$record" - --only-show-errors) ||
		die "cannot read $record: signed in? the permissions in OPERATIONS.md?"
}
write_queue() {
	local f
	f=$(mktemp)
	sed "s/^updated=.*/updated=$(date +%s)/" <<<"$q" >"$f"
	s3_ s3 cp "$f" "$record" --only-show-errors || { rm -f "$f"; die "could not write $record"; }
	rm -f "$f"
}
live() { case "$(field state)" in starting | running) return 0 ;; *) return 1 ;; esac; }
# Ends the record: what has not begun is canceled.
end_queue() { q=$(W=$1 awk '/^state=/ { print "state=stopped"; next } /^why=/ { print "why=" ENVIRON["W"]; next } { sub(/^run=queued\|/, "run=canceled|"); print }' <<<"$q"); }

show() {
	local state line n=0 total st since name opts box now words
	[ -n "$q" ] || { echo "No queue."; return 0; }
	state=$(field state) box=$(field box)
	total=$(grep -c '^run=' <<<"$q")
	case "$state" in
		starting) words="starting" ;;
		running)
			now=$(box_state "$box")
			case "$now" in
				running) words="running" ;;
				unknown) words="running, as last written; the box did not answer" ;;
				*) words="WAITING: the box is $now. After a spot reclaim it goes on by itself when AWS gives it back" ;;
			esac ;;
		finished) words="finished" ;;
		*) words="STOPPED${state:+: $(field why)}" ;;
	esac
	echo "Queue $(field queue): $words (written $(clock "$(field updated)"))"
	while IFS='|' read -r st since name _ opts; do
		n=$((n + 1))
		st=${st#run=}
		line=""
		case "$st" in
			queued) st="queued" ;;
			canceled) st="not started" ;;
			running) st="RUNNING" line=" since $(clock "$since")" ;;
			done) line=" $(clock "$since"). Result: $folder/$name" ;;
			failed) st="FAILED" line=" $(clock "$since")" ;;
		esac
		printf '%s of %s  %-11s %s%s%s\n' "$n" "$total" "$st" "$name" "${opts:+ ($opts)}" "$line"
		if [ "$st" = RUNNING ]; then
			line=$(s3_ s3 cp "$folder/$name/status.txt" - --only-show-errors 2>/dev/null | head -n1) || line=""
			[ -z "$line" ] || echo "        the box: $line"
		fi
	done < <(grep '^run=' <<<"$q")
}

if [ "$action" = status ]; then
	read_queue
	show
	exit 0
fi
if [ "$action" = stop ]; then
	sf_begin queue 1
	trap 'sf_finish $?' EXIT
	sf_test "a queue is under way"
	read_queue
	live || die "no queue is under way$([ -z "$q" ] || echo " (the last one is $(field state))")"
	sf_pass
	end_queue "stopped by the owner"
	write_queue
	show
	note "the run under way, if any, goes on to its end; then the box powers off. To end that run too, stop the box (EC2, Instances, Stop)"
	exit 0
fi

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
read_queue
! live || die "the queue $(field queue) is $(field state): see queue.sh status. End it first with queue.sh stop"
sf_pass

# launch.sh asks the same of the first run; the others would be found wrong hours from now.
there() { # KEY: 0 there, 1 not
	local rc=0
	s3_ s3 ls "$folder/$1" >/dev/null 2>&1 || rc=$?
	[ "$rc" -le 1 ] || die "cannot read $folder/$1 (aws exited $rc)"
	return "$rc"
}
lines="" first="" first_opts="" first_commit=""
for i in "${!names[@]}"; do
	name=${names[i]}
	sf_test "$name: its inputs are whole, and its commit knows queues"
	if there "$name/out/SHA256SUMS"; then
		sf_skip "it has its result already; left out"
		continue
	fi
	sums=$(s3_ s3 cp "$folder/$name/in/SHA256SUMS" - --only-show-errors 2>/dev/null) ||
		die "$folder/$name/in/ has no SHA256SUMS: send its inputs first (send-inputs.sh)"
	while read -r sum input; do
		[ -n "$input" ] || continue
		got=$(s3_ s3api head-object --bucket "$bucket" --key "$prefix/$name/in/$input" --query Metadata.sha256 --output text 2>/dev/null) ||
			die "$input is not in $folder/$name/in/: send its inputs again"
		[ "$got" = None ] || [ "$got" = "$sum" ] || die "$input in $folder/$name/in/ is not the file its SHA256SUMS names"
	done <<<"$sums"
	commit=$(s3_ s3 cp "$folder/$name/in/MANIFEST.txt" - --only-show-errors | sed -n 's/^commit=//p' | tail -n1) || commit=""
	[[ "$commit" =~ ^[0-9a-f]{40}$ ]] || die "$folder/$name/in/MANIFEST.txt names no commit"
	"$GIT" -c safe.directory="$live_dir" -C "$live_dir" cat-file -e "$commit:scripts/cloud/box-queue.sh" 2>/dev/null ||
		die "$name builds $commit, which this checkout does not have (git fetch) or which is older than queues (send-inputs.sh --restamp makes it a run of this commit)"
	if there "$name/failed/REASON.txt" && [[ " ${options[i]} " != *" --refire "* ]]; then
		die "$name failed before ($folder/$name/failed/REASON.txt says why): add --refire to its line to go on from what it saved, or leave the line out"
	fi
	sf_pass
	lines+="run=queued|$(date +%s)|$name|$commit|${options[i]}"$'\n'
	[ -n "$first" ] || first=$name first_opts=${options[i]} first_commit=$commit
done
[ -n "$first" ] || { note "every run in $file has its result; nothing to start"; exit 0; }
if [ "$check" = 1 ]; then note "checks only: nothing was written or started"; exit 0; fi

q="queue=$(date -u +%Y%m%dT%H%M%SZ)
box=$instance
state=starting
updated=0
why=
${lines%$'\n'}"
write_queue
note "starting $first; the box starts the others by itself"
read -r -a opts <<<"$first_opts"
args=(--no-send --no-import --queued --timeout-hours 47 --box "$box_kind" --live-dir "$live_dir" --allow-commit "$first_commit")
rc=0
# Ctrl-C (or a closed window) goes to launch.sh as well, which ends by itself; the record is put right after it.
trap : INT TERM HUP
"$LAUNCH" "${args[@]}" ${common[@]+"${common[@]}"} ${opts[@]+"${opts[@]}"} "$folder/$first" || rc=$?
trap - INT TERM HUP
read_queue
if [ "$rc" != 0 ] && [ "$(field state)" = starting ]; then
	end_queue "$first was not started (launch.sh, above)"
	write_queue
	note "nothing runs. Fix what launch.sh says above and give the same command again"
elif [ "$rc" != 0 ]; then
	note "launch.sh ended, and the box has the queue:"
fi
show
[ "$rc" != 0 ] || note "the PC can be off now. To look: scripts/cloud/queue.sh status"
exit "$rc"
