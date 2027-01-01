#!/usr/bin/env bash
# The beta's alerts (review OPS-1): a message in the owner's Discord channel when the site or
# routing breaks, or when the release agent needs the owner (docs/BETA-RUNBOOK.md, "Alerts").
# It runs ON the beta server as the beta's login user, like auto-release.sh, with no sudo.
#
#   alert.sh set-webhook           reads the webhook address from standard input (paste it, then
#                                  Enter, then Ctrl-D) into $RM_STATE/alert-webhook, mode 600;
#                                  it is never an argument, so it is in no process list or history
#   alert.sh test                  posts one test message
#   alert.sh watch                 one check: the local smoke tests and `check_operations`; a
#                                  failure seen twice in a row is posted, and posted again only
#                                  when it changes or once a day while it lasts; "working again"
#                                  is posted when it clears. Also posts when the PC's copy of the
#                                  backups ($RM_STATE/pc-backup-pull) or the S3 copy
#                                  ($RM_STATE/s3-backup) is over 36 h old, or its job keeps failing; when the
#                                  public address (nginx, TLS, DNS) stops answering or its
#                                  certificate is near its end; when the api's log shows server
#                                  errors or slow route plans; and when a container restarts or
#                                  is killed for memory, or the host runs low on memory or disk
#                                  (docs/BETA-RUNBOOK.md, "Alerts"). Out-of-memory kills inside a
#                                  container (its cgroup's oom_kill count) are posted at once for
#                                  the worker and postgis; the api's, with its gunicorn workers'
#                                  SIGKILL and WORKER TIMEOUT lines, at 3 in an hour. So is the
#                                  routers' shared memory limit being reached, or not in force
#                                  with routers in it (router-limit.sh). Skipped while a deploy pass runs.
#   alert.sh daily                 one short post a day, even when all is well: memory kills,
#                                  the api's killed workers, the newest backup, disk, certificate
#                                  and how many watch runs finished in 24 h
#   alert.sh status updating|done  the release agent's calls around a deploy: riders' status line
#                                  says "Updating" until done (see "The riders' status line")
#   alert.sh send KEY ID MESSAGE   post MESSAGE unless KEY last posted the same ID (within a day)
#   alert.sh note MESSAGE          post MESSAGE (no repeat check)
#   alert.sh clear KEY MESSAGE     KEY is fine: post MESSAGE if KEY had posted, and forget it
#   alert.sh heartbeat             ping HEALTHCHECK_PING_URL from the beta's .env (an off-host
#                                  uptime check, such as Healthchecks.io), only while the api's
#                                  local /healthz answers ok and a watch finished in the last 30
#                                  minutes; unset, nothing is pinged
#   alert.sh scorecard             the nightly route scorecard (docs/SCORECARD.md): plan the fixed
#                                  trips on the local api, keep the run in $RM_STATE/scorecard, and
#                                  post once what moved since the nights before; nothing when
#                                  nothing moved. A run during which a container or a map changed
#                                  is kept as mixed, never compared and never posted. Waits up to
#                                  10 minutes for a deploy or watch pass; a run that fails is
#                                  posted once that day.
#   alert.sh scorecard-report      the newest kept run's whole table, against the nights before
#   alert.sh install [--no-enable] copy this script into $RM_STATE/cd/bin and write five systemd
#                                  --user timers: `watch` about every 10 minutes, `heartbeat`
#                                  every 5, `scorecard` at 05:15 UTC, `daily` at 12:00 UTC, and
#                                  backup-s3.sh (the S3 copy of the backups) every hour
#   alert.sh uninstall             stop and remove those timers (keeps the webhook and state)
#
# Release notes go to a second channel, one riders can read and not post in:
#   alert.sh set-release-webhook   as set-webhook, into $RM_STATE/release-webhook
#   alert.sh release-test          posts one test message there
#   alert.sh release-notes TAG [FILE]
#                                  posts "RouteMaker TAG is on beta" and FILE's text (the release's
#                                  docs/releases/TAG.md), split at line ends to fit; once per tag,
#                                  resuming where a failed pass stopped (exit 1 until all posted)
#
# Alerts tag @everyone; $RM_STATE/alert-tag changes that ("none", or a user as <@ID>). Routine
# posts (QUIET_KEYS, a deploy that is only waiting or held), the daily post, clears and notes don't.
#
# With no webhook set, nothing is posted and every command still succeeds, so the release
# agent's calls never fail a pass. Messages carry no secret and no rider's data: release tags,
# step names, the smoke tests' PASS/FAIL lines and check_operations' own report. Release notes are
# the repository's own rider-facing text, with no server address in them.
#
# Settings: $RM_STATE/vars.sh, as auto-release.sh reads it (RM_VARS names another file).
# The heartbeat reads three lines of the checkout's .env (BETA_ENV_FILE names another file):
# HEALTHCHECK_PING_URL, BETA_API_PORT and RM_BETA_HOST; it never sources the file.
# CURL names the curl binary [curl]; RM_ALERT_COMPOSE and RM_ALERT_SMOKE stand in for
# beta-compose.sh and smoke-test.sh, and RM_ALERT_DOCKER, RM_ALERT_OPENSSL, RM_ALERT_DF and
# RM_ALERT_MEMINFO for docker, openssl, df and /proc/meminfo, RM_ALERT_PROC and
# RM_ALERT_CGROUP_ROOT for /proc and /sys/fs/cgroup, and RM_ALERT_ROUTER_LIMIT for router-limit.sh
# (the tests use stubs).
# Thresholds, all our defaults and unmeasured until beta has a dozen riders; any can be set in
# vars.sh: RM_ALERT_TRAILS (1: the smoke tests plan on the trail graphs too; 0 for a host
# without trail routers), RM_ALERT_CERT_DAYS (14), RM_ALERT_5XX (3 in the last 10 minutes),
# RM_ALERT_SLOW_S (30 s for a route plan) and RM_ALERT_SLOW_N (3 of them), RM_ALERT_MEM_MIB
# (300 MiB available), RM_ALERT_DISK_MIB (2048 MiB free on /, Docker's disk,
# DATA_ROOT and RM_STATE), RM_ALERT_API_KILLS (3 api workers killed or timed out in an hour),
# RM_ALERT_WATCH_MIN (30: the heartbeat pings only if a watch finished this recently),
# RM_ALERT_DEPLOY_MIN (120: that limit while a deploy pass makes the watch stand aside),
# RM_ALERT_LOCK_WAIT_S (60: how long a watch waits for the lock; our default, unmeasured),
# RM_ALERT_PC_PULL (1; 0: a missed PC copy of the backups is not posted, once S3 has one),
# RM_ALERT_DAILY_RUNS (100 watch runs in a day; fewer makes the daily post say ATTENTION).
set -uo pipefail
export LC_ALL=C

UNIT=routemaker-beta-alert
HEARTBEAT_UNIT=routemaker-beta-heartbeat
SCORECARD_UNIT=routemaker-beta-scorecard
DAILY_UNIT=routemaker-beta-daily
S3_UNIT=routemaker-beta-backup-s3
# Discord refuses a message over 2000 characters.
MAX_CHARS=1900
# A failure that lasts is posted again once a day, so a muted channel is not the only record.
REPEAT_MIN=1440

die() { echo "alert: $*" >&2; exit 2; }
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
self="$here/$(basename "${BASH_SOURCE[0]}")"
usage() { sed -n '2,/^set -uo/p' "$self" | sed '$d' | sed 's/^# \{0,1\}//'; }

load_vars() {
	vars=${RM_VARS:-$HOME/routemaker-beta-state/vars.sh}
	[ -f "$vars" ] || die "no $vars: write it first (docs/BETA-RUNBOOK.md, section 0)"
	[ "$(stat -c %u "$vars")" = "$(id -u)" ] || die "$vars is not owned by $(id -un)"
	case "$(stat -c %A "$vars")" in ?????w???? | ????????w?) die "$vars is writable by others; chmod 600 it" ;; esac
	# shellcheck disable=SC1090
	. "$vars"
	for v in RM_STATE RM_SRC; do
		[ -n "${!v:-}" ] || die "$v is not set in $vars"
		case "${!v}" in /?*) ;; *) die "$v ('${!v}') is not an absolute path" ;; esac
	done
	py=${RM_PY:-python3}
	DISCORD_API=${RM_DISCORD_API:-https://discord.com/api/v10}
	hook_file="$RM_STATE/alert-webhook"
	release_hook_file="$RM_STATE/release-webhook"
	bot_token_file="$RM_STATE/discord/bot-token"
	bot_channel_file="$RM_STATE/discord/health-channel"
	state="$RM_STATE/alerts"
	cd_dir="$RM_STATE/cd"
}

