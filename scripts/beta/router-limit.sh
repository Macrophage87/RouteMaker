#!/usr/bin/env bash
# One memory limit for the beta's eight routers together: 5 GiB and no swap, held by a systemd
# slice that Docker puts them in (docs/BETA-RUNBOOK.md, "One memory limit for the routers").
# It runs ON the beta server as the beta's login user.
#
#   router-limit.sh install   the owner's one step (asks for his sudo password once): checks the
#                             host, adds the slice, moves the routers into it with their larger
#                             caps (compose.beta.routers.yaml) and tests them. Each router is away for a
#                             few seconds. Anything that fails, and Ctrl-C, puts everything back.
#   router-limit.sh undo      the routers back to their own smaller caps, then the slice removed
#                             (asks for sudo)
#   router-limit.sh check     is the limit in force? No sudo, changes nothing. 0: yes. 1: no, with
#                             the reason. beta-compose.sh asks it each time, and uses the larger
#                             caps only on a 0, so a host without the limit keeps the smaller ones.
#
# The slice is one file, /etc/systemd/system/system-rmrouters.slice, enabled so that it is there
# from early in the boot, before Docker. If Docker asked for it first, systemd would read the same
# file, so the limit holds either way. The name puts it inside system.slice, beside the
# other sites' services, so the routers keep yielding to them: its CPUWeight is 40 against
# their 100 (two routers' worth of 20; our default, unmeasured).
#
# It needs cgroup v2 and Docker's systemd cgroup driver, Ubuntu's defaults since 22.04; on anything
# else `check` says no and `install` stops before it changes anything.
#
# Settings: $RM_STATE/vars.sh (RM_VARS names another file). For the tests: SUDO [sudo], DOCKER
# [docker], RM_LIMIT_UNITS [/etc/systemd/system], RM_LIMIT_CGROUP [/sys/fs/cgroup], RM_LIMIT_PROC
# [/proc], RM_LIMIT_SYSTEMD [/run/systemd/system], RM_LIMIT_SMOKE_TRIES [12], RM_LIMIT_SMOKE_WAIT_S [15].
set -uo pipefail
export LC_ALL=C

SLICE=system-rmrouters.slice
LIMIT=5368709120 # 5 GiB; SHARED_ROUTERS_MB in scripts/check_beta_compose.py is the same figure
MARGIN_MIB=400   # what the host keeps if the routers fill the limit (the checker's 0.39 GiB)
units=${RM_LIMIT_UNITS:-/etc/systemd/system}
cgroup=${RM_LIMIT_CGROUP:-/sys/fs/cgroup}
proc=${RM_LIMIT_PROC:-/proc}
unit="$units/$SLICE"
enabled="$units/slices.target.wants/$SLICE"
group="$cgroup/system.slice/$SLICE"

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../.." && pwd)
die() { declare -F sf_fail_open >/dev/null && sf_fail_open; echo "router-limit: $*" >&2; exit 2; }
note() { echo "router-limit: $*"; }
dk() { "${DOCKER:-docker}" "$@" </dev/null; }

unit_text() {
	cat <<UNIT
# Written by scripts/beta/router-limit.sh install (docs/BETA-RUNBOOK.md, "One memory limit for the routers").
# Remove it only with router-limit.sh undo: the routers' own caps are larger than the host can
# hold without it.
[Unit]
Description=RouteMaker beta: one memory limit for the routers together
Before=docker.service

[Slice]
MemoryAccounting=yes
MemoryMax=$LIMIT
MemorySwapMax=0
CPUWeight=40

[Install]
WantedBy=slices.target
UNIT
}

# --- check ----------------------------------------------------------------------------------------
# What the host offers: cgroup v2 with its memory controller, and Docker's systemd driver on it. The
# driver matters: with cgroupfs Docker would read the slice's name as a folder of its own, no limit on it.
host_supports() { # sets why
	local got
	grep -qw memory "$cgroup/cgroup.controllers" 2>/dev/null ||
		{ why="this host does not run cgroup v2 with its memory controller"; return 1; }
	got=$(dk info --format '{{.CgroupVersion}} {{.CgroupDriver}}' 2>/dev/null)
	[ "$got" = "2 systemd" ] ||
		{ why="Docker reports cgroup version and driver '${got:-no answer}', and '2 systemd' is needed"; return 1; }
}
in_force() { # sets why
	why=""
	[ -f "$unit" ] || { why="not set up (no $unit)"; return 1; }
	grep -qx "MemoryMax=$LIMIT" "$unit" && grep -qx "MemorySwapMax=0" "$unit" ||
		{ why="$unit does not hold the limit this release expects ($LIMIT bytes, no swap)"; return 1; }
	# Also how `undo` turns the larger caps off while the limit still holds.
	[ -L "$enabled" ] || { why="$SLICE is not enabled at boot"; return 1; }
	# What the kernel enforces now, not what a file says: a drop-in or `set-property` shows here.
	[ "$(cat "$group/memory.max" 2>/dev/null)" = "$LIMIT" ] ||
		{ why="the kernel's limit on $SLICE is '$(cat "$group/memory.max" 2>/dev/null || echo none)', not $LIMIT"; return 1; }
	[ "$(cat "$group/memory.swap.max" 2>/dev/null)" = 0 ] || { why="$SLICE may use swap"; return 1; }
	host_supports
}

