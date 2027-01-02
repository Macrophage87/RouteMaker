#!/usr/bin/env bash
# Works through a queue of cloud builds on the box, one after another, with nothing at home.
# Run ON THE BOX, as ubuntu, by launch.sh --queued and box-rebuild.sh; never by hand.
# The owner's side is scripts/cloud/queue.sh; docs/OPERATIONS.md, "Several builds in a row".
#
#   box-queue.sh begin LIST_URL RUN_URL  launch.sh, before the first run: this box takes the queue
#   box-queue.sh carry-on RUN_URL        box-rebuild.sh at a boot: 0 go on; else the queue was
#                                        stopped (or S3 does not say), and the box powers off
#   box-queue.sh ended RUN_URL RC        box-rebuild.sh at a run's end: 0 the next step is started,
#                                        so the box stays up; else it powers off
#   box-queue.sh next [--from-boot]      the next run
#
# LIST_URL (<transfer folder>/queue-<id>.txt) is written once, at home. `queue.sh stop` writes
# queue-<id>.stop beside it, and only home does. The box changes neither: it keeps its place in
# ~/cloud-runs/.queue/ and takes the first run with no result in S3. Each run is box-rebuild.sh as
# ever, after its checks alone (--preflight-only). A failure ends the queue; a reclaim does not,
# since the crontab's one `# rm-box-rebuild` line is the run's own, or `next --from-boot` between
# two. However `next` ends, the box powers off, unless another run or launch has it.
#
# It runs from a copy in that folder, since ~/RouteMaker moves to each run's commit.
# Environment (for tests): box-rebuild.sh's CLOUD_AWS, CLOUD_SUDO, CLOUD_GIT, CLOUD_DOCKER,
# CLOUD_CRONTAB, CLOUD_IMDS, CLOUD_POWEROFF, CLOUD_RUNS, CLOUD_LAUNCH_MARKER, CLOUD_RETRY_S,
# CLOUD_BOOT_WAIT_S and CLOUD_BOOT_GRACE_S; CLOUD_QUEUE_REPO [~/RouteMaker]; CLOUD_QUEUE_BOX
# [its box-rebuild.sh].
set -Eeuo pipefail

AWS=${CLOUD_AWS:-aws}
SUDO=${CLOUD_SUDO-sudo}
GIT=${CLOUD_GIT:-git}
CRONTAB=${CLOUD_CRONTAB:-crontab}
runs=${CLOUD_RUNS:-$HOME/cloud-runs}
dir="$runs/.queue"
repo=${CLOUD_QUEUE_REPO:-$HOME/RouteMaker}
box_rebuild=${CLOUD_QUEUE_BOX:-$repo/scripts/cloud/box-rebuild.sh}
marker=${CLOUD_LAUNCH_MARKER:-/var/lib/routemaker-launch/current}
log="$HOME/cloud-rebuild.log"
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
q_aws() { "$AWS" "$@"; }
# shellcheck source=scripts/cloud/queue-state.sh
. "$here/queue-state.sh"
note() { echo "box-queue: $(date -u +%H:%M:%SZ) $*"; }
die() { echo "box-queue: $*" >&2; exit 2; }
kept() { cat "$dir/$1" 2>/dev/null || true; }

# A question to S3, asked again while it does not say (2).
ask() {
	local try rc
	for try in 1 2 3 4 5; do
		rc=0
		"$@" || rc=$?
		[ "$rc" = 2 ] && [ "$try" -lt 5 ] || return "$rc"
		sleep "${CLOUD_RETRY_S:-30}"
	done
}
stopped() {
	local url rc=0
	url=$(kept url)
	there "${url%.txt}.stop" || rc=$?
	[ "$rc" = 1 ] || return "$rc"
	# S3 drops the list before its stop, which is newer: without a list the queue is over too.
	rc=0
	there "$url" || rc=$?
	case "$rc" in 1) return 0 ;; 0) return 1 ;; *) return 2 ;; esac
}
fetch_() { q_aws s3 cp "$1" "$2" --only-show-errors >/dev/null 2>&1 || return 2; }
checkout_() { { "$GIT" -C "$repo" fetch --quiet --tags origin && "$GIT" -C "$repo" checkout --quiet --detach "$1"; } || return 2; }