webhook() { [ -f "${1:-$hook_file}" ] && head -n 1 "${1:-$hook_file}" | tr -d '\r'; }
good_webhook() {
	case "$1" in https://?*) ;; *) return 1 ;; esac
	case "$1" in *[!A-Za-z0-9._~:/?#!\$\&*+,\;=%-]* | *@*) return 1 ;; esac
}

# Post one message to the webhook in FILE: 0 sent, 1 the webhook refused it, 3 not sent (no
# webhook, a bad address, no message built). The address goes to curl as a config on standard
# input and the body as a file, so neither is in a process listing; the address is never printed.
# Python builds the body and cuts it to Discord's limit by characters, never inside one.
post_to() { # file|bot:CHANNEL setter text [tag]
	local url body code auth=""
	case "$1" in
	bot:*)
		url="$DISCORD_API/channels/${1#bot:}/messages"
		auth=$(head -n 1 "$bot_token_file" | tr -d '\r\n')
		case "$auth" in '' | *[!A-Za-z0-9._-]*) echo "alert: $bot_token_file does not hold a plain token" >&2; return 3 ;; esac
		;;
	*)
		url=$(webhook "$1")
		[ -n "$url" ] || { echo "alert: no webhook set (alert.sh $2); not posted: ${3%%$'\n'*}"; return 3; }
		good_webhook "$url" || { echo "alert: $1 does not hold a plain https:// address; not posted" >&2; return 3; }
		;;
	esac
	body=$(mktemp)
	# allowed_mentions: only the tag put in front here pings, whatever a message happens to contain.
	ALERT_TEXT=$3 ALERT_TAG=${4:-} ALERT_MAX=$MAX_CHARS PYTHONUTF8=1 "$py" -c '
import json, os, re, sys
text, tag, limit = os.environ["ALERT_TEXT"], os.environ["ALERT_TAG"], int(os.environ["ALERT_MAX"])
if len(text) > limit:
    text = text[:limit] + "..."
allowed = {"parse": []}
if tag in ("@everyone", "@here"):
    allowed = {"parse": ["everyone"]}
elif re.fullmatch(r"<@!?[0-9]+>", tag):
    allowed = {"parse": [], "users": [re.sub(r"[^0-9]", "", tag)]}
else:
    tag = ""
json.dump({"content": (tag + " " + text) if tag else text, "allowed_mentions": allowed}, sys.stdout)' >"$body" ||
		{ rm -f "$body"; echo "alert: could not build the message" >&2; return 3; }
	# The bot's token, like the webhook address, goes to curl only on standard input.
	code=$({ printf 'url = "%s"\n' "$url"; [ -z "$auth" ] || printf 'header = "Authorization: Bot %s"\n' "$auth"; } |
		"${CURL:-curl}" -K - -sS --max-time 20 -o /dev/null -w '%{http_code}' \
		-H 'Content-Type: application/json' --data-binary "@$body" 2>/dev/null) || code=000
	rm -f "$body"
	case "$code" in 2??) echo "alert: posted: ${3%%$'\n'*}"; return 0 ;; esac
	local via="the webhook"
	[ -z "$auth" ] || via="Discord (the bot)"
	echo "alert: $via answered HTTP $code; not posted: ${3%%$'\n'*}" >&2
	return 1
}
# The bot's channel id: $RM_STATE/discord/health-channel, else found by name (the owner,
# 2026-12-23: bikebot posts to #health-summary) and kept there; a failed search waits an hour.
# Empty: no bot, no such channel or not an id, so the webhook.
bot_channel() {
	local tried="$bot_channel_file.tried" id
	[ -s "$bot_token_file" ] || return 0
	if [ ! -s "$bot_channel_file" ] && [ -z "$(find "$tried" -mmin -60 2>/dev/null)" ]; then
		touch "$tried"
		ALERT_TOKEN_FILE=$bot_token_file ALERT_API=$DISCORD_API ALERT_CHANNEL=${RM_ALERT_CHANNEL:-health-summary} \
			timeout 60 "$py" -c '
import json, os, sys, urllib.request
api, name = os.environ["ALERT_API"], os.environ["ALERT_CHANNEL"].lstrip("#").lower()
token = open(os.environ["ALERT_TOKEN_FILE"]).readline().strip()
def get(path):
    req = urllib.request.Request(api + path, headers={
        "Authorization": "Bot " + token,
        # Discord refuses the default urllib name (403, error 1010).
        "User-Agent": "DiscordBot (https://github.com/Macrophage87/RouteMaker, 1)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)
try:
    found = [c["id"] for g in get("/users/@me/guilds") for c in get("/guilds/" + str(g["id"]) + "/channels")
             if c.get("type") == 0 and str(c.get("name", "")).lower() == name]
except Exception as e:
    sys.exit(f"alert: the bot could not list its channels ({e}); posting by webhook")
if len(found) != 1:
    sys.exit(f"alert: {len(found)} text channels named {name} for the bot; posting by webhook")
print(found[0])' >"$bot_channel_file.new" && mv "$bot_channel_file.new" "$bot_channel_file" && rm -f "$tried"
		rm -f "$bot_channel_file.new"
	fi
	[ -s "$bot_channel_file" ] || return 0
	id=$(head -n 1 "$bot_channel_file" | tr -d '\r \t')
	case "$id" in '' | *[!0-9]*) echo "alert: $bot_channel_file does not hold a channel id; posting by webhook" >&2 ;; *) printf '%s' "$id" ;; esac
}

# The owner's channel: the bot's when it has one, else (or when the bot's post fails) the webhook.
# A message that cannot be sent at all (neither set up) counts as done, so the repeat checks and
# the agent behave as they did before alerts were set up.
post() { # text [tag]
	local rc ch
	ch=$(bot_channel)
	if [ -n "$ch" ]; then
		post_to "bot:$ch" bot "RouteMaker beta: $1" "${2:-}" && return 0
	fi
	post_to "$hook_file" set-webhook "RouteMaker beta: $1" "${2:-}"; rc=$?
	[ "$rc" != 3 ] || return 0
	return "$rc"
}

# A failure's repeat-check id: its words without their numbers, so "running for 610s" and "12
# GiB free" are the same failure at the next check, not a new one to post.
same_id() { printf '%s' "$1" | sed 's/[0-9][0-9.]*/N/g' | sha256sum | cut -c1-16; }

# Who an alert tags: $RM_STATE/alert-tag's first line, else @everyone (the owner, 2026-12-23, so
# a night alert reaches his phone). "none" tags no one; a user is <@ID>.
QUIET_KEYS=" router-limit transit scorecard scorecard-failed kept-db reports-live slow-plans "
# check_operations' lines that mean backups may be lost (a dead worker runs none; with it stopped,
# Docker's error comes instead): only these tag an operations alert
# (a missing backup posts under its own key, backup-missing, tagged).
DATA_LOSS_LINES='^(stale: (nightly_backup|worker_heartbeat) |wedged job: [0-9]+ nightly_backup |service "worker" is not running|Error response from daemon: [Cc]ontainer .* is (restarting|not running))'
alert_tag() { # key id [message]
	local t=@everyone
	case "$QUIET_KEYS" in *" $1 "*) return 0 ;; esac
	[ "$1" != operations ] || grep -qE "$DATA_LOSS_LINES" <<<"${3-}" || return 0
	[ "$1" != deploy ] || case "$2" in waiting* | held* | interrupted* | disk) return 0 ;; esac
	[ -f "$RM_STATE/alert-tag" ] && t=$(head -n 1 "$RM_STATE/alert-tag" | tr -d '\r' | xargs)
	case "$t" in none) ;; @everyone | @here | "<@"[0-9!]*">") printf '%s' "$t" ;;
	*) echo "alert: $RM_STATE/alert-tag holds an unknown tag; posting untagged" >&2 ;; esac
}

key_ok() { [[ $1 =~ ^[a-z0-9-]+$ ]] || die "a key is lower-case letters, digits and dashes ('$1')"; }

