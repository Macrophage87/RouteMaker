#!/usr/bin/env bash
# The rebuild box stops itself when it sits idle: no job ever came (the 2026-12-22 run, whose
# command never reached the box, which then idled for two hours), or its job has ended and
# nothing else is going on. Run ON THE BOX, as root, by a systemd timer every 5 minutes;
# launch.sh installs it with every rebuild command it sends. docs/OPERATIONS.md, "The box
# stops itself when idle".
#
#   box-idle-stop.sh                 one check (the timer's)
#   box-idle-stop.sh install [WATCH REGION]
#                                    put this script, its service and timer in place and start
#                                    the timer; WATCH (s3://<bucket>/<prefix>) is the folder the
#                                    runs' inputs arrive in, REGION the bucket's
#
# Busy, never stopped, while any of these is seen (and when one cannot be checked):
#   - box-rebuild.sh or box-extra.sh running, or a lock they hold (~ubuntu/cloud-runs)
#   - a test session or a simulation (box-test.sh), by its lock there; it has its own idle stop
#   - an SSM command running (ssm-document-worker) or a Session Manager session open
#     (ssm-session-worker), or anyone logged in (who)
#   - an `aws s3 cp|sync|mv` on the box
#   - an object under WATCH/*/in/ newer than the idle limit (an upload arriving; a large
#     file is seen once it has finished, so the limits are kept long)
# The idle time counts from the last time it was busy, or from the timer's first check after
# a boot. It stops after IDLE_NO_JOB_MIN [45] when no job has been seen since the boot, and
# IDLE_AFTER_JOB_MIN [30] once one has (both our default, unmeasured). The stop is a power-off,
# box-rebuild.sh's own way to stop: with the launch template's shutdown behavior Stop it is a
# stop, never a terminate. One line says why, in the journal and /var/log/routemaker-idle-stop.log.
#
# Overrides, one KEY=VALUE a line, in /etc/routemaker/idle-stop.conf (never written here):
# IDLE_NO_JOB_MIN, IDLE_AFTER_JOB_MIN (5 to 1440), IDLE_STOP_OFF=1 (never stop).
# Environment (for tests): CLOUD_IDLE_ROOT [/, where install writes], CLOUD_IDLE_CONF,
# CLOUD_IDLE_WATCH_FILE, CLOUD_IDLE_STATE, CLOUD_IDLE_RUNS, CLOUD_IDLE_LOG, CLOUD_IDLE_NOW,
# CLOUD_AWS, CLOUD_PGREP, CLOUD_WHO, CLOUD_LOCKS [/proc/locks], CLOUD_POWEROFF [poweroff],
# CLOUD_SYSTEMCTL.
set -uo pipefail

name=routemaker-idle-stop
if [ "${1:-}" = install ]; then
	root=${CLOUD_IDLE_ROOT:-}
	set -e
	mkdir -p "$root/usr/local/sbin" "$root/etc/systemd/system" "$root/etc/routemaker"
	cat "$0" >"$root/usr/local/sbin/$name.new"
	chmod 0755 "$root/usr/local/sbin/$name.new"
	mv "$root/usr/local/sbin/$name.new" "$root/usr/local/sbin/$name"
	cat >"$root/etc/systemd/system/$name.service" <<EOF
[Unit]
Description=RouteMaker: stop the rebuild box when it is idle

[Service]
Type=oneshot
Environment=PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin
ExecStart=/usr/local/sbin/$name
EOF
	cat >"$root/etc/systemd/system/$name.timer" <<EOF
[Unit]
Description=RouteMaker: check every 5 minutes whether the rebuild box is idle

[Timer]
OnBootSec=5min
OnUnitActiveSec=5min
AccuracySec=30s

[Install]
WantedBy=timers.target
EOF
	if [ -n "${2:-}" ]; then
		printf 'WATCH=%s\nREGION=%s\n' "$2" "${3:-}" >"$root/etc/routemaker/idle-stop.watch"
	fi
	set +e
	systemctl=${CLOUD_SYSTEMCTL:-systemctl}
	$systemctl daemon-reload && $systemctl enable --now "$name.timer"
	exit
fi

conf=${CLOUD_IDLE_CONF:-/etc/routemaker/idle-stop.conf}
watch_file=${CLOUD_IDLE_WATCH_FILE:-/etc/routemaker/idle-stop.watch}
state=${CLOUD_IDLE_STATE:-/run/$name}
runs=${CLOUD_IDLE_RUNS:-/home/ubuntu/cloud-runs}
log=${CLOUD_IDLE_LOG:-/var/log/$name.log}
AWS=${CLOUD_AWS:-aws}
PGREP=${CLOUD_PGREP:-pgrep}
WHO=${CLOUD_WHO:-who}
LOCKS=${CLOUD_LOCKS:-/proc/locks}
POWEROFF=${CLOUD_POWEROFF:-poweroff}
now=${CLOUD_IDLE_NOW:-$(date +%s)}