# --- the @reboot line: box-rebuild.sh's mark, so each replaces the other's ------------------
set_line() { # the line, or nothing
	local tab
	tab=$("$CRONTAB" -l 2>/dev/null) || tab=""
	tab=$(grep -v '# rm-box-rebuild' <<<"$tab") || tab=""
	{ [ -z "$tab" ] || echo "$tab"; [ -z "$1" ] || echo "$1"; } | "$CRONTAB" -
}
next_line() {
	printf '@reboot PATH=%q' "$PATH"
	[ -z "${AWS_REGION:-}" ] || printf ' AWS_REGION=%q' "$AWS_REGION"
	[ -z "${AWS_DEFAULT_REGION:-}" ] || printf ' AWS_DEFAULT_REGION=%q' "$AWS_DEFAULT_REGION"
	printf ' nohup bash %q next --from-boot >>%q 2>&1 # rm-box-rebuild\n' "$dir/box-queue.sh" "$log"
}
# The queue is over on this box: nothing of it starts here again.
close() {
	cp "$dir/url" "$dir/closed"
	rm -f "$dir/running"
	set_line "" || note "WARNING: could not drop the @reboot line"
}
# Whether the box is still on the launch the queue belongs to, not on a newer one.
same_launch() { [ "$(cat "$marker" 2>/dev/null)" = "$(kept launch)" ]; }
# AWS is taking the box back (its spot notice, as in box-rebuild.sh): not the run's failure.
going_down() {
	local imds=${CLOUD_IMDS:-http://169.254.169.254} token
	token=$(curl -sf --connect-timeout 1 -m 2 -X PUT "$imds/latest/api/token" \
		-H 'X-aws-ec2-metadata-token-ttl-seconds: 60' 2>/dev/null) || return 1
	curl -sf --connect-timeout 1 -m 2 -H "X-aws-ec2-metadata-token: $token" \
		"$imds/latest/meta-data/spot/instance-action" >/dev/null 2>&1
}
stay=0
# shellcheck disable=SC2329 # the EXIT trap
leave() {
	[ "$stay" = 0 ] || return 0
	# In `carry-on` the lock is the caller's own.
	if ! same_launch || { [ "$step" = next ] && ! flock -n "$runs/.box-rebuild.lock" true; }; then
		note "another launch or run has the box; leaving it on"
		return 0
	fi
	note "powering off"
	${CLOUD_POWEROFF:-sudo poweroff} || true
}
# The queue's stop, asked before anything is started: returns only when there is none.
unless_stopped() {
	local rc=0
	ask stopped || rc=$?
	[ "$rc" != 1 ] || return 0
	if [ "$rc" = 0 ]; then
		note "the queue was stopped from home; nothing more is started here"
		close
	else
		note "S3 does not say whether the queue was stopped; the next start of the box asks again"
	fi
	exit 1
}

step=${1:-}
case "$step" in
	begin)
		[ $# = 3 ] || die "begin takes LIST_URL and RUN_URL"
		mkdir -p "$dir"
		[ "$(kept closed)" != "$2" ] || die "the queue $2 is over on this box"
		[ "$(kept url)" = "$2" ] || rm -f "$dir/done"
		for f in box-queue.sh queue-state.sh; do cp "$here/$f" "$dir/$f.new" && mv "$dir/$f.new" "$dir/$f"; done
		ask fetch_ "$2" "$dir/list.txt" || die "cannot read the queue $2"
		echo "$2" >"$dir/url"
		rc=0
		ask stopped || rc=$?
		[ "$rc" = 1 ] || die "the queue $2 was stopped, or S3 does not say"
		grep -q "^run ${3##*/} " "$dir/list.txt" || die "the queue $2 does not have ${3##*/}"
		cat "$marker" >"$dir/launch" 2>/dev/null || true
		echo "$3" >"$dir/running"
		# An earlier try's reason; this one writes its own.
		q_aws s3 rm "$3/failed/REASON.txt" >/dev/null 2>&1 || true
		note "this box works through the queue $2, from ${3##*/}" ;;

	carry-on)
		[ "$(kept running)" = "${2:-}" ] && same_launch || exit 0
		trap leave EXIT
		unless_stopped
		stay=1 ;;

	ended)
		[ $# = 3 ] || die "ended takes RUN_URL and its exit status"
		[ "$(kept running)" = "$2" ] || exit 1
		# A launch of this run alone, after its queue ended: that launch stops the box.
		same_launch || exit 1
		if [ "$3" != 0 ]; then
			note "${2##*/} failed: the queue ends here"
			close
			exit 1
		fi
		# What cannot be written down ends here, and box-rebuild.sh powers off.
		echo "${2##*/}" >>"$dir/done"
		set_line "$(next_line)"
		# Out of the SSM command and box-rebuild.sh, which are about to end.
		setsid nohup bash "$dir/box-queue.sh" next </dev/null >>"$log" 2>&1 8>&- 9>&- & ;;

	next)
		trap leave EXIT
		trap 'stay=1; exit 143' TERM # a shutdown: the @reboot line carries on
		if [ "${2:-}" = --from-boot ]; then
			# As box-rebuild.sh: a launch that started the box has time to name its run.
			sleep "${CLOUD_BOOT_GRACE_S:-300}"
			same_launch || { stay=1; note "the box came back for another launch; leaving it to that"; exit 0; }
			left=${CLOUD_BOOT_WAIT_S:-600}
			until "${CLOUD_DOCKER:-docker}" info >/dev/null 2>&1; do
				[ "$left" -gt 0 ] || die "Docker did not start; the next start of the box tries again"
				sleep 5
				left=$((left - 5))
			done
		fi
		# The run before lets go of the box first (its lock goes when box-rebuild.sh has ended).
		exec 9>>"$runs/.box-rebuild.lock"
		flock -w 600 9 || die "box-rebuild.sh still holds the box"
		exec 9>&-
		unless_stopped
		folder=$(kept url) folder=${folder%/*} name=""
		while read -r word name commit options; do
			[ "$word" = run ] || { name=""; continue; }
			rc=0
			ask run_state "$folder/$name" "$options" </dev/null || rc=$?
			here_done=0
			! grep -qxF "$name" <<<"$(kept done)" || here_done=1
			case "$rc$here_done" in
				0?) name="" ;;                 # finished, here or on the other box
				31) name="" ;;                 # past its upload here; only its word of it did not go
				10) break ;;
				11) close; die "$name ended well here and S3 has no result of it; it is not built again" ;;
				30) close; die "$name has its map in S3 and not its beta bundle; nothing is started over it" ;;
				*) die "S3 does not say whether $name has its result; the next start of the box asks again" ;;
			esac
		done <"$dir/list.txt"
		if [ -z "$name" ]; then note "every run of the queue has its result"; close; exit 0; fi
		url="$folder/$name"
		echo "$url" >"$dir/running"
		refuse() { # WHY: nothing of this run was begun
			if going_down; then stay=1; note "AWS is taking the box back; $name starts when it returns"; exit 1; fi
			note "$name is not started, and the queue ends here: $1"
			printf 'step=preflight\nreason=%s\nhint=fix the cause, then start the same list again\n' "$1" >"$dir/REASON.txt"
			q_aws s3 cp "$dir/REASON.txt" "$url/failed/REASON.txt" --only-show-errors >/dev/null 2>&1 ||
				note "WARNING: could not send failed/REASON.txt"
			close
			exit 1
		}
		read -r -a opts <<<"$options"
		box_opts=() hours=24
		for ((i = 0; i < ${#opts[@]}; i++)); do
			case "${opts[i]}" in
				--beta) box_opts+=(--beta-bundle) ;; # launch.sh's name for it
				--deadline-hours) hours=${opts[i + 1]}; box_opts+=("${opts[i]}") ;;
				*) box_opts+=("${opts[i]}") ;;
			esac
		done
		note "starting $name at commit $commit ($options)"
		q_aws s3 rm "$url/failed/REASON.txt" >/dev/null 2>&1 || true
		# The box is this run's now: an older SSM command run again leaves it alone. And its own
		# dead-man power-off, as launch.sh sets one: its deadline plus six hours.
		launch="$(date +%s) $url"
		$SUDO tee "$marker" <<<"$launch" >/dev/null || refuse "could not write $marker"
		echo "$launch" >"$dir/launch"
		$SUDO shutdown -P "+$(((hours + 6) * 60))" "RouteMaker queue: $name's time is up" >/dev/null 2>&1 ||
			note "WARNING: could not schedule the dead-man power-off"
		ask checkout_ "$commit" || refuse "could not check out $commit in $repo"
		rc=0
		said=$(bash "$box_rebuild" --preflight-only ${box_opts[@]+"${box_opts[@]}"} "$url" </dev/null 2>&1) || rc=$?
		printf '%s\n' "$said"
		if [ "$rc" != 0 ]; then
			why=$(sed -n 's/^box-rebuild: //p' <<<"$said" | tail -n1)
			refuse "nothing was changed: ${why:-exit $rc from its checks}"
		fi
		# Asked for when the queue was: a run launched on another box since stays that box's
		# (box-rebuild.sh, owner.txt).
		CLOUD_LAUNCHED=$(sed -n 's/^at=//p' "$dir/list.txt") \
			bash "$box_rebuild" ${box_opts[@]+"${box_opts[@]}"} "$url" </dev/null || rc=$?
		# It told `ended` it went well, which started the next step; or a shutdown cut it short.
		# Otherwise the box goes off here, whatever box-rebuild.sh did itself.
		if [ "$rc" = 143 ] || grep -qxF "$name" <<<"$(kept done)" || going_down; then stay=1; exit "$rc"; fi
		exit "$rc" ;;
	-h | --help) sed -n '2,/^set -E/p' "$0" | sed '$d; s/^# \{0,1\}//' ;;
	*) die "usage: box-queue.sh begin|carry-on|ended|next (docs/OPERATIONS.md, \"Several builds in a row\")" ;;
esac