cmd_send() { # key id message
	[ $# = 3 ] || die "send KEY ID MESSAGE"
	key_ok "$1"
	local file="$state/$1"
	mkdir -p "$state" && chmod 700 "$state"
	if [ -f "$file" ] && [ "$(head -n 1 "$file")" = "$2" ] && [ -z "$(find "$file" -mmin +"$REPEAT_MIN" 2>/dev/null)" ]; then
		return 0
	fi
	if post "$3" "$(alert_tag "$1" "$2" "$3")"; then printf '%s\n%s\n' "$2" "$3" >"$file"; fi
	return 0
}
cmd_clear() { # key message
	[ $# = 2 ] || die "clear KEY MESSAGE"
	key_ok "$1"
	rm -f "$state/$1.strike"
	[ -f "$state/$1" ] || return 0
	post "$2" && rm -f "$state/$1"
	return 0
}

# One failing check: the first sighting is only remembered (a router restarting, a single slow
# answer), the second in a row is posted.
failing() { # key id message
	mkdir -p "$state" && chmod 700 "$state"
	if [ -f "$state/$1.strike" ] || [ -f "$state/$1" ]; then
		cmd_send "$1" "$2" "$3"
	else
		: >"$state/$1.strike"
		echo "alert: $1 failed once; posted if it fails again"
	fi
}

cmd_watch() {
	local out rc fails backup transit ran="" asked wait_s=${RM_ALERT_LOCK_WAIT_S:-60}
	# A deploy stops the api on purpose: no alert for that (the agent reports its own result).
	# The lock is held for the whole check, so a deploy cannot start under it (its pass waits
	# for the next timer tick).
	if [ -f "$cd_dir/lock" ]; then
		exec 9<"$cd_dir/lock"
		# The router check (every 2 minutes) and an idle agent pass usually hold it for seconds:
		# waited out, and the seconds noted. A longer hold (a deploy, a map swap, router restarts)
		# is stood aside for, and noted, so the heartbeat can tell that from a watch that stopped.
		case "$wait_s" in *[!0-9]*) wait_s=60 ;; esac # flock would fail on it, as if held
		asked=$SECONDS
		flock -w "$wait_s" 9 || { note_event watch-skipped 1; echo "alert: a deploy pass is running; skipped"; return 0; }
		note_event watch-waited $((SECONDS - asked))
	fi
	local trails=--trails
	[ "${RM_ALERT_TRAILS:-1}" = 1 ] || trails=""
	# shellcheck disable=SC2086
	out=$("${RM_ALERT_SMOKE:-$RM_SRC/scripts/beta/smoke-test.sh}" --local $trails 2>&1 </dev/null); rc=$?
	if [ "$rc" = 0 ]; then
		cmd_clear site "working again: the local smoke tests pass"
		rm -f "$state/rider-strike"
		rider_parts ""
	else
		fails=$(printf '%s\n' "$out" | grep -E '^(FAIL|smoke-test:)' | head -n 8)
		failing site "$(same_id "$fails")" \
			"the local smoke tests fail:"$'\n'"${fails:-$(printf '%s\n' "$out" | tail -n 4)}"
		# Riders hear of it once it is seen twice in a row (the second check), not at a router's
		# one-off restart, whether or not Discord took the alert.
		if [ -f "$state/rider-strike" ]; then rider_parts "$(parts_of "$out")"; else rider_parts ""; fi
		: >"$state/rider-strike"
	fi
	out=$("${RM_ALERT_COMPOSE:-$RM_SRC/scripts/beta/beta-compose.sh}" exec -T worker ./manage.py check_operations 2>&1 </dev/null); rc=$?
	# Only a finished check can clear anything: a worker that is down prints no summary line.
	{ [ "$rc" = 0 ] || grep -qE '^[0-9]+ stale task\(s\), ' <<<"$out"; } && ran=1
	# Tonight's backup missing (45 minutes late) is posted at once, under its own key.
	backup=$(grep '^no backup:' <<<"$out")
	if [ -n "$backup" ]; then
		cmd_send backup-missing "$(printf '%s' "$backup" | sha256sum | cut -c1-16)" "$backup (a killed one reruns once by 09:00 UTC; docs/BETA-RUNBOOK.md, \"Alerts\")"
	elif [ -n "$ran" ]; then
		cmd_clear backup-missing "the nightly backup has succeeded again"
	fi
	# A transit timetable running out: under its own key, untagged and once a week, since it can
	# stand for three (core.transit.schedule_alert).
	transit=$(grep '^transit:' <<<"$out")
	if [ -n "$transit" ]; then
		REPEAT_MIN=10080 cmd_send transit "$(same_id "$transit")" "$transit"
	elif [ -n "$ran" ]; then
		cmd_clear transit "no transit timetable is about to run out"
	fi
	# A pause is said, not alerted (check_operations exits 0 on it alone): left out of the post.
	out=$(printf '%s\n' "$out" | grep -vE '^(no backup|transit|paused):|^[[:space:]]*$')
	if [ "$rc" = 0 ] || { [ -n "$backup$transit" ] && [ -n "$ran" ] && ! grep -qvE '^[0-9]+ stale task\(s\), ' <<<"$out"; }; then
		cmd_clear operations "check_operations is clear again"
	else
		out=$(printf '%s\n' "$out" | head -n 12)
		failing operations "$(same_id "$out")" "check_operations reports:"$'\n'"$out"
	fi
	watch_pc_pull
	watch_s3_backup
	watch_public
	watch_api_log
	watch_containers
	watch_memory_kills
	watch_router_limit
	watch_host
	note_event watch 1
	prune_events
	return 0
}

# --- The riders' status line ---------------------------------------------------------------------
# A small status.json beside the front end (nginx: location = /status.json, read from
# $RM_DATA/status), which the app reads at open and when a request fails, and shows as one line
# only while something is wrong. nginx serves it even while the api is stopped for a deploy.
# {"state": "updating"} while the release agent deploys; {"state": "degraded", "parts": [...]}
# while the watch's smoke tests fail (routing, trails, search); no file at all when all is well.
# No $RM_DATA/status directory (made once at install, BETA-RUNBOOK.md "Alerts"), nothing written.
status_dir() { printf '%s' "${RM_STATUS_DIR:-${RM_DATA:+$RM_DATA/status}}"; }

# What the riders cannot do, from the smoke tests' FAIL lines: routing (no health, no route),
# trails (a trail graph), search (place search or a place name).
parts_of() {
	local fails parts=""
	fails=$(printf '%s\n' "$1" | grep '^FAIL')
	grep -qE 'healthz|a route comes back' <<<"$fails" && parts="$parts routing"
	grep -qE 'graph' <<<"$fails" && parts="$parts trails"
	grep -qE 'place search|place name' <<<"$fails" && parts="$parts search"
	printf '%s' "${parts# }"
}

rider_parts() { # "routing trails search" or "" (all well)
	mkdir -p "$state" && chmod 700 "$state"
	printf '%s\n' "$1" >"$state/rider-parts"
	write_status
}

write_status() {
	local dir json parts
	dir=$(status_dir)
	[ -n "$dir" ] && [ -d "$dir" ] || return 0
	parts=$(cat "$state/rider-parts" 2>/dev/null)
	if [ -f "$state/rider-updating" ]; then
		json='{"state": "updating"}'
	elif [ -n "$parts" ]; then
		json=$(printf '%s\n' $parts | sed 's/.*/"&"/' | paste -sd, - | sed 's/,/, /g; s/^/{"state": "degraded", "parts": [/; s/$/]}/')
	else
		rm -f "$dir/status.json"
		return 0
	fi
	(umask 022 && printf '%s\n' "$json" >"$dir/.status.json.new") && mv -f "$dir/.status.json.new" "$dir/status.json"
}

cmd_status() { # updating | done
	mkdir -p "$state" && chmod 700 "$state"
	case "${1:-}" in
		updating) : >"$state/rider-updating" ;;
		done) rm -f "$state/rider-updating" ;;
		*) die "status updating|done" ;;
	esac
	write_status
	return 0
}

