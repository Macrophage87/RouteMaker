#!/usr/bin/env bash
# Works through a queue of cloud builds on the box, one after another, with nothing at home.
# Run ON THE BOX, as ubuntu, by launch.sh --queued and box-rebuild.sh; never by hand.
# The owner's side is scripts/cloud/queue.sh; docs/OPERATIONS.md, "Several builds in a row".
#
#   box-queue.sh begin QUEUE RUN_URL        launch.sh, before the first run: the queue is this box's
#   box-queue.sh ended RUN_URL RC [REASON]  box-rebuild.sh, at a run's end: records it. Exit 0: the
#                                           next run is being started, so the box stays up; 1: not
#   box-queue.sh next [--from-boot]         starts the next run (`ended` runs it in the background)
#
# The record is one object, QUEUE (<transfer folder>/queue.txt), which queue.sh wrote:
#   queue=, box=, state=starting|running|finished|stopped, updated=, why=, and a line for each run,
#   run=<queued|running|done|failed|canceled>|<since, Unix>|<name>|<commit>|<launch.sh's options>
# Each step reads it again from S3, so `queue.sh stop` is seen at the next run's turn.
#
# One run is box-rebuild.sh as ever: its lock, its checks, its own resume after a reclaim, its
# upload before it ends. Between two runs the crontab's one `# rm-box-rebuild` line is this script's
# (next --from-boot), which box-rebuild.sh replaces with its own, so a reclaim at any moment
# carries the queue on. Before a run changes anything its checks are made alone
# (--preflight-only): one that does not fit ends the queue there. A failed run ends the queue too,
# and the box powers off with that run's files as they were.
#
# It runs from a copy in ~/cloud-runs/.queue/, since ~/RouteMaker moves to each run's commit.
# Environment (for tests): CLOUD_AWS, CLOUD_SUDO, CLOUD_GIT, CLOUD_DOCKER, CLOUD_CRONTAB,
# CLOUD_IMDS, CLOUD_POWEROFF, CLOUD_RUNS, CLOUD_LAUNCH_MARKER, CLOUD_RETRY_S [30] and
# CLOUD_BOOT_WAIT_S [600] as box-rebuild.sh's; CLOUD_QUEUE_REPO [~/RouteMaker]; CLOUD_QUEUE_BOX [its box-rebuild.sh].
set -Eeuo pipefail

AWS=${CLOUD_AWS:-aws}
SUDO=${CLOUD_SUDO-sudo}
GIT=${CLOUD_GIT:-git}
DOCKER=${CLOUD_DOCKER:-docker}
CRONTAB=${CLOUD_CRONTAB:-crontab}
POWEROFF=${CLOUD_POWEROFF:-sudo poweroff}
runs=${CLOUD_RUNS:-$HOME/cloud-runs}
dir="$runs/.queue"
repo=${CLOUD_QUEUE_REPO:-$HOME/RouteMaker}
box_rebuild=${CLOUD_QUEUE_BOX:-$repo/scripts/cloud/box-rebuild.sh}
log="$HOME/cloud-rebuild.log"
note() { echo "box-queue: $(date -u +%H:%M:%SZ) $*"; }
die() { echo "box-queue: $*" >&2; exit 2; }

retry() {
	local try
	for try in 1 2 3 4 5; do
		"$@" && return 0
		[ "$try" = 5 ] || sleep "${CLOUD_RETRY_S:-30}"
	done
	return 1
}
# --- the record -----------------------------------------------------------------------------
q=""
queue_url() { cat "$dir/url"; }
get_() { q=$("$AWS" s3 cp "$(queue_url)" - --only-show-errors 2>/dev/null) && grep -q '^state=' <<<"$q"; }
read_queue() { retry get_; }
field() { sed -n "s/^$1=//p" <<<"$q" | tail -n1; }
set_field() { q=$(K=$1 V=$2 awk 'index($0, ENVIRON["K"] "=") == 1 { print ENVIRON["K"] "=" ENVIRON["V"]; next } { print }' <<<"$q"); }
# The first run in one of these states: its line's fields, in run_*.
run_state="" run_name="" run_commit="" run_opts=""
pick() {
	local line
	line=$(sed -n 's/^run=//p' <<<"$q" | grep -m1 -E "^($1)\\|") || return 1
	IFS='|' read -r run_state _ run_name run_commit run_opts <<<"$line"
}
set_run() { # NAME STATE
	q=$(N=$1 S=$2 T=$(date +%s) awk -F'|' -v OFS='|' '/^run=/ && $3 == ENVIRON["N"] { $1 = "run=" ENVIRON["S"]; $2 = ENVIRON["T"] } { print }' <<<"$q")
}
state_of() { N=$1 awk -F'|' '/^run=/ && $3 == ENVIRON["N"] { sub(/^run=/, "", $1); print $1 }' <<<"$q"; }
put_() { "$AWS" s3 cp "$dir/queue.txt" "$(queue_url)" --only-show-errors >/dev/null 2>&1; }
write_queue() {
	set_field updated "$(date +%s)"
	printf '%s\n' "$q" >"$dir/queue.txt"
	retry put_ || note "WARNING: could not write $(queue_url); queue.sh status shows an older state"
}
# One line, without what would break the record.
plain() { tr '\n|' '  ' <<<"$1" | cut -c1-500 | sed 's/ *$//'; }
stop_queue() { # NAME WHY
	set_run "$1" failed
	set_field state stopped
	set_field why "$1: $(plain "$2")"
	write_queue
	rm -f "$dir/running"
	note "the queue stops at $1 ($2); the runs after it are not started"
}