cmd_check() {
	if in_force; then
		echo "router-limit: in force: the routers share 5 GiB"
		return 0
	fi
	echo "router-limit: not in force: $why"
	return 1
}

# --- install and undo -----------------------------------------------------------------------------
# In a session of its own: Ctrl-C or a dropped connection must not stop compose between taking a router
# down and starting the new one. Bash acts on the signal when it has finished.
bc() { setsid -w "$here/beta-compose.sh" --profile offroad "$@" </dev/null; }
run_sudo() { ${SUDO-sudo} "$@"; }
routers() { bc ps -a --services "$@" 2>/dev/null | grep '^valhalla-'; }

# Every router container made again on the caps beta-compose.sh now gives: the running ones at once,
# so the two sets of caps are mixed for seconds only; a stopped one is made, and stays stopped.
remake_routers() {
	local -a running stopped
	# Kept until this script is done: a `up` that broke off leaves some made but not started, and the
	# way back (or a later `undo`) starts those too.
	mapfile -t running < <({ cat "$RM_STATE/router-limit.running" 2>/dev/null; routers --status running; } | sort -u)
	printf '%s\n' "${running[@]}" | grep . >"$RM_STATE/router-limit.running"
	mapfile -t stopped < <(comm -23 <(routers | sort) <(printf '%s\n' "${running[@]}" | sort))
	# A subshell, so that after Ctrl-C the script says what it puts back on the screen and not into "$out".
	(
		trap '' INT TERM HUP
		[ "${#stopped[@]}" = 0 ] || bc create "${stopped[@]}" || exit 1
		[ "${#running[@]}" = 0 ] || bc up -d --no-deps "${running[@]}"
	) >"$out" 2>&1 || { cat "$out" >&2; return 1; }
	moved=("${running[@]}")
}
# Containers of any project on this host, running or not, that Docker would start inside the slice.
in_slice() {
	local ids
	ids=$(dk ps -aq --no-trunc) || return 1
	[ -n "$ids" ] || return 0
	# shellcheck disable=SC2086 # one argument per container id
	dk inspect -f '{{.HostConfig.CgroupParent}} {{.Name}}' $ids | sed -n "s/^$SLICE \///p"
}
# Each router is made for the slice, and each running one's processes really are in it.
routers_are_in() {
	local ids parent pid name n=0
	ids=$(bc ps -a -q valhalla-standard valhalla-no-trail valhalla-ebike valhalla-weekend valhalla-offroad \
		valhalla-mtb valhalla-paved valhalla-paved-weekend) && [ -n "$ids" ] || { why="no router container found"; return 1; }
	# shellcheck disable=SC2086
	while read -r parent pid name; do
		[ "$parent" = "$SLICE" ] || { why="$name was not made for the slice"; return 1; }
		n=$((n + 1))
		[ "$pid" != 0 ] || continue
		grep -q "^0::.*/system.slice/$SLICE/" "$proc/$pid/cgroup" 2>/dev/null ||
			{ why="$name runs outside the slice"; return 1; }
	done < <(dk inspect -f '{{.HostConfig.CgroupParent}} {{.State.Pid}} {{.Name}}' $ids)
	[ "$n" -gt 0 ] || { why="Docker described no router"; return 1; }
}
# Memory the kernel cannot take back that the routers hold now, in MiB.
routers_hold_mib() {
	local ids pid path sum=0 anon up
	mapfile -t up < <(routers --status running)
	[ "${#up[@]}" != 0 ] || { echo 0; return 0; }
	ids=$(bc ps -q "${up[@]}") && [ -n "$ids" ] || return 1
	# shellcheck disable=SC2086
	for pid in $(dk inspect -f '{{.State.Pid}}' $ids); do
		path=$(sed -n 's/^0:://p' "$proc/$pid/cgroup" 2>/dev/null)
		anon=$(awk '$1 == "anon" { print int($2 / 1048576) }' "$cgroup$path/memory.stat" 2>/dev/null)
		[ -n "$anon" ] || return 1
		sum=$((sum + anon))
	done
	echo "$sum"
}
smoke() { # tries
	local n=0 trails=--trails
	[ "${RM_ALERT_TRAILS:-1}" = 1 ] || trails=""
	while :; do
		n=$((n + 1))
		# shellcheck disable=SC2086
		smoke_out=$("$here/smoke-test.sh" --local $trails 2>&1 </dev/null) && return 0
		[ "$n" -lt "$1" ] || { printf '%s\n' "$smoke_out" | grep -E '^(FAIL|smoke-test:)' | head -n 8; return 1; }
		sleep "${RM_LIMIT_SMOKE_WAIT_S:-15}"
	done
}
gate() { (cd "$repo" && "${RM_PY:-python3}" scripts/check_beta_compose.py --env-file .env) >"$out" 2>&1; }