# The public address, as a tester's phone reaches it: DNS, nginx and TLS, which the local smoke
# tests and the heartbeat (both on 127.0.0.1) never pass through. Asked from this host, so a dead
# host is still the heartbeat's to report. 200 "ok" or 401 (a site password) both mean nginx and
# the api answered. No RM_BETA_HOST, no check.
watch_public() {
	local host code body days end
	host=${RM_BETA_HOST:-$(env_value RM_BETA_HOST)}
	host=${host:-${RM_CD_HOST:-}}
	[ -n "$host" ] || return 0
	body=$(mktemp)
	code=$("${CURL:-curl}" -sS --max-time 20 -o "$body" -w '%{http_code}' "https://$host/healthz" 2>/dev/null </dev/null) || code=000
	if { [ "$code" = 200 ] && grep -q '^ok' "$body"; } || [ "$code" = 401 ]; then
		cmd_clear public "the public address answers again"
	else
		failing public "$code" "the public address does not answer (/healthz through nginx and TLS: HTTP $code). Check nginx (sudo nginx -t), DNS and the certificate."
	fi
	rm -f "$body"
	read -r days end < <(cert_days "$host")
	[ -n "${days:-}" ] || return 0
	if [ "$days" -lt "${RM_ALERT_CERT_DAYS:-14}" ]; then
		cmd_send certificate "$end" "the public address's certificate ends in $days days ($end); its renewal has failed. See sudo certbot renew --dry-run."
	else
		cmd_clear certificate "the certificate was renewed ($days days left)"
	fi
}

# The api's access log for the last ten minutes (docker/api-entrypoint.sh's format: time, "METHOD
# path", status, bytes, microseconds, agent; paths already carry no ids): server errors and slow
# route plans, which a tester sees as a failed or endless plan and may never report.
watch_api_log() {
	local lines n5 slow
	# Kept for watch_memory_kills: gunicorn's master logs each worker it lost here too.
	api_log=$("${RM_ALERT_COMPOSE:-$RM_SRC/scripts/beta/beta-compose.sh}" logs --no-color --no-log-prefix --since 10m api 2>/dev/null </dev/null)
	lines=$(printf '%s\n' "$api_log" | grep -oE '"[A-Z]+ [^" ]+" [0-9]{3} [0-9-]+ [0-9]+') || lines=""
	# 500, 502, 504 and up: a 503 is the planner's own "busy, try again" when both routing
	# slots are full, which the slow-plans check below reports as what it is.
	n5=$(printf '%s\n' "$lines" | awk '$3 ~ /^5/ && $3 != 503' | grep -c .)
	# The nightly scorecard's own long plans are not riders (scripts/route_scorecard.py's agent).
	slow=$(printf '%s\n' "$api_log" | grep -v '"routemaker-scorecard"' | grep -oE '"[A-Z]+ [^" ]+" [0-9]{3} [0-9-]+ [0-9]+' | awk -v s="${RM_ALERT_SLOW_S:-30}" '$2 ~ /^\/api\/route"?$/ && $5 >= s * 1000000' | grep -c .)
	if [ "$n5" -ge "${RM_ALERT_5XX:-3}" ]; then
		cmd_send server-errors "5xx" "the api answered $n5 requests with a server error in the last 10 minutes:"$'\n'"$(printf '%s\n' "$lines" | awk '$3 ~ /^5/ && $3 != 503 { print $1, $2, $3 }' | tr -d '"' | sort | uniq -c | sort -rn | head -n 5)"
	else
		cmd_clear server-errors "server errors are back under ${RM_ALERT_5XX:-3} in 10 minutes"
	fi
	if [ "$slow" -ge "${RM_ALERT_SLOW_N:-3}" ]; then
		cmd_send slow-plans "slow" "$slow route plans took over ${RM_ALERT_SLOW_S:-30} s in the last 10 minutes (riders wait for one of beta's two routing slots; docs/BETA-RUNBOOK.md, \"Alerts\")"
	else
		cmd_clear slow-plans "route plans are quick again"
	fi
}

# Each container's restarts and out-of-memory kills, against the last check's counts
# ($state/restart-counts, never an alert key): compose restarts a killed container on its own, so without this a memory
# spike in the middle of a ride leaves no trace but a failed plan.
watch_containers() {
	local ids now prev="$state/restart-counts" news=""
	command -v "${RM_ALERT_DOCKER:-docker}" >/dev/null 2>&1 || return 0
	ids=$("${RM_ALERT_COMPOSE:-$RM_SRC/scripts/beta/beta-compose.sh}" --profile offroad ps -a -q 2>/dev/null </dev/null | grep -E '^[0-9a-f]+$') || return 0
	# shellcheck disable=SC2086
	now=$("${RM_ALERT_DOCKER:-docker}" inspect -f '{{.Name}} {{.RestartCount}} {{.State.OOMKilled}}' $ids 2>/dev/null | sed 's|^/||') || return 0
	[ -n "$now" ] || return 0
	mkdir -p "$state" && chmod 700 "$state"
	if [ -f "$prev" ]; then
		news=$(awk 'NR == FNR { seen[$1] = $2; next } ($1 in seen) && $2 > seen[$1] { printf "%s restarted %d time(s)%s\n", $1, $2 - seen[$1], ($3 == "true" ? ", killed for memory" : "") }' "$prev" - <<<"$now")
	fi
	printf '%s\n' "$now" >"$prev"
	[ -z "$news" ] || cmd_send restarts "$(printf '%s' "$now" | sha256sum | cut -c1-16)" "containers restarted since the last check:"$'\n'"$news"
}

# --- Kills inside a container, and the day's record ----------------------------------------------
# A kernel OOM kill of a process that is not the container's PID 1 (a gunicorn worker, pg_dump
# under the worker, a postgres backend) restarts nothing, so watch_containers never sees it. The
# container's cgroup counts it: oom_kill in memory.events (cgroup v2) or memory.oom_control (v1).
# Counts are kept per container id in $state/oom-counts (a recreate is a new id from 0), and
# each check's kills go to $state/events ("time kind count", two days kept) for the api's hourly
# count, the daily post and the heartbeat's "a watch finished lately".
note_event() { # kind count
	[ "${2:-0}" -gt 0 ] 2>/dev/null || return 0
	mkdir -p "$state" && chmod 700 "$state"
	printf '%s %s %s\n' "$(date +%s)" "$1" "$2" >>"$state/events"
}
events_since() { # seconds kind-regex: the total
	awk -v since=$(($(date +%s) - $1)) -v kind="$2" '$1 >= since && $2 ~ kind { n += $3 } END { print n + 0 }' "$state/events" 2>/dev/null || echo 0
}
last_event() { # kind: when it was last noted, 0 for never
	awk -v kind="$1" '$2 == kind { t = $1 } END { print t + 0 }' "$state/events" 2>/dev/null
}
prune_events() {
	[ -f "$state/events" ] || return 0
	awk -v since=$(($(date +%s) - 2 * 86400)) '$1 >= since' "$state/events" >"$state/events.new" && mv -f "$state/events.new" "$state/events"
}

# The file holding a container's oom_kill count: from the cgroup /proc/PID/cgroup names (any
# driver), else docker's usual places for the systemd and cgroupfs drivers. Nothing printed when
# none is readable (no count, no alert).
oom_file() { # pid full-id
	local proc=${RM_ALERT_PROC:-/proc} root=${RM_ALERT_CGROUP_ROOT:-/sys/fs/cgroup} v2 v1 f
	v2=$(sed -n 's/^0:://p' "$proc/$1/cgroup" 2>/dev/null | head -n 1)
	v1=$(sed -n 's/^[0-9]*:[^:]*memory[^:]*://p' "$proc/$1/cgroup" 2>/dev/null | head -n 1)
	[ "$v2" != / ] || v2=""
	[ "$v1" != / ] || v1=""
	for f in ${v2:+"$root$v2/memory.events"} "$root/system.slice/docker-$2.scope/memory.events" \
		"$root/docker/$2/memory.events" ${v1:+"$root/memory$v1/memory.oom_control"} \
		"$root/memory/system.slice/docker-$2.scope/memory.oom_control" "$root/memory/docker/$2/memory.oom_control"; do
		[ -r "$f" ] && grep -q '^oom_kill ' "$f" && { printf '%s' "$f"; return 0; }
	done
	return 1
}

