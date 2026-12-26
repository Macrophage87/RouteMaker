#!/usr/bin/env bash
# The test box from anywhere that holds AWS credentials and the AWS CLI. It starts the machine that
# built a map, asks it over AWS Systems Manager to run scripts/cloud/box-test.sh, and waits for the
# answer. docs/OPERATIONS.md, "The test box".
#
#   test-box.sh [options] start [--hours N] [RUN]   the box, then the site on the map it holds, for N
#                                                   hours at most [4]
#   test-box.sh [options] status                    never starts the box
#   test-box.sh [options] sim [--no-wait] NAME [ARG...]
#                                                   one simulation (scripts/cloud/sims/NAME.sh), the box
#                                                   started for it if it is stopped; then its summary
#   test-box.sh [options] summary                   how the last simulation stands, and its summary, from
#                                                   a running box
#   test-box.sh [options] stop                      ends the session and stops the box
#
# Options:
#   --show-address        print the site's address even where the output is not a terminal. There it is
#                         left out by default, since others may read that log. The bucket and the
#                         instance id are never printed
#   --instance-id ID      the box [CLOUD_INSTANCE_ID]
#   --box-region REGION   its region [CLOUD_BOX_REGION, us-east-1]. The bucket's own region is the
#                         box's business
#   --profile NAME        the AWS CLI's profile [CLOUD_PROFILE]
#   -h, --help
#
# A box it started for nothing is asked to stop itself, which it refuses while a build is there. One that
# cannot be asked is left to its own idle stop (box-idle-stop.sh). AWS is told to stop the box only after
# the box itself has said that no build is there. Exits 0 when the box did what was asked; for sim, when
# the simulation itself ended well. start, sim and stop keep a log under ~/cloud-runs/test-box.
# Environment (for tests): CLOUD_RUNS [~/cloud-runs], CLOUD_AWS, CLOUD_TEST_POLL_S [10], CLOUD_TEST_SIM_POLL_S [60],
# CLOUD_TEST_START_WAIT_S [900], CLOUD_LAUNCH_TRIES [4], CLOUD_LAUNCH_BACKOFF_S [15].
set -Eeuo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=scripts/lib/script-format.sh
. "$here/../lib/script-format.sh"
note() { echo "test-box: $(date -u +%H:%M:%SZ) $*"; }
die() { sf_fail_open; echo "test-box: $*" >&2; exit 2; }

instance=${CLOUD_INSTANCE_ID:-} region=${CLOUD_BOX_REGION:-us-east-1} profile=${CLOUD_PROFILE:-}
document=RouteMaker-TestBox # scripts/cloud/ssm-test-box.json
show_address=0
[ ! -t 1 ] || show_address=1
while [ $# -gt 0 ]; do
	case "$1" in
		--show-address) show_address=1; shift ;;
		--instance-id | --box-region | --profile)
			[ $# -ge 2 ] || die "$1 needs a value"
			case "$1" in
				--instance-id) instance=$2 ;;
				--box-region) region=$2 ;;
				*) profile=$2 ;;
			esac
			shift 2 ;;
		-h | --help) sed -n '2,/^set -E/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
		-*) die "unknown option $1 (options go before the action)" ;;
		*) break ;;
	esac