remove_slice() {
	local left
	left=$(in_slice) || { echo "router-limit: Docker did not answer" >&2; return 1; }
	# Stopping a slice stops what is in it, and without the file its containers have no shared limit.
	[ -z "$left" ] || { echo "router-limit: still in the slice: $(tr '\n' ' ' <<<"$left")" >&2; return 1; }
	run_sudo systemctl disable "$SLICE" 2>/dev/null
	run_sudo systemctl stop "$SLICE"
	run_sudo rm -f "$unit" "$enabled" && run_sudo systemctl daemon-reload
}
# Smaller caps first, the limit last: until every router is out of the slice, its limit stays.
back_to_own_caps() {
	# With the unit's file gone (removed by hand, or never written) there is nothing to disable.
	[ ! -e "$unit" ] || run_sudo systemctl disable "$SLICE" || return 1
	! in_force || { echo "router-limit: $SLICE is still enabled" >&2; return 1; }
	remake_routers && remove_slice && rm -f "$RM_STATE/router-limit.running"
}

changed=0 # install has added the slice and has not finished
on_exit() {
	local rc=$?
	# PIPE: with the log's tee gone, the first message here would end the script before anything is put back.
	trap '' INT TERM HUP PIPE
	if [ "$rc" != 0 ] && [ "$changed" = 1 ]; then
		sf_fail_open
		note "putting everything back"
		if back_to_own_caps; then
			note "the routers have their own smaller caps again and the slice is gone"
		else
			note "could NOT put everything back; run: $here/router-limit.sh undo"
		fi
	fi
	rm -f "$out"
	sf_finish "$rc"
	exit "$rc"
}

on_signals() {
	trap 'exit 130' INT
	trap 'exit 143' TERM HUP
}
begin() { # command number-of-checks
	# shellcheck source=scripts/lib/script-format.sh
	. "$here/../lib/script-format.sh"
	sf_begin "router-limit.sh $1" "$2"
	out=$(mktemp) # the last step's own output, shown when it fails
	trap on_exit EXIT
	on_signals

	sf_test "you are the beta's login user, in the checkout the beta runs from, and Docker answers"
	[ "$(id -u)" != 0 ] || [ "${SUDO-sudo}" != sudo ] || die "run this as the beta's login user, not root; it asks for sudo itself"
	vars=${RM_VARS:-$HOME/routemaker-beta-state/vars.sh}
	[ -f "$vars" ] || die "no $vars (docs/BETA-RUNBOOK.md, section 0)"
	# shellcheck disable=SC1090
	. "$vars"
	[ -n "${RM_STATE:-}" ] && [ -n "${RM_SRC:-}" ] && [ -n "${RM_DATA:-}" ] || die "$vars does not set RM_STATE, RM_SRC and RM_DATA"
	[ "$(cd "$RM_SRC" && pwd -P)" = "$(cd "$repo" && pwd -P)" ] || die "the beta runs from $RM_SRC; run the script there"
	dk ps -q >/dev/null 2>&1 || die "docker does not answer (are you in the docker group?)"
	sf_pass
}
# The log's tee starts with the signals ignored: Ctrl-C reaches it too, and what is put back is said through it.
keep_log() {
	trap '' INT TERM HUP
	sf_log_to "$RM_STATE/router-limit.log"
	on_signals
}
take_lock() {
	sf_test "no deploy, map swap or router restart is running (waits up to 15 minutes)"
	if [ -d "$RM_STATE/cd" ]; then
		exec 9>>"$RM_STATE/cd/lock"
		flock -w "${RM_LIMIT_LOCK_WAIT_S:-900}" 9 || die "one is still running; try again when it is done"
	fi
	sf_pass
}
ask_sudo() {
	sf_test "sudo"
	sf_sudo_first "the systemd slice" || die "sudo was not given; nothing has changed"
	sf_pass
}