watch_memory_kills() {
	local ids="" rows="" id pid svc f n prev="$state/oom-counts" now="" first=0 old rise urgent="" api_oom=0 api_kill api_timeout hour
	mkdir -p "$state" && chmod 700 "$state"
	[ -f "$prev" ] || first=1
	command -v "${RM_ALERT_DOCKER:-docker}" >/dev/null 2>&1 &&
		ids=$("${RM_ALERT_COMPOSE:-$RM_SRC/scripts/beta/beta-compose.sh}" --profile offroad ps -q 2>/dev/null </dev/null | grep -E '^[0-9a-f]+$')
	# shellcheck disable=SC2086
	[ -z "$ids" ] || rows=$("${RM_ALERT_DOCKER:-docker}" inspect -f '{{.Id}} {{.State.Pid}} {{index .Config.Labels "com.docker.compose.service"}}' $ids 2>/dev/null </dev/null)
	while read -r id pid svc; do
		[ -n "$svc" ] && [[ $id =~ ^[0-9a-f]+$ ]] && [[ $pid =~ ^[1-9][0-9]*$ ]] || continue
		f=$(oom_file "$pid" "$id") || continue
		n=$(awk '$1 == "oom_kill" { print $2 + 0; exit }' "$f")
		now="$now$id $svc ${n:-0}"$'\n'
		[ "$first" = 0 ] || continue
		# A container not in the last check's list started since, so from 0.
		old=$(awk -v id="$id" '$1 == id { print $3 }' "$prev")
		rise=$((${n:-0} - ${old:-0}))
		[ "$rise" -gt 0 ] || continue
		note_event "oom-$svc" "$rise"
		case "$svc" in
			api) api_oom=$rise ;;
			worker | postgis) urgent="$urgent$svc: $rise kill(s) for memory since the last check"$'\n' ;;
		esac
	done <<<"$rows"
	[ -z "$now" ] || printf '%s' "$now" >"$prev"
	[ -z "$urgent" ] || cmd_send memory-kills "$(printf '%s' "$now" | sha256sum | cut -c1-16)" \
		"killed for memory inside a container (its job is lost):"$'\n'"$urgent"
	# The api's gunicorn workers: a memory kill shows as both a count and a SIGKILL line, so the
	# larger of the two; a timeout is its own line.
	api_kill=$(printf '%s\n' "${api_log:-}" | grep -c 'was sent SIGKILL')
	[ "$api_oom" -le "$api_kill" ] || api_kill=$api_oom
	api_timeout=$(printf '%s\n' "${api_log:-}" | grep -c 'WORKER TIMEOUT')
	note_event api-kill "$api_kill"
	note_event api-timeout "$api_timeout"
	hour=$(events_since 3600 '^api-(kill|timeout)$')
	if [ "$hour" -ge "${RM_ALERT_API_KILLS:-3}" ]; then
		cmd_send api-kills "api-kills" "the api lost $hour gunicorn workers in the last hour (memory or timeout), each failing its request. See docs/BETA-RUNBOOK.md, \"Alerts\"."
	else
		cmd_clear api-kills "the api's workers are holding up again (under ${RM_ALERT_API_KILLS:-3} lost in an hour)"
	fi
}

# The routers' shared memory limit (scripts/beta/router-limit.sh), where it is set up. A router killed
# because the eight together reached it counts in its own container's oom_kill like any other kill,
# and a router is its container's first process, so that count goes with the container. The
# slice's stays: `oom` in its memory.events.local rises when its own limit, not a container's, runs
# out (by 1 to 3 for one kill, measured 2027-01-01), so each check notes it once, not a number of kills.
ROUTER_SLICE=system-rmrouters.slice
watch_router_limit() {
	local n old ids said prev="$state/router-limit-count"
	n=$(awk '$1 == "oom" { print $2 + 0; exit }' "${RM_ALERT_CGROUP_ROOT:-/sys/fs/cgroup}/system.slice/$ROUTER_SLICE/memory.events.local" 2>/dev/null)
	if [ -n "$n" ]; then
		old=$(cat "$prev" 2>/dev/null) || old=$n
		# A smaller count is a slice made again (a reboot), so from 0.
		[ "$n" -ge "$old" ] || old=0
		mkdir -p "$state" && printf '%s\n' "$n" >"$prev"
		if [ "$n" -gt "$old" ]; then
			note_event router-limit 1
			cmd_send router-limit "$n" "the routers together ran out of their shared 5 GiB since the last check; the kernel stopped the largest one, which starts again (docs/BETA-RUNBOOK.md, \"One memory limit for the routers\")"
		fi
	fi
	# Routers made for the slice have caps the host cannot hold without its limit.
	ids=$("${RM_ALERT_COMPOSE:-$RM_SRC/scripts/beta/beta-compose.sh}" --profile offroad ps -q 2>/dev/null </dev/null | grep -E '^[0-9a-f]+$') || return 0
	# shellcheck disable=SC2086
	if "${RM_ALERT_DOCKER:-docker}" inspect -f '{{.HostConfig.CgroupParent}}' $ids 2>/dev/null </dev/null | grep -qx "$ROUTER_SLICE" &&
		! said=$("${RM_ALERT_ROUTER_LIMIT:-$RM_SRC/scripts/beta/router-limit.sh}" check 2>&1 </dev/null); then
		failing router-limit-off "off" "routers run with the larger caps, but their shared limit is not in force, so the host can run out of memory (${said:-no answer}). Run scripts/beta/router-limit.sh undo"
	else
		cmd_clear router-limit-off "the routers' shared memory limit is in force, or no router depends on it"
	fi
}

# Free space on /, Docker's disk, DATA_ROOT and RM_STATE, one line per disk: "dir free-MiB".
disks_free() {
	local root data dir line free mount seen=" "
	root=""
	command -v "${RM_ALERT_DOCKER:-docker}" >/dev/null 2>&1 && root=$("${RM_ALERT_DOCKER:-docker}" info -f '{{.DockerRootDir}}' 2>/dev/null </dev/null)
	data=${RM_DATA:-$(env_value DATA_ROOT)}
	for dir in / ${root:+"$root"} ${data:+"$data"} ${RM_STATE:+"$RM_STATE"}; do
		line=$("${RM_ALERT_DF:-df}" -Pm "$dir" 2>/dev/null | awk 'NR == 2 { print $4, $6 }')
		free=${line%% *} mount=${line#* }
		[ -n "$free" ] || continue
		case "$seen" in *" $mount "*) continue ;; esac
		seen="$seen$mount "
		printf '%s %s\n' "$dir" "$free"
	done
}

# Days left on the public address's certificate, or nothing when it cannot be read.
cert_days() { # host
	local end
	command -v "${RM_ALERT_OPENSSL:-openssl}" >/dev/null 2>&1 || return 0
	end=$(timeout 20 "${RM_ALERT_OPENSSL:-openssl}" s_client -servername "$1" -connect "$1:443" </dev/null 2>/dev/null |
		"${RM_ALERT_OPENSSL:-openssl}" x509 -noout -enddate 2>/dev/null | sed -n 's/^notAfter=//p')
	[ -n "$end" ] || return 0
	end=$(date -u -d "$end" +%s 2>/dev/null) || return 0
	printf '%s %s\n' $(((end - $(date -u +%s)) / 86400)) "$(date -u -d "@$end" +%F)"
}

# The daily post (12:00 UTC), sent whatever it says, so a day without one is itself the alarm.
cmd_daily() {
	local kills api_kill api_timeout shared runs newest at bytes name disks host cert bad="" text line
	kills=$(awk -v since=$(($(date +%s) - 86400)) '$1 >= since && $2 ~ /^oom-/ { n[substr($2, 5)] += $3 } END { for (s in n) printf "%s %d, ", s, n[s] }' "$state/events" 2>/dev/null)
	kills=${kills%, }
	api_kill=$(events_since 86400 '^api-kill$')
	api_timeout=$(events_since 86400 '^api-timeout$')
	runs=$(events_since 86400 '^watch$')
	shared=$(events_since 86400 '^router-limit$')
	[ -z "$kills" ] && [ "$api_kill" = 0 ] && [ "$api_timeout" = 0 ] && [ "$shared" = 0 ] || bad=1
	[ "$runs" -ge "${RM_ALERT_DAILY_RUNS:-100}" ] || bad=1
	# Read through the worker: the backups folder is 0700 for the containers' uid, and this
	# script has no sudo.
	newest=$("${RM_ALERT_COMPOSE:-$RM_SRC/scripts/beta/beta-compose.sh}" exec -T worker \
		find /data/backups -maxdepth 1 -name 'routemaker-*.dump.age' -printf '%T@ %s %f\n' 2>/dev/null </dev/null |
		grep -E '^[0-9]+(\.[0-9]+)? [0-9]+ routemaker-' | sort -n | tail -n 1)
	if read -r at bytes name <<<"$newest" && [ -n "$name" ]; then
		at=$((($(date +%s) - ${at%.*}) / 3600))
		line="backup: $name, $at h old, $((bytes / 1048576)) MB"
		[ "$at" -lt 25 ] || bad=1
	else
		line="backup: none found"
		bad=1
	fi
	if [ -n "${RM_BACKUP_BUCKET:-}" ]; then
		if [ -n "${name:-}" ] && [ "$(head -n 1 "$RM_STATE/s3-backup" 2>/dev/null)" = "$name" ]; then
			line="$line, copied to S3"
			[ ! -f "$RM_STATE/s3-backup-failing" ] || { line="$line, but the S3 job is failing"; bad=1; }
		else
			line="$line, NOT in S3"
			bad=1
		fi
	fi
	disks=$(disks_free | while read -r d f; do
		printf '%s %s GiB%s, ' "$d" "$((f / 1024))" "$([ "$f" -ge "${RM_ALERT_DISK_MIB:-2048}" ] || echo ' (low)')"
	done)
	case "$disks" in *"(low)"*) bad=1 ;; esac
	host=${RM_BETA_HOST:-$(env_value RM_BETA_HOST)}
	host=${host:-${RM_CD_HOST:-}}
	cert=""
	[ -z "$host" ] || cert=$(cert_days "$host")
	if [ -n "$cert" ] && [ "${cert%% *}" -lt "${RM_ALERT_CERT_DAYS:-14}" ]; then bad=1; fi
	text="daily, last 24 h: ${bad:+ATTENTION}"
	[ -n "$bad" ] || text="${text}OK"
	text="$text"$'\n'"memory kills: ${kills:-none}; api workers lost: $api_kill killed, $api_timeout timed out"
	[ "$shared" = 0 ] || text="$text; the routers' shared 5 GiB ran out in $shared check(s)"
	text="$text"$'\n'"$line"
	text="$text"$'\n'"disk free: ${disks%, }${cert:+ | certificate: ${cert%% *} days}"
	text="$text"$'\n'"watch: $runs runs"
	post "$text"
	return 0
}

