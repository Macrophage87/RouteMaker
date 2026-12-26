#!/usr/bin/env bash
# The test box from anywhere that holds AWS credentials: this PC, or a cloud thread with only bash,
# python3 and curl. It starts the machine that built a map, asks it over AWS Systems Manager to run
# scripts/cloud/box-test.sh, and waits for the answer. docs/OPERATIONS.md, "The test box".
#
#   test-box.sh [options] start [--hours N] [RUN]   the box, then the site on the map it holds, for N
#                                                   hours at most [4]
#   test-box.sh [options] status                    never starts the box
#   test-box.sh [options] sim [--no-wait] NAME [ARG...]
#                                                   one simulation (scripts/cloud/sims/NAME.sh), the box
#                                                   started for it if it is stopped; then its summary
#   test-box.sh [options] summary                   the last simulation's summary, from a running box
#   test-box.sh [options] stop                      ends the session and stops the box
#
# Options:
#   --show-address        print the site's address. Without it no address, bucket or instance id is
#                         printed, so the output may go to a log others read
#   --instance-id ID      the box [CLOUD_INSTANCE_ID]
#   --box-region REGION   its region [CLOUD_BOX_REGION, us-east-1]. The bucket's own region is the
#                         box's business
#   --profile NAME        the AWS CLI's profile [CLOUD_PROFILE]
#   --document NAME       the SSM document (scripts/cloud/ssm-test-box.json) [CLOUD_TEST_DOCUMENT,
#                         RouteMaker-TestBox]
#   -h, --help
#
# With no AWS CLI it uses aws_lite.py beside this, and the key in the environment. A box it started
# is stopped again when nothing came of it, unless a build is going on there. Exits 0 when the box
# did what was asked; for sim, when the simulation itself ended well.
# Environment (for tests): CLOUD_AWS, CLOUD_TEST_POLL_S [10], CLOUD_TEST_SIM_POLL_S [60],
# CLOUD_TEST_START_WAIT_S [900], CLOUD_LAUNCH_TRIES [4], CLOUD_LAUNCH_BACKOFF_S [15].
set -Eeuo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=scripts/lib/script-format.sh
. "$here/../lib/script-format.sh"
note() { echo "test-box: $(date -u +%H:%M:%SZ) $*"; }
die() { sf_fail_open; echo "test-box: $*" >&2; exit 2; }

instance=${CLOUD_INSTANCE_ID:-} region=${CLOUD_BOX_REGION:-us-east-1} profile=${CLOUD_PROFILE:-}
document=${CLOUD_TEST_DOCUMENT:-RouteMaker-TestBox} show_address=0
while [ $# -gt 0 ]; do
	case "$1" in
		--show-address) show_address=1; shift ;;
		--instance-id | --box-region | --profile | --document)
			[ $# -ge 2 ] || die "$1 needs a value"
			case "$1" in
				--instance-id) instance=$2 ;;
				--box-region) region=$2 ;;
				--profile) profile=$2 ;;
				*) document=$2 ;;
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
[[ "$document" =~ ^[A-Za-z0-9_.-]{3,128}$ ]] || die "--document is an SSM document's name"

if [ -n "${CLOUD_AWS:-}" ]; then
	aws=("$CLOUD_AWS")
elif command -v aws >/dev/null 2>&1; then
	aws=(aws)
else
	[ -z "$profile" ] || die "--profile needs the AWS CLI, which is not here"
	aws=(python3 -I "$here/aws_lite.py")
fi
[ -z "$profile" ] || aws+=(--profile "$profile")
POLL_S=${CLOUD_TEST_POLL_S:-10}
START_WAIT_S=${CLOUD_TEST_START_WAIT_S:-900}