done
[ $# -ge 1 ] || die "usage: test-box.sh [options] start | status | sim NAME | summary | stop (--help says more)"
action=$1
shift
[[ "$instance" =~ ^i-[0-9a-f]{8,17}$ ]] || die "name the box: --instance-id, or CLOUD_INSTANCE_ID"
[[ "$region" =~ ^[a-z]{2}(-[a-z]+)+-[0-9]$ ]] || die "--box-region must look like us-east-1"

if [ -n "${CLOUD_AWS:-}" ]; then
	aws=("$CLOUD_AWS")
elif command -v aws >/dev/null 2>&1; then
	aws=(aws)
else
	die "there is no AWS CLI here: python3 -m venv ~/awscli && ~/awscli/bin/pip install awscli, then add ~/awscli/bin to PATH"
fi
[ -z "$profile" ] || aws+=(--profile "$profile")
POLL_S=${CLOUD_TEST_POLL_S:-10}
START_WAIT_S=${CLOUD_TEST_START_WAIT_S:-900}

# What the box and AWS say, with nothing that names the deployment.
clean() {
	# A tailnet name, with or without https://, and Tailscale's own addresses (100.64.0.0/10, fd7a:115c:a1e0::/48).
	local gone='(hidden; --show-address prints it)' hide
	hide="s#(https://)?[A-Za-z0-9.-]+\.ts\.net[^ ]*#$gone#g"
	hide+="; s#\b100\.(6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\.[0-9]{1,3}\.[0-9]{1,3}\b#$gone#g"
	hide+="; s#\bfd7a:115c:a1e0:[0-9A-Fa-f:.]+#$gone#g"
	[ "$show_address" = 0 ] || hide=""
	sed -E "s|s3://[^/ ]+|<bucket>|g; s/i-[0-9a-f]{8,17}/<box>/g; s/arn:aws:[^ ]+/<arn>/g; $hide"
}
# An AWS call. Its answer in $out, the name of AWS's error in $err. No answer is tried again: exit 255 with
# no error named by AWS (the CLI's version 1 also exits 255 for a refusal). Never for send-command, which
# may have reached the box all the same: a second one would run beside the first.
out="" err="" unanswered=0
call() {
	local try=1 wait=${CLOUD_LAUNCH_BACKOFF_S:-15} tries=${CLOUD_LAUNCH_TRIES:-4} own=() rc tmp
	if [ "$2" = send-command ]; then tries=1 own=(env AWS_MAX_ATTEMPTS=1); fi # nor by the CLI itself
	tmp=$(mktemp)
	while :; do
		rc=0
		out=$(${own[@]+"${own[@]}"} "${aws[@]}" --region "$region" "$@" 2>"$tmp") || rc=$?
		unanswered=0
		[ "$rc" != 255 ] || grep -qE 'An error occurred \(|locate credentials|config profile' "$tmp" || unanswered=1
		[ "$unanswered" = 1 ] && [ "$try" -lt "$tries" ] || break
		note "no answer from AWS (try $try of $tries); trying again in ${wait}s" >&2
		sleep "$wait"
		try=$((try + 1)) wait=$((wait * 2))
	done
	err=$(sed -n 's/.*An error occurred (\([A-Za-z0-9. ]*\)).*/\1/p' "$tmp" | head -n1)
	[ -n "$err" ] || err=$(head -n1 "$tmp" | clean | cut -c1-200)
	rm -f "$tmp"
	return "$rc"
}
why() {
	case "$err" in
		*TooSkewed* | *SignatureDoesNotMatch* | *InvalidSignature* | *RequestExpired* | AuthFailure)
			echo "AWS refused the key or this computer's clock ($err): check the time (in WSL: sudo hwclock -s), then the key" ;;
		*Expired*) echo "the sign-in has run out ($err): sign in again" ;;
		*UnauthorizedOperation* | *AccessDenied*) echo "the key may not do this ($err): its policy is in docs/OPERATIONS.md, \"The test box\"" ;;
		*InsufficientInstanceCapacity* | *IncorrectSpotRequestState*)
			echo "AWS has no spot room for this box now ($err): try later, or use the on-demand box" ;;
		InvalidDocument) echo "the account has no SSM document $document in $region: make it once (docs/OPERATIONS.md, \"The test box\")" ;;
		*) echo "${err:-no answer}" ;;
	esac
}
state=""
look() {
	call ec2 describe-instances --instance-ids "$instance" \
		--query 'Reservations[0].Instances[0].State.Name' --output text || return 1
	state=$out
}