cmd_install() {
	begin install 12
	keep_log

	sf_test "this host can hold a shared limit: systemd, cgroup v2, Docker's systemd driver"
	[ -d "${RM_LIMIT_SYSTEMD:-/run/systemd/system}" ] || die "systemd does not run this host"
	host_supports || die "$why. Nothing has changed, and the routers keep their own caps"
	sf_pass

	sf_test "no other slice has this name"
	[ ! -e "$unit" ] || grep -q 'router-limit.sh install' "$unit" || die "$unit is there and is not this script's"
	sf_pass

	sf_test "the beta's memory budget is right today"
	gate || { cat "$out"; die "check_beta_compose.py does not pass; put that right first"; }
	sf_pass

	local avail hold
	sf_test "the host has room for the routers to fill 5 GiB, and $MARGIN_MIB MiB beside it"
	avail=$(awk '/^MemAvailable:/ { print int($2 / 1024) }' "$proc/meminfo")
	hold=$(routers_hold_mib) || die "cannot read what the running routers hold"
	[ $((avail + hold)) -ge $((LIMIT / 1048576 + MARGIN_MIB)) ] ||
		die "$avail MiB available plus the $hold MiB the routers hold is under $((LIMIT / 1048576 + MARGIN_MIB)) MiB"
	sf_pass
	note "$avail MiB available plus the $hold MiB the routers hold"

	sf_test "the beta works now (its local smoke tests)"
	smoke 1 || die "the smoke tests fail before anything has changed; put that right first"
	sf_pass
	take_lock
	ask_sudo

	sf_test "the kernel holds the 5 GiB limit"
	changed=1
	unit_text | run_sudo tee "$unit" >/dev/null && run_sudo chmod 644 "$unit" &&
		run_sudo systemctl daemon-reload && run_sudo systemctl enable "$SLICE" &&
		run_sudo systemctl start "$SLICE" || die "systemd did not take the slice"
	in_force || die "$why"
	sf_pass

	sf_test "the budget is right with the routers sharing it"
	gate || { cat "$out"; die "check_beta_compose.py does not pass with the shared limit"; }
	sf_pass
	sed -n '/^resident total/p; /^startup peak/p' "$out"

	sf_test "every router runs inside the slice"
	remake_routers || die "the routers could not be made again"
	routers_are_in || die "$why"
	sf_pass
	note "warming the routers (up to 5 minutes)"
	"$here/warm-routers.sh" --data "$RM_DATA" "${moved[@]}" </dev/null

	sf_test "the beta works (its local smoke tests, again)"
	smoke "${RM_LIMIT_SMOKE_TRIES:-12}" || die "the smoke tests fail with the routers in the slice"
	in_force || die "$why"
	changed=0
	rm -f "$RM_STATE/router-limit.running"
	sf_pass
	note "the eight routers now share 5 GiB. To go back: $here/router-limit.sh undo"
}

# Routers an install that broke off may have left stopped.
# shellcheck disable=SC1090
unfinished() { (. "${RM_VARS:-$HOME/routemaker-beta-state/vars.sh}" && [ -s "$RM_STATE/router-limit.running" ]) 2>/dev/null; }

cmd_undo() {
	local left
	# The file removed by hand leaves the routers on the larger caps with no limit: that is undone too.
	if [ ! -e "$unit" ] && ! unfinished && left=$(in_slice) && [ -z "$left" ]; then
		note "nothing to undo: $unit is not there, and no container uses the slice"
		return 0
	fi
	begin undo 5
	keep_log
	take_lock
	ask_sudo
	sf_test "every router is back on its own smaller cap, and the slice is gone"
	back_to_own_caps || die "not finished; run undo again"
	sf_pass
	"$here/warm-routers.sh" --data "$RM_DATA" "${moved[@]}" </dev/null
	sf_test "the beta works (its local smoke tests)"
	smoke "${RM_LIMIT_SMOKE_TRIES:-12}" || die "the routers have their own caps again, but the smoke tests fail"
	sf_pass
}

moved=()
case "${1:-}" in
	check) [ $# = 1 ] || die "check takes no arguments"; cmd_check ;;
	install) [ $# = 1 ] || die "install takes no arguments"; cmd_install ;;
	undo) [ $# = 1 ] || die "undo takes no arguments"; cmd_undo ;;
	'' | -h | --help) sed -n '2,/^set -uo/p' "${BASH_SOURCE[0]}" | sed '$d' | sed 's/^# \{0,1\}//' ;;
	*) die "unknown command '$1' (--help)" ;;
esac