# The host itself: memory available to new processes (beta has no swap, so a spike kills a
# container) and free space on /, on Docker's disk, and on the data and state folders (DATA_ROOT:
# postgres, tiles, backups, the front end; RM_STATE: the pre-release snapshots), each disk once.
watch_host() {
	local avail dir free low=""
	avail=$(awk '/^MemAvailable:/ { print int($2 / 1024) }' "${RM_ALERT_MEMINFO:-/proc/meminfo}" 2>/dev/null)
	if [ -n "$avail" ] && [ "$avail" -lt "${RM_ALERT_MEM_MIB:-300}" ]; then
		failing memory "low" "the host has only $avail MiB of memory available (under ${RM_ALERT_MEM_MIB:-300}); the next spike kills a container"
	else
		cmd_clear memory "the host's memory is back over ${RM_ALERT_MEM_MIB:-300} MiB available"
	fi
	while read -r dir free; do
		[ -n "$free" ] && [ "$free" -lt "${RM_ALERT_DISK_MIB:-2048}" ] && low="$low $dir ($free MiB free)"
	done < <(disks_free)
	if [ -n "$low" ]; then
		failing disk "$(printf '%s' "$low" | sed 's/[0-9]* MiB//')" "the host is short of disk:$low (under ${RM_ALERT_DISK_MIB:-2048} MiB). See docs/BETA-RUNBOOK.md, \"Disk\" under continuous deployment."
	else
		cmd_clear disk "the host has enough disk again"
	fi
}

# The nightly route scorecard (docs/SCORECARD.md; the owner, 2026-11-12, "Both": nightly on the
# beta and on the PC when he starts it). It plans through the api's own /api/route on this host,
# so riders' routing slots and rate limits apply to it as to anyone, one plan at a time. What
# serves the plans is fingerprinted before and after (every container, routers included, and each
# graph's `current` build): a run that saw a deploy, a map swap or a router restart is kept as
# mixed and says nothing.
scorecard_dir() { printf '%s/scorecard' "$RM_STATE"; }
scorecard_print() { # what serves routes: every container (api and routers) and each graph's build
	local data link
	"${RM_ALERT_COMPOSE:-$RM_SRC/scripts/beta/beta-compose.sh}" ps -q 2>/dev/null </dev/null | sort
	data=${RM_SCORECARD_DATA_ROOT:-${RM_DATA:-$(env_value DATA_ROOT)}}
	[ -n "$data" ] || return 0
	for link in "$data"/tiles/*/current; do
		[ -e "$link" ] || [ -L "$link" ] || continue
		printf '%s %s\n' "$link" "$(readlink "$link")"
	done
}
cmd_scorecard() {
	local port host dir before after newest out id
	if [ -f "$cd_dir/lock" ]; then
		exec 9<"$cd_dir/lock"
		# The watch pass holds this lock for a minute or two every few minutes, a deploy for longer.
		flock -w "${RM_SCORECARD_LOCK_WAIT_S:-600}" 9 || { echo "alert: a deploy pass held the lock for 10 minutes; scorecard skipped tonight"; return 0; }
		flock -u 9
	fi
	port=$(env_value BETA_API_PORT)
	host=${RM_BETA_HOST:-$(env_value RM_BETA_HOST)}
	host=${host:-${RM_CD_HOST:-}}
	[ -n "$host" ] || { echo "alert: no RM_BETA_HOST in .env; scorecard not run" >&2; return 0; }
	dir=$(scorecard_dir)
	mkdir -p "$dir" && chmod 700 "$dir"
	before=$(scorecard_print | sha256sum | cut -c1-16)
	"$py" "$RM_SRC/scripts/route_scorecard.py" nightly --base-url "http://127.0.0.1:${port:-8087}" \
		--host "$host" --dir "$dir" </dev/null || {
		echo "alert: the scorecard run failed" >&2
		cmd_send scorecard-failed "$(date -u +%F)" "the nightly route scorecard did not run (see journalctl --user -u $SCORECARD_UNIT)"
		return 0
	}
	after=$(scorecard_print | sha256sum | cut -c1-16)
	newest=$(find "$dir" -maxdepth 1 -name 'run-*Z.json' | sort | tail -n 1)
	[ -n "$newest" ] || return 0
	if [ "$before" != "$after" ]; then
		mv "$newest" "${newest%.json}.mixed.json"
		echo "alert: the api or a map changed during the scorecard run; kept as mixed, not compared"
		return 0
	fi
	out=$("$py" "$RM_SRC/scripts/route_scorecard.py" findings --dir "$dir" </dev/null) || return 0
	id=$(printf '%s\n' "$out" | head -n 1 | tr -cd '0-9TZ')
	[ -n "$id" ] || { echo "alert: scorecard: nothing moved"; return 0; }
	cmd_send scorecard "$id" "$(printf '%s\n' "$out" | tail -n +2)"
}

# The owner's PC copies the nightly dumps off this host (scripts/pc/pull-beta-backups.sh) and,
# after each run that ends ok, writes the newest dump's name to $RM_STATE/pc-backup-pull. Once that
# file is over PC_PULL_STALE_MIN old the copy has stopped: failing, or not running at all. No file
# means the PC copy is not set up, and nothing is said.
PC_PULL_STALE_MIN=2160
watch_pc_pull() {
	local mark="$RM_STATE/pc-backup-pull" last
	[ -f "$mark" ] && [ "${RM_ALERT_PC_PULL:-1}" != 0 ] || return 0
	last=$(head -n 1 "$mark" | tr -cd 'A-Za-z0-9._-')
	if [ -n "$(find "$mark" -mmin +"$PC_PULL_STALE_MIN" 2>/dev/null)" ]; then
		cmd_send pc-backup-pull "$last" "the PC has not copied the beta's backups for over $((PC_PULL_STALE_MIN / 60)) h (last copied: ${last:-unknown}, $(date -u -r "$mark" +%Y-%m-%dT%H:%MZ)). See pull-beta-backups.log on the PC and docs/OPERATIONS.md, \"Off-box copies of beta backups\"."
	else
		cmd_clear pc-backup-pull "the PC is copying the beta's backups again (newest ${last:-unknown})"
	fi
}

# The S3 copy (scripts/beta/backup-s3.sh, hourly): $RM_STATE/s3-backup names the newest copy there
# and is dated when that backup was made. Nothing is said until vars.sh names the bucket; from
# then, no copy at all counts from the first check that saw none. Passes that keep failing are
# posted after 12 h (our default), since a failing one may not delete the copies due to go: they
# go at 6 days, so that leaves half a day of the promised week.
S3_STALE_MIN=2160
S3_FAILING_MIN=720
watch_s3_backup() {
	local mark="$RM_STATE/s3-backup" last="none yet" why
	[ -n "${RM_BACKUP_BUCKET:-}" ] || return 0
	if [ -f "$mark" ]; then
		last=$(head -n 1 "$mark" | tr -cd 'A-Za-z0-9._-')
	else
		mark="$state/s3-backup-since"
		[ -f "$mark" ] || { mkdir -p "$state" && chmod 700 "$state" && : >"$mark"; }
	fi
	why=$(head -n 1 "$RM_STATE/s3-backup-error" 2>/dev/null)
	if [ -n "$(find "$mark" -mmin +"$S3_STALE_MIN" 2>/dev/null)" ]; then
		cmd_send s3-backup "$last" "no backup in S3 from the last $((S3_STALE_MIN / 60)) h (newest: $last).${why:+ Last error: $why.} See docs/OPERATIONS.md, \"The S3 copy of beta backups\"."
	elif [ -n "$(find "$RM_STATE/s3-backup-failing" -mmin +"$S3_FAILING_MIN" 2>/dev/null)" ]; then
		cmd_send s3-backup failing "the S3 copy of the backups has failed for over $((S3_FAILING_MIN / 60)) h: ${why:-unknown}. Old copies may outlast the privacy page's week. See docs/OPERATIONS.md, \"The S3 copy of beta backups\"."
	else
		cmd_clear s3-backup "the S3 copy of the backups works again (newest: $last)"
	fi
}

# One value from the beta's .env: the last line naming the key, without quotes. Only that key is
# read; the file is never sourced (it holds every secret the stack has).
env_value() {
	sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*//p" "${BETA_ENV_FILE:-$RM_SRC/.env}" 2>/dev/null |
		tail -n 1 | tr -d '\r' | sed "s/^['\"]//; s/['\"]\$//"
}