# --- on the box --------------------------------------------------------------------------
params() { # KEY VALUE ...: SSM's parameters, as JSON
	python3 -I -c 'import json, sys
a = sys.argv[1:]
print(json.dumps({k: [v] for k, v in zip(a[::2], a[1::2]) if v}))' "$@"
}
command_id="" said=""
# Sends one command. An agent that is not up yet reads as InvalidInstanceId: tried until it is.
send() { # LIMIT_S KEY VALUE ...
	local limit=$1 waited=0 json
	shift
	json=$(params "$@")
	until call ssm send-command --instance-ids "$instance" --document-name "$document" \
		--comment "RouteMaker test box" --parameters "$json" --query Command.CommandId --output text; do
		[ "$err" = InvalidInstanceId ] && [ "$waited" -lt "$limit" ] || return 1
		sleep "$POLL_S"
		waited=$((waited + POLL_S))
	done
	command_id=$out
	[[ "$command_id" =~ ^[0-9a-f-]{36}$ ]]
}
# Waits for it. What it printed in $said; 0 when it ended well.
answer() { # LIMIT_S
	local waited=0 status=""
	said=""
	while [ "$waited" -lt "$1" ]; do
		sleep "$POLL_S"
		waited=$((waited + POLL_S))
		# `stop`: the box may be gone before it has answered.
		if [ "$action" = stop ] && look && [ "$state" != running ]; then return 1; fi
		# InvocationDoesNotExist: asked too soon after the send.
		call ssm get-command-invocation --command-id "$command_id" --instance-id "$instance" \
			--query '[Status,StandardOutputContent]' --output text || continue
		status=${out%%[$'\t\n']*}
		case "$status" in
			Success | Failed | Cancelled | TimedOut) said=${out#"$status"}; said=${said#[$'\t\n']}; break ;;
		esac
	done
	[ "$status" = Success ]
}
started=0 kept=0
stop_box() {
	call ec2 stop-instances --instance-ids "$instance" --output text ||
		{ echo "test-box: WARNING: could not stop the box ($(why)); stop it in the console" >&2; return 1; }
}
# Asks the box to end its session and power off, which it refuses while a build is there. 0: it is going.
# 1: it said neither. 2: it could not be asked. 3: a build is there.
end_box() { # SECONDS to wait for its agent
	local n
	action=stop
	send "$1" Action stop || return 2
	answer 420 || true
	[[ "$said" != *"BUILD IN PROGRESS"* ]] || return 3
	for ((n = 0; n < 30; n++)); do
		look || true
		case "$state" in stopped | stopping) note "the box is $state"; return 0 ;; esac
		# No word that no build is there: AWS is not told to stop it.
		[[ "$said" == *"the session is over"*PASS* ]] || return 1
		sleep "$POLL_S"
	done
	stop_box || return 1
	note "the box did not power off, so AWS is stopping it"
}
# shellcheck disable=SC2329 # invoked by the trap below
on_exit() {
	local rc=$?
	trap - EXIT
	sf_fail_open
	if [ "$started" = 1 ] && [ "$kept" = 0 ] && ! { look && [[ "$state" = stop* ]]; }; then
		note "nothing came of it: asking the box to stop, unless a build is on it (some minutes)"
		local ended=0
		end_box 120 || ended=$?
		case "$ended" in
			0) ;;
			3) note "a build is on the box; it is left as it is" ;;
			*) echo "test-box: WARNING: the box is left on, since it did not say whether a build is there. It stops itself when it has been idle for 45 minutes; to be sure, look in the EC2 console" >&2 ;;
		esac
	fi
	sf_finish "$rc"
	exit "$rc"
}
begin() { # CHECKS
	sf_log_to "${CLOUD_RUNS:-$HOME/cloud-runs}/test-box/$action-$(date -u +%Y%m%dT%H%M%SZ).log"
	sf_begin test-box "$1"
	trap on_exit EXIT
	trap 'exit 130' INT
	trap 'exit 143' TERM HUP
}
# start and sim: asks once. No answer from AWS is not a no: the box may have been told.
ask() { # as for send
	if send "$@"; then return 0; fi
	if [ "$unanswered" = 1 ]; then
		kept=1
		die "no answer from AWS, so the box may have been asked or not. It is left on; look with: test-box.sh status"
	fi
	die "the box could not be asked: $(why)"
}
# Running, and started by this when it was stopped.
start_box() {
	local waited=0
	sf_test "the box can be seen"
	look || die "cannot see the box: $(why)"
	# One still stopping cannot be started yet.
	while [ "$state" = stopping ] && [ "$waited" -lt "$START_WAIT_S" ]; do
		sleep "$POLL_S"
		waited=$((waited + POLL_S))
		look || true
	done
	case "$state" in
		running | pending) ;;
		stopped) ;;
		*) die "the box is $state; it cannot be started" ;;
	esac
	sf_pass
	sf_test "the box is started"
	if [ "$state" = stopped ]; then
		started=1 # before the call: a Ctrl-C in it may leave the box started
		call ec2 start-instances --instance-ids "$instance" --output text ||
			{ [ "$unanswered" = 1 ] || started=0; die "AWS did not start it: $(why)"; }
	fi
	while [ "$state" != running ]; do
		[ "$waited" -lt "$START_WAIT_S" ] || die "it is still $state after $((START_WAIT_S / 60)) minutes"
		sleep "$POLL_S"
		waited=$((waited + POLL_S))
		look || true
		[ "$state" != stopped ] || [ "$waited" -lt 60 ] || die "it stopped again at once: AWS has no room for it, or it stopped itself (docs/OPERATIONS.md, \"The test box\")"
	done
	sf_pass
}
# A refusal because a build is on the box: that box is never stopped from here.
box_refused() { # WHAT
	if [[ "$said" == *"BUILD IN PROGRESS"* ]]; then
		kept=1
		note "a build is on the box; it is left as it is"
	fi
	[ -z "$said" ] || tail -n 25 <<<"$said" | clean
	die "$1"
}