# What the box and AWS say, with nothing that names the deployment.
clean() {
	local hide='s|https://[^ ]*\.ts\.net[^ ]*|(hidden; --show-address prints it)|g'
	[ "$show_address" = 0 ] || hide=''
	sed -E "s|s3://[^/ ]+|<bucket>|g; s/i-[0-9a-f]{8,17}/<box>/g; s/arn:aws:[^ ]+/<arn>/g; $hide"
}
# An AWS call. Its answer in $out, the name of AWS's error in $err. No answer (exit 255) is tried again.
out="" err=""
call() {
	local try=1 wait=${CLOUD_LAUNCH_BACKOFF_S:-15} rc tmp
	tmp=$(mktemp)
	while :; do
		rc=0
		out=$("${aws[@]}" --region "$region" "$@" 2>"$tmp") || rc=$?
		[ "$rc" = 255 ] && [ "$try" -lt "${CLOUD_LAUNCH_TRIES:-4}" ] || break
		note "no answer from AWS (try $try of ${CLOUD_LAUNCH_TRIES:-4}); trying again in ${wait}s" >&2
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
# shellcheck disable=SC2329 # invoked by the trap below
on_exit() {
	local rc=$?
	trap - EXIT
	sf_fail_open
	if [ "$started" = 1 ] && [ "$kept" = 0 ]; then
		if stop_box; then note "nothing came of it, so the box is stopped again (its disk stays)"; fi
	fi
	sf_finish "$rc"
	exit "$rc"
}
begin() { # CHECKS
	sf_begin test-box "$1"
	trap on_exit EXIT
	trap 'exit 130' INT
	trap 'exit 143' TERM HUP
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
		call ec2 start-instances --instance-ids "$instance" --output text || die "AWS did not start it: $(why)"
		started=1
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
		send "$START_WAIT_S" Action start Hours "$hours" Run "$run" || die "the box could not be asked: $(why)"
		answer 3600 || box_refused "the site did not start"
		kept=1
		sf_pass
		grep -E '^(session|site|base map|topo lines|place search|simulation):' <<<"$said" | clean ;;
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
		send "$START_WAIT_S" Action sim Sim "$name" SimArgs "$*" || die "the box could not be asked: $(why)"
		answer 3600 || box_refused "the simulation did not start"
		kept=1
		sf_pass
		if [ "$wait_for_it" = 0 ]; then
			note "it goes on by itself; ask with: test-box.sh status"
			exit 0
		fi
		sf_test "the simulation $name ended well"
		note "waiting for it; closing this leaves it running"
		line=""
		while :; do
			sleep "${CLOUD_TEST_SIM_POLL_S:-60}"
			if ! look; then note "cannot see the box now ($(why)); still waiting"; continue; fi
			[ "$state" = running ] || die "the box is $state. What the simulation left is in the bucket, under the run's sims/"
			if ! send 0 Action status || ! answer 120; then continue; fi
			line=$(grep '^simulation: ' <<<"$said" | clean) || line=""
			case "$line" in *" running since "*) ;; "simulation: $name "*) break ;; esac
		done
		echo "$line"
		if send 0 Action summary && answer 120; then clean <<<"$said"; fi
		[[ "$line" == *" ended, exit 0;"* ]] || die "the simulation did not end well"
		sf_pass ;;
	stop)
		[ $# = 0 ] || die "stop takes nothing more"
		look || die "cannot see the box: $(why)"
		case "$state" in stopped | stopping) note "the box is $state"; exit 0 ;; esac
		# The box ends its own session (the database is put back) and powers off.
		send 0 Action stop || die "the box could not be asked: $(why). It is not stopped from here, since a build may be running on it: look in the console"
		answer 420 || true
		if [[ "$said" == *"BUILD IN PROGRESS"* ]]; then die "a build is running on the box, so it is not stopped; it powers off by itself when it is done"; fi
		for ((n = 0; n < 30; n++)); do
			look || true
			case "$state" in stopped | stopping) note "the box is $state"; exit 0 ;; esac
			sleep "$POLL_S"
		done
		# Its session is over, yet it has not gone.
		[[ "$said" == *"the session is over"*PASS* ]] || { clean <<<"$said"; die "the box did not end its session; look in the console"; }
		stop_box
		note "the box did not power off, so AWS is stopping it" ;;
	*) die "there is no action $action (start, status, sim, summary, stop)" ;;
esac