no_job_min=45 after_job_min=30 off=0 watch="" region=""
for file in "$conf" "$watch_file"; do
	[ -r "$file" ] || continue
	while IFS='=' read -r key value; do
		case "$key" in
			IDLE_NO_JOB_MIN | IDLE_AFTER_JOB_MIN)
				[[ "$value" =~ ^[0-9]{1,4}$ ]] && [ "$value" -ge 5 ] && [ "$value" -le 1440 ] || continue
				if [ "$key" = IDLE_NO_JOB_MIN ]; then no_job_min=$value; else after_job_min=$value; fi ;;
			IDLE_STOP_OFF) [ "$value" != 1 ] || off=1 ;;
			WATCH) [[ "$value" =~ ^s3://[a-z0-9.-]+(/[A-Za-z0-9._/-]*)?$ ]] && watch=${value%/} ;;
			REGION) [[ "$value" =~ ^[a-z]{2}(-[a-z]+)+-[0-9]$ ]] && region=$value ;;
		esac
	done <"$file"
done

mkdir -p "$state" || exit 1
last=$(cat "$state/last-busy" 2>/dev/null)
[[ "$last" =~ ^[0-9]+$ ]] || { last=$now; echo "$now" >"$state/last-busy"; }

# busy KIND WHY: remembered, and the check ends. KIND job: a job has run since the boot;
# unknown: it cannot tell, said once a boot in the log, since the box then never stops.
busy() {
	echo "$now" >"$state/last-busy"
	[ "$1" != job ] || touch "$state/job-seen"
	echo "busy: $2" >"$state/reason"
	if [ "$1" = unknown ] && [ ! -e "$state/warned" ]; then
		touch "$state/warned"
		echo "$name: $(date -u +%Y-%m-%dT%H:%M:%SZ) WARNING: $2; the box does not stop itself" >>"$log" 2>/dev/null
	fi
	exit 0
}
# A process whose command line matches: 0 yes, 1 no, else it cannot be told.
running() {
	local rc=0
	$PGREP -f -- "$1" >/dev/null 2>&1 || rc=$?
	case "$rc" in 0) return 0 ;; 1) return 1 ;; *) busy unknown "pgrep failed ($rc), so it cannot tell" ;; esac
}

running 'box-rebuild\.sh|box-extra\.sh' && busy job "box-rebuild.sh or box-extra.sh is running"
# Read from the kernel's list, never by taking a lock (that could make a starting
# box-rebuild.sh think another copy runs).
held=$(cat "$LOCKS" 2>/dev/null) || busy unknown "cannot read $LOCKS"
for lock in "$runs/.box-rebuild.lock" "$runs/.box-test.lock" "$runs/.box-test.sim.lock" "$runs"/*/state/*.lock; do
	[ -e "$lock" ] || continue
	inode=$(stat -c %i "$lock" 2>/dev/null) || busy unknown "cannot stat $lock"
	[[ "$held" != *":$inode "* ]] || busy job "$lock is held"
done
running 'ssm-document-worker' && busy job "an SSM command is running"
running 'ssm-session-worker' && busy session "a Session Manager session is open"
running '(^|/)aws s3 (cp|sync|mv) ' && busy upload "an aws s3 copy is running"
logins=$($WHO 2>/dev/null) || busy unknown "who failed, so logins cannot be told"
[ -z "$logins" ] || busy session "someone is logged in"

if [ "$off" = 1 ]; then echo "idle, but IDLE_STOP_OFF=1" >"$state/reason"; exit 0; fi
limit=$no_job_min kind="no job since the boot"
[ ! -e "$state/job-seen" ] || { limit=$after_job_min kind="its job has ended"; }

# Inputs arriving: the newest object in any run's in/ counts as the last busy time.
[ -n "$watch" ] || busy unknown "no WATCH folder ($watch_file), so arriving inputs cannot be seen"
listing=$(AWS_DEFAULT_REGION=${region:-${AWS_DEFAULT_REGION:-}} $AWS s3 ls --recursive "$watch/" 2>/dev/null)
rc=$?
[ "$rc" = 0 ] || [ "$rc" = 1 ] || busy unknown "cannot list $watch/ (aws exited $rc)"
newest=$(awk '$4 ~ /\/in\/[^\/]+$/ {print $1" "$2}' <<<"$listing" | sort | tail -n1)
if [ -n "$newest" ]; then
	at=$(date -d "$newest" +%s 2>/dev/null) || busy unknown "cannot read the time $newest"
	[ "$at" -le "$last" ] || last=$at
fi

idle=$(((now - last) / 60))
if [ "$idle" -lt "$limit" ]; then
	echo "idle ${idle} of ${limit} min ($kind)" >"$state/reason"
	exit 0
fi
line="$name: $(date -u +%Y-%m-%dT%H:%M:%SZ) stopping the box: idle ${idle} of ${limit} min ($kind)"
echo "$line"
echo "$line" >>"$log" 2>/dev/null
$POWEROFF