case "$action" in
	start)
		hours=4 run=""
		while [ $# -gt 0 ]; do
			case "$1" in
				--hours) [[ "${2:-}" =~ ^([1-9]|1[0-2])$ ]] || die "--hours takes a whole number from 1 to 12"; hours=$2; shift 2 ;;
				-*) die "unknown option $1" ;;
				*) [[ "$1" =~ ^[a-z0-9][a-z0-9-]{0,62}$ ]] && [ -z "$run" ] || die "one RUN, by its name"; run=$1; shift ;;
			esac
		done
		begin 3
		start_box
		sf_test "the site is up on the box (the first time for a map takes some minutes)"
		ask "$START_WAIT_S" Action start Hours "$hours" Run "$run"
		answer 3600 || box_refused "the site did not start"
		kept=1
		sf_pass
		grep -E '^(site: |off by |missing: )' <<<"$said" | clean ;;
	status)
		[ $# = 0 ] || die "status takes nothing more"
		look || die "cannot see the box: $(why)"
		echo "box: $state"
		[ "$state" = running ] || exit 0
		send 0 Action status || die "the box could not be asked yet: $(why)"
		answer 120 || { clean <<<"$said"; die "the box did not answer"; }
		clean <<<"$said" ;;
	summary)
		[ $# = 0 ] || die "summary takes nothing more"
		look || die "cannot see the box: $(why)"
		[ "$state" = running ] || die "the box is $state. Every result is in the bucket too, under the run's sims/"
		send 0 Action summary || die "the box could not be asked yet: $(why)"
		answer 120 || { clean <<<"$said"; die "there is no summary"; }
		clean <<<"$said" ;;
	sim)
		wait_for_it=1
		[ "${1:-}" != --no-wait ] || { wait_for_it=0; shift; }
		[ $# -ge 1 ] || die "usage: test-box.sh sim [--no-wait] NAME [ARG...]"
		name=$1
		shift
		[[ "$name" =~ ^[a-z0-9][a-z0-9-]{0,39}$ ]] || die "a simulation's name is lowercase letters, digits and hyphens"
		for a in "$@"; do [[ "$a" =~ ^[A-Za-z0-9._,:=/+-]{1,200}$ ]] || die "an argument has a character that is not allowed: letters, digits and ._,:=/+- only"; done
		begin $((3 + wait_for_it))
		start_box
		sf_test "the simulation $name is running on the box"
		ask "$START_WAIT_S" Action sim Sim "$name" SimArgs "$*"
		answer 3600 || box_refused "the simulation did not start"
		kept=1
		sf_pass
		if [ "$wait_for_it" = 0 ]; then
			note "it goes on by itself; ask with: test-box.sh summary"
			exit 0
		fi
		sf_test "the simulation $name ended well"
		note "waiting for it; closing this leaves it running"
		line=""
		while :; do
			sleep "${CLOUD_TEST_SIM_POLL_S:-60}"
			if ! look; then note "cannot see the box now ($(why)); still waiting"; continue; fi
			[ "$state" = running ] || die "the box is $state. What the simulation left is in the bucket, under the run's sims/"
			if ! send 0 Action summary || ! answer 120; then continue; fi
			line=$(grep '^simulation: ' <<<"$said" | clean) || line=""
			case "$line" in *" running since "*) ;; "simulation: $name "*) break ;; esac
		done
		clean <<<"$said"
		[[ "$line" == *" ended, exit 0;"* ]] || die "the simulation did not end well"
		sf_pass ;;
	stop)
		[ $# = 0 ] || die "stop takes nothing more"
		begin 1
		sf_test "the box is stopped"
		look || die "cannot see the box: $(why)"
		if [[ "$state" = stop* ]]; then note "the box is $state"; sf_pass; exit 0; fi
		# The box ends its own session (the database is put back) and powers off.
		ended=0
		end_box 0 || ended=$?
		case "$ended" in
			0) sf_pass ;;
			2) die "the box could not be asked: $(why). It is not stopped from here, since a build may be running on it: look in the console" ;;
			3) die "a build is on the box, so it is not stopped; it powers off by itself when it is done" ;;
			*) clean <<<"$said"; die "the box did not end its session; look in the console" ;;
		esac ;;
	*) die "there is no action $action (start, status, sim, summary, stop)" ;;
esac