# The off-host uptime check: the service tells the owner when the pings stop, which covers what
# nothing on this host can report (the host, Docker, the timers or the webhook gone). It pings
# only while the api answers its own health check and a watch finished in the last
# RM_ALERT_WATCH_MIN minutes, so a dead api, or a watch that stopped (its timer, a stuck lock),
# stops the pings like a dead host. A watch that stood aside for a deploy pass that recently has not
# stopped: then the last finished one may be RM_ALERT_DEPLOY_MIN minutes old, so a long install
# (v0.50.0's took 49 minutes, 2026-12-25) is not reported as an outage, and a stuck lock still is. Exit 0 whether or not it pinged: a missing or odd setting is
# a line in the journal, not a failure.
cmd_heartbeat() {
	local url port host answer code now last skipped limit
	url=$(env_value HEALTHCHECK_PING_URL)
	[ -n "$url" ] || { echo "alert: no HEALTHCHECK_PING_URL in .env; not pinged"; return 0; }
	good_webhook "$url" || { echo "alert: HEALTHCHECK_PING_URL is not a plain https:// address; not pinged" >&2; return 0; }
	port=$(env_value BETA_API_PORT)
	host=${RM_BETA_HOST:-$(env_value RM_BETA_HOST)}
	host=${host:-${RM_CD_HOST:-}}
	[ -n "$host" ] || { echo "alert: no RM_BETA_HOST in .env; not pinged" >&2; return 0; }
	answer=$("${CURL:-curl}" -sS --max-time 10 -H "Host: $host" "http://127.0.0.1:${port:-8087}/healthz" 2>/dev/null </dev/null) || answer=""
	case "$answer" in
		ok*) ;;
		*) echo "alert: the api's /healthz did not answer ok; not pinged"; return 0 ;;
	esac
	now=$(date +%s)
	limit=${RM_ALERT_WATCH_MIN:-30}
	last=$(last_event watch)
	skipped=$(last_event watch-skipped)
	[ $((now - ${skipped:-0})) -gt $((limit * 60)) ] || limit=${RM_ALERT_DEPLOY_MIN:-120}
	if [ $((now - ${last:-0})) -gt $((limit * 60)) ]; then
		echo "alert: no watch has finished in $limit minutes; not pinged"
		return 0
	fi
	# The address goes to curl as a config on standard input, like the webhook: never an argument.
	code=$(printf 'url = "%s"\n' "$url" | "${CURL:-curl}" -K - -sS --max-time 10 --retry 2 -o /dev/null -w '%{http_code}' 2>/dev/null) || code=000
	case "$code" in
		2??) echo "alert: healthy; pinged" ;;
		*) echo "alert: the uptime check answered HTTP $code; not pinged" >&2 ;;
	esac
	return 0
}

cmd_set_webhook() { # file test-command
	local url
	[ -t 0 ] && echo "Paste the webhook address, press Enter, then Ctrl-D:" >&2
	IFS= read -r url || [ -n "$url" ] || die "no address read"
	url=${url%$'\r'}
	good_webhook "$url" || die "that is not a plain https:// address; nothing was written"
	mkdir -p "$RM_STATE"
	(umask 077 && printf '%s\n' "$url" >"$1.new") && mv -f "$1.new" "$1"
	echo "webhook saved in $1 (mode 600); try it: alert.sh $2"
}