# --- the @reboot line: box-rebuild.sh's mark, so each replaces the other's ------------------
set_line() { # the line, or nothing
	local tab
	tab=$("$CRONTAB" -l 2>/dev/null | grep -v '# rm-box-rebuild') || true
	{ [ -z "$tab" ] || echo "$tab"; [ -z "$1" ] || echo "$1"; } | "$CRONTAB" -
}
next_line() {
	printf '@reboot PATH=%q' "$PATH"
	[ -z "${AWS_REGION:-}" ] || printf ' AWS_REGION=%q' "$AWS_REGION"
	[ -z "${AWS_DEFAULT_REGION:-}" ] || printf ' AWS_DEFAULT_REGION=%q' "$AWS_DEFAULT_REGION"
	printf ' nohup bash %q next --from-boot >>%q 2>&1 # rm-box-rebuild\n' "$dir/box-queue.sh" "$log"
}
# AWS is taking the box back (its spot notice, as in box-rebuild.sh): Docker stops first, so a
# check fails that would not have. Not the run's failure: the @reboot line carries on.
going_down() {
	local imds=${CLOUD_IMDS:-http://169.254.169.254} token
	token=$(curl -sf --connect-timeout 1 -m 2 -X PUT "$imds/latest/api/token" \
		-H 'X-aws-ec2-metadata-token-ttl-seconds: 60' 2>/dev/null) || return 1
	curl -sf --connect-timeout 1 -m 2 -H "X-aws-ec2-metadata-token: $token" \
		"$imds/latest/meta-data/spot/instance-action" >/dev/null 2>&1
}
give_up() { # WHY, when there is no run to lay it to
	note "$1; powering off"
	set_line ""
	$POWEROFF || true
	exit 1
}

case "${1:-}" in
	begin)
		[ $# = 3 ] || die "begin takes QUEUE and RUN_URL"
		mkdir -p "$dir"
		cp "${BASH_SOURCE[0]}" "$dir/box-queue.sh.new"
		mv "$dir/box-queue.sh.new" "$dir/box-queue.sh"
		echo "$2" >"$dir/url"
		read_queue || die "cannot read the queue $2"
		name=${3##*/}
		case "$(state_of "$name")" in queued | running) ;; *) die "the queue $2 is not waiting for $name" ;; esac
		case "$(field state)" in starting | running) ;; *) die "the queue $2 is $(field state)" ;; esac
		set_run "$name" running
		set_field state running
		write_queue
		echo "$3" >"$dir/running"
		note "this box works through the queue $2, from $name" ;;

	ended)
		[ $# -ge 3 ] || die "ended takes RUN_URL and its exit status"
		[ "$(cat "$dir/running" 2>/dev/null)" = "$2" ] || exit 1
		name=${2##*/}
		if ! read_queue; then
			note "WARNING: cannot read the queue, so nothing after $name is started"
			rm -f "$dir/running"
			exit 1
		fi
		if [ "$3" != 0 ]; then
			stop_queue "$name" "${4:-box-rebuild.sh exited $3}"
			exit 1
		fi
		set_run "$name" "done"
		if [ "$(field state)" != running ] || ! pick queued; then
			[ "$(field state)" != running ] || set_field state finished
			write_queue
			rm -f "$dir/running"
			note "$name is done, and the queue is $(field state)"
			exit 1
		fi
		write_queue
		set_line "$(next_line)" || note "WARNING: could not set the @reboot line; a reclaim in the next minutes would stop the queue"
		# Out of the SSM command and box-rebuild.sh, which are about to end.
		setsid nohup bash "$dir/box-queue.sh" next </dev/null >>"$log" 2>&1 8>&- 9>&- &
		note "$name is done; next in the queue: $run_name" ;;

	next)
		# The run before lets go of the box first (its lock goes when box-rebuild.sh has ended).
		exec 9>>"$runs/.box-rebuild.lock"
		flock -w 600 9 || die "box-rebuild.sh still holds the box"
		exec 9>&-
		if [ "${2:-}" = --from-boot ]; then
			left=${CLOUD_BOOT_WAIT_S:-600}
			until "$DOCKER" info >/dev/null 2>&1; do
				# The line stays: the next start tries again.
				if [ "$left" -le 0 ]; then note "Docker did not start; powering off"; $POWEROFF || true; exit 1; fi
				sleep 5
				left=$((left - 5))
			done
		fi
		read_queue || { note "cannot read the queue; powering off (the next start tries again)"; $POWEROFF || true; exit 1; }
		[ "$(field state)" = running ] || give_up "the queue is $(field state)"
		# `running` here: the box was taken back before that run's box-rebuild.sh had begun.
		pick 'running|queued' || give_up "nothing is left in the queue"
		url="$(queue_url)"
		url="${url%/*}/$run_name"
		[ "$run_state" = running ] || { set_run "$run_name" running; write_queue; }
		echo "$url" >"$dir/running"
		read -r -a opts <<<"$run_opts"
		box_opts=() hours=24
		for ((i = 0; i < ${#opts[@]}; i++)); do
			case "${opts[i]}" in
				--beta) box_opts+=(--beta-bundle) ;; # launch.sh's name for it
				--deadline-hours) hours=${opts[i + 1]}; box_opts+=("${opts[i]}") ;;
				*) box_opts+=("${opts[i]}") ;;
			esac
		done
		refuse() { # WHY: nothing of this run was begun
			if going_down; then note "AWS is taking the box back; $run_name starts when it returns"; exit 1; fi
			stop_queue "$run_name" "$1"
			set_line "" || true
			$POWEROFF || true
			exit 1
		}
		note "starting $run_name at commit $run_commit ($run_opts)"
		# The box is this run's now: an older SSM command run again leaves it alone. And its own
		# dead-man power-off, as launch.sh sets one: its deadline plus six hours.
		marker=${CLOUD_LAUNCH_MARKER:-/var/lib/routemaker-launch/current}
		echo "$(date +%s) $url" | $SUDO tee "$marker" >/dev/null || refuse "could not write $marker"
		$SUDO shutdown -P "+$(((hours + 6) * 60))" "RouteMaker queue: $run_name's time is up" >/dev/null 2>&1 ||
			note "WARNING: could not schedule the dead-man power-off"
		fetch_() { "$GIT" -C "$repo" fetch --quiet --tags origin; }
		retry fetch_ && "$GIT" -C "$repo" checkout --quiet --detach "$run_commit" ||
			refuse "could not check out $run_commit in $repo"
		rc=0
		said=$(bash "$box_rebuild" --preflight-only ${box_opts[@]+"${box_opts[@]}"} "$url" </dev/null 2>&1) || rc=$?
		printf '%s\n' "$said"
		if [ "$rc" != 0 ]; then
			why=$(grep '^box-rebuild: ' <<<"$said" | tail -n1) || why=""
			refuse "the box's checks failed, and nothing was changed: ${why:-exit $rc}"
		fi
		CLOUD_LAUNCHED=$(date +%s) bash "$box_rebuild" ${box_opts[@]+"${box_opts[@]}"} "$url" </dev/null || rc=$?
		# box-rebuild.sh records its own end and powers off. Left to do here: one that ended before it
		# could (the @reboot line is still this script's).
		if [ "$rc" != 0 ] && [ "$(cat "$dir/running" 2>/dev/null)" = "$url" ] &&
			"$CRONTAB" -l 2>/dev/null | grep -q 'box-queue\.sh next'; then
			refuse "box-rebuild.sh ended at once (exit $rc; ~/cloud-rebuild.log)"
		fi
		exit "$rc" ;;
	-h | --help) sed -n '2,/^set -E/p' "$0" | sed '$d; s/^# \{0,1\}//' ;;
	*) die "usage: box-queue.sh begin|ended|next (docs/OPERATIONS.md, \"Several builds in a row\")" ;;
esac