# A release's notes in the release channel: the title, then the notes in as many messages as
# Discord needs, cut at line ends (a line longer than a message is cut by characters). Python
# does the cutting, so a cut never lands inside a character. state/release-posted holds "TAG"
# once every message is posted, or "TAG:N" after the first N: a failed pass resumes there.
# Exit 0 posted, already posted or nothing to post to; 1 not (yet) posted, tried again next time.
cmd_release_notes() { # tag [file]
	[ $# = 1 ] || [ $# = 2 ] || die "release-notes TAG [FILE]"
	[[ $1 =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "a tag is vX.Y.Z ('$1')"
	local tag=$1 file=${2:-} posted="$state/release-posted" url dir count done_n=0 n rc
	url=$(webhook "$release_hook_file")
	[ -n "$url" ] || { echo "alert: no release webhook set (alert.sh set-release-webhook); notes for $tag not posted"; return 0; }
	good_webhook "$url" || { echo "alert: $release_hook_file does not hold a plain https:// address; notes for $tag not posted" >&2; return 0; }
	mkdir -p "$state" && chmod 700 "$state"
	if [ -f "$posted" ] && grep -qxF "$tag" "$posted"; then echo "alert: notes for $tag were already posted"; return 0; fi
	[ -f "$posted" ] && n=$(grep -E "^${tag//./\\.}:[0-9]+$" "$posted" | tail -n 1) && done_n=${n#*:}
	dir=$(mktemp -d)
	count=$(PYTHONUTF8=1 "$py" - "$file" "**RouteMaker $tag is on beta**" "$MAX_CHARS" "$dir" <<'PY'
import pathlib, sys
path, title, limit, out = sys.argv[1], sys.argv[2], int(sys.argv[3]), pathlib.Path(sys.argv[4])
lines = [title]
if path and pathlib.Path(path).is_file():
    lines += [""] + pathlib.Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
chunks, cur, size = [], [], 0
for line in lines:
    line = line.rstrip()
    for piece in [line[i : i + limit] for i in range(0, len(line), limit)] or [""]:
        add = len(piece) + (1 if cur else 0)
        if cur and size + add > limit:
            chunks.append("\n".join(cur))
            cur, size, add = [], 0, len(piece)
        cur.append(piece)
        size += add
chunks.append("\n".join(cur))
chunks = [c.strip("\n") for c in chunks if c.strip()]
for n, chunk in enumerate(chunks):
    (out / str(n)).write_text(chunk, encoding="utf-8")
print(len(chunks))
PY
	) || { rm -rf "$dir"; echo "alert: could not read the notes for $tag" >&2; return 1; }
	for ((n = done_n; n < count; n++)); do
		[ "$n" = "$done_n" ] || sleep "${RM_ALERT_CHUNK_SLEEP:-1}"
		post_to "$release_hook_file" set-release-webhook "$(cat "$dir/$n")"; rc=$?
		if [ "$rc" != 0 ]; then
			record_release "$tag" "$tag:$n"
			rm -rf "$dir"
			echo "alert: notes for $tag stopped after $n of $count messages; the rest are tried next time" >&2
			return 1
		fi
	done
	rm -rf "$dir"
	record_release "$tag" "$tag"
	return 0
}
record_release() { # tag line: the tag's one line in release-posted
	local posted="$state/release-posted"
	{ [ ! -f "$posted" ] || grep -vE "^${1//./\\.}(:[0-9]+)?$" "$posted"; printf '%s\n' "$2"; } >"$posted.new"
	mv -f "$posted.new" "$posted"
}

cmd_install() {
	local enable=1 unit_dir bin="$cd_dir/bin"
	[ "${1:-}" != --no-enable ] || { enable=0; shift; }
	[ $# = 0 ] || die "install takes only --no-enable"
	[ "$(id -u)" != 0 ] || die "run this as the beta's login user, not root"
	for c in curl flock sha256sum "$py"; do command -v "$c" >/dev/null 2>&1 || die "$c is not installed"; done
	mkdir -p "$bin" && chmod 700 "$cd_dir"
	install -m 700 "$self" "$bin/alert.sh"
	# Copied, not run from the checkout: a rollback to a release without it must not stop the deleting.
	[ "$here" = "$bin" ] || install -m 700 "$here/backup-s3.sh" "$bin/backup-s3.sh"
	unit_dir=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user
	mkdir -p "$unit_dir"
	cat >"$unit_dir/$UNIT.service" <<UNITEOF
# Written by scripts/beta/alert.sh install (docs/BETA-RUNBOOK.md, "Alerts").
[Unit]
Description=RouteMaker beta: check the site and post an alert if it is broken

[Service]
Type=oneshot
Environment=PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
Environment=RM_VARS=$vars
ExecStart="$bin/alert.sh" watch
TimeoutStartSec=10min
Nice=10
UNITEOF
	cat >"$unit_dir/$UNIT.timer" <<UNITEOF
# Written by scripts/beta/alert.sh install (docs/BETA-RUNBOOK.md, "Alerts").
[Unit]
Description=RouteMaker beta: check the site about every 10 minutes

[Timer]
OnActiveSec=3min
OnUnitInactiveSec=10min
RandomizedDelaySec=60

[Install]
WantedBy=timers.target
UNITEOF
	cat >"$unit_dir/$HEARTBEAT_UNIT.service" <<UNITEOF
# Written by scripts/beta/alert.sh install (docs/BETA-RUNBOOK.md, "Alerts").
[Unit]
Description=RouteMaker beta: ping the off-host uptime check while the api is healthy

[Service]
Type=oneshot
Environment=PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
Environment=RM_VARS=$vars
ExecStart="$bin/alert.sh" heartbeat
TimeoutStartSec=2min
UNITEOF
	cat >"$unit_dir/$HEARTBEAT_UNIT.timer" <<UNITEOF
# Written by scripts/beta/alert.sh install (docs/BETA-RUNBOOK.md, "Alerts").
[Unit]
Description=RouteMaker beta: ping the uptime check every 5 minutes

[Timer]
OnActiveSec=1min
OnUnitActiveSec=5min
AccuracySec=20s

[Install]
WantedBy=timers.target
UNITEOF
	cat >"$unit_dir/$SCORECARD_UNIT.service" <<UNITEOF
# Written by scripts/beta/alert.sh install (docs/SCORECARD.md).
[Unit]
Description=RouteMaker beta: the nightly route scorecard

[Service]
Type=oneshot
Environment=PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
Environment=RM_VARS=$vars
ExecStart="$bin/alert.sh" scorecard
TimeoutStartSec=120min
Nice=10
UNITEOF
	cat >"$unit_dir/$SCORECARD_UNIT.timer" <<UNITEOF
# Written by scripts/beta/alert.sh install (docs/SCORECARD.md).
[Unit]
Description=RouteMaker beta: the route scorecard at 05:15 UTC

[Timer]
# In UTC, so it never meets the 07:00 UTC backup.
OnCalendar=*-*-* 05:15:00 UTC
RandomizedDelaySec=5min

[Install]
WantedBy=timers.target
UNITEOF
	cat >"$unit_dir/$DAILY_UNIT.service" <<UNITEOF
# Written by scripts/beta/alert.sh install (docs/BETA-RUNBOOK.md, "Alerts").
[Unit]
Description=RouteMaker beta: the daily summary post

[Service]
Type=oneshot
Environment=PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
Environment=RM_VARS=$vars
ExecStart="$bin/alert.sh" daily
TimeoutStartSec=5min
UNITEOF
	cat >"$unit_dir/$DAILY_UNIT.timer" <<UNITEOF
# Written by scripts/beta/alert.sh install (docs/BETA-RUNBOOK.md, "Alerts").
[Unit]
Description=RouteMaker beta: the daily summary at 12:00 UTC

[Timer]
OnCalendar=*-*-* 12:00:00 UTC
AccuracySec=1min

[Install]
WantedBy=timers.target
UNITEOF
	cat >"$unit_dir/$S3_UNIT.service" <<UNITEOF
# Written by scripts/beta/alert.sh install (docs/OPERATIONS.md, "The S3 copy of beta backups").
[Unit]
Description=RouteMaker beta: copy the newest encrypted backup to S3

[Service]
Type=oneshot
Environment=PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
Environment=RM_VARS=$vars
ExecStart="$bin/backup-s3.sh"
TimeoutStartSec=55min
Nice=10
UNITEOF
	cat >"$unit_dir/$S3_UNIT.timer" <<UNITEOF
# Written by scripts/beta/alert.sh install (docs/OPERATIONS.md, "The S3 copy of beta backups").
[Unit]
Description=RouteMaker beta: the S3 copy of the backups, every hour at :35

[Timer]
# The 07:00 UTC backup is given 30 minutes, so 07:35 is the first pass after it.
OnCalendar=*-*-* *:35:00 UTC
AccuracySec=1min

[Install]
WantedBy=timers.target
UNITEOF
	echo "installed $bin/alert.sh; units: $unit_dir/{$UNIT,$HEARTBEAT_UNIT,$SCORECARD_UNIT,$DAILY_UNIT,$S3_UNIT}.{service,timer}"
	[ -n "$(webhook)" ] || echo "no webhook yet: alert.sh set-webhook, then alert.sh test"
	[ -n "$(env_value HEALTHCHECK_PING_URL)" ] || echo "no HEALTHCHECK_PING_URL in .env yet: the heartbeat pings nothing until it is there"
	if [ "$enable" = 1 ]; then
		systemctl --user daemon-reload && systemctl --user enable --now "$UNIT.timer" "$HEARTBEAT_UNIT.timer" "$SCORECARD_UNIT.timer" "$DAILY_UNIT.timer" "$S3_UNIT.timer" ||
			die "systemctl --user could not enable the timers"
		echo "timers enabled: $(systemctl --user is-active "$UNIT.timer" "$HEARTBEAT_UNIT.timer" "$SCORECARD_UNIT.timer" "$DAILY_UNIT.timer" "$S3_UNIT.timer" | tr '\n' ' ')"
	else
		echo "not enabled (--no-enable): systemctl --user daemon-reload && systemctl --user enable --now $UNIT.timer $HEARTBEAT_UNIT.timer $SCORECARD_UNIT.timer $DAILY_UNIT.timer $S3_UNIT.timer"
	fi
}
cmd_uninstall() {
	local unit_dir=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user unit
	for unit in "$UNIT" "$HEARTBEAT_UNIT" "$SCORECARD_UNIT" "$DAILY_UNIT" "$S3_UNIT"; do
		systemctl --user disable --now "$unit.timer" 2>/dev/null || true
		rm -f "$unit_dir/$unit.service" "$unit_dir/$unit.timer"
	done
	systemctl --user daemon-reload 2>/dev/null || true
	echo "timers and units removed; $hook_file, $release_hook_file and $state are kept"
}

main() {
	local command=${1:-}
	case "$command" in '' | -h | --help) usage; return 0 ;; esac
	shift
	load_vars
	case "$command" in
		send) cmd_send "$@" ;;
		note) [ $# = 1 ] || die "note MESSAGE"; post "$1"; return 0 ;;
		clear) cmd_clear "$@" ;;
		watch) cmd_watch ;;
		status) [ $# = 1 ] || die "status updating|done"; cmd_status "$1" ;;
		heartbeat) cmd_heartbeat ;;
		daily) cmd_daily ;;
		scorecard) cmd_scorecard ;;
		scorecard-report) "$py" "$RM_SRC/scripts/route_scorecard.py" report --dir "$(scorecard_dir)" ;;
		test) post "test message from alert.sh test; alerts reach this channel" ;;
		set-webhook) cmd_set_webhook "$hook_file" test ;;
		release-test) post_to "$release_hook_file" set-release-webhook "RouteMaker: test message; release notes reach this channel"; [ $? != 1 ] ;;
		set-release-webhook) cmd_set_webhook "$release_hook_file" release-test ;;
		release-notes) cmd_release_notes "$@" ;;
		install) cmd_install "$@" ;;
		uninstall) cmd_uninstall ;;
		*) die "unknown command '$command' (--help)" ;;
	esac
}

main "$@"; exit $?
