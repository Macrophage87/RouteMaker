#!/usr/bin/env bash
# The test box: the machine that built a map, started again after it powered itself off, serves a
# private copy of the site on that map to the owner's phone over Tailscale, and runs simulations on
# it. Run ON THE BOX, as ubuntu; from elsewhere, scripts/cloud/test-box.sh. docs/OPERATIONS.md,
# "The test box".
#
#   box-test.sh setup                 once a box: Tailscale, its sign-in, and the start at boot
#   box-test.sh start [--hours N] [--no-serve] [RUN]
#                                     a session: the site (or, with --no-serve, only the database)
#                                     for N hours at most [4]. RUN (its name, or its s3:// address)
#                                     must be the run whose map the box holds, which is the default
#   box-test.sh sim [--detach] NAME [ARG...]
#                                     scripts/cloud/sims/NAME.sh (below), in the session that is up
#                                     or in one of its own with no site
#   box-test.sh status                the site's address, until when, and what the site lacks
#   box-test.sh summary               the last simulation: how it stands, then its SUMMARY.md
#   box-test.sh stop [--no-power-off] ends the session and powers off. The disk, the database and
#                                     the graphs stay
#   box-test.sh live ADDRESS          the live site's address (https://NAME), kept on the box: from the
#                                     next start, the test site's Settings links back to it
#   box-test.sh boot                  what the boot unit runs (never by hand)
#   box-test.sh yield [--check] RUN_URL   what box-rebuild.sh runs before it touches anything
#
# A session is bounded three ways. `shutdown -P` is set before anything is started (4 hours, our
# default). The keeper, a background copy of this script that holds ~/cloud-runs/.box-test.lock for
# as long as the session lasts, ends it after 45 minutes with no request from the phone and no
# simulation (10 with no site; both our default). And box-idle-stop.sh, which counts that lock as
# busy, stops a box whose keeper died. Every end is a power-off, which with the launch template's
# shutdown behavior Stop is a stop. .box-test/power-off holds the exact time of the power-off that was
# set, and outlives the session, so that a later build can take back that one and no other.
#
# A build always wins. A session never starts while a build runs or waits to be carried on, and
# box-rebuild.sh ends one (yield), even one still starting, before it deletes or restores anything;
# it refuses while a simulation runs. An older box-rebuild.sh does not ask, so the keeper also looks
# for its lock. No power-off is made here while a build holds its lock.
#
# The database. The build's export renamed the new map's schema from `live` to `staging`. A session
# renames it back, once the run is known to be uploaded (state/upload.done) and the database to be
# that run's, and `live_old`, the map it replaced, stays for before and after. The end renames it to
# `staging` again, so a --refire of the run finds what its export left. .box-test/renamed names the run
# whose schema is renamed, until it is seen to be back: a session cut off by the power leaves it, and
# the next start, stop or yield goes by it.
#
# What is off: sign-in, Discord, every key (blank in the session's own compose file, whatever
# .env says) and the worker with all its jobs, which is not started. The build's .env and compose
# files are not edited. The firewall (fw_up) lets no container reach AWS's credential address or
# anything outside the box, and lets the box open nothing into the tailnet.
#
# At boot (the unit routemaker-box-test, made by setup). A systemd unit and not an @reboot line:
# box-rebuild.sh rewrites the crontab, and Tailscale and Docker are waited for in order. It is there
# so that a box the owner starts in the AWS phone app needs no computer; to turn that off:
# sudo systemctl disable routemaker-box-test. It leaves the box alone when
#   - a build is to be carried on (its `# rm-box-rebuild` @reboot line) or runs;
#   - within 3 minutes (our default) anyone sends the box a command: a launcher's own first
#     command arrives a minute or two after the boot, and test-box.sh asks for its own session;
#   - the run on the disk did not finish.
# A spot box that AWS took back in a session is started again by AWS, not by the owner. The keeper
# notes AWS's notice, and the next boot powers the box off again and serves nothing. A box started
# by hand before AWS has started it therefore stops itself once: start it again.
#
# A simulation: sims/NAME.sh BUILD_DIR DATA_ROOT OUT_DIR [ARG...], with SIM_SCHEMA (live),
# SIM_OLD_SCHEMA (live_old, or empty), SIM_RUN, SIM_CPUS, SIM_MEM_MIB; also SIM_RUN_DIR (the run's
# folder on the box), SIM_API_URL and SIM_API_HOST (the api as the stack's containers reach it, and
# the Host to send). It writes only to OUT_DIR, SUMMARY.md first. A line `# SIM-NEEDS: api routers`
# in it names what is started for it beside the database: api, routers, photon. OUT_DIR goes to
# RUN_URL/sims/NAME-<utc>/, SHA256SUMS last. One at a time.
#
# Environment (for tests): CLOUD_AWS [aws], CLOUD_DOCKER [docker], CLOUD_SUDO [sudo], CLOUD_GIT [git],
# CLOUD_CURL [curl], CLOUD_TAILSCALE [tailscale], CLOUD_IPTABLES [iptables], CLOUD_IP6TABLES
# [ip6tables], CLOUD_CRONTAB [crontab], CLOUD_PGREP [pgrep], CLOUD_SYSTEMCTL [systemctl],
# CLOUD_POWEROFF [sudo poweroff], CLOUD_RUNS [~/cloud-runs], CLOUD_BUILD_DIR [~/rm-build],
# CLOUD_LOCKS [/proc/locks], CLOUD_SHUTDOWN_SCHEDULED [/run/systemd/shutdown/scheduled],
# CLOUD_IMDS [http://169.254.169.254], CLOUD_DF [df], CLOUD_MEMINFO [/proc/meminfo],
# CLOUD_IDLE_WATCH_FILE [/etc/routemaker/idle-stop.watch], CLOUD_TEST_ROOT [/, where setup writes],
# CLOUD_TEST_IDLE_S [2700], CLOUD_TEST_SIM_IDLE_S [600], CLOUD_TEST_POLL_S [30], CLOUD_TEST_GRACE_S
# [180], CLOUD_TEST_READY_S [300], CLOUD_TEST_CUT_S [30].
set -Eeuo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
self="$here/$(basename "${BASH_SOURCE[0]}")"
# shellcheck source=scripts/lib/script-format.sh
. "$here/../lib/script-format.sh"
die() { sf_fail_open; echo "box-test: $*" >&2; exit 2; }
note() { echo "box-test: $(date -u +%H:%M:%SZ) $*"; }

export PATH="$PATH:/snap/bin"
AWS=${CLOUD_AWS:-aws}
DOCKER=${CLOUD_DOCKER:-docker}
SUDO=${CLOUD_SUDO-sudo}
GIT=${CLOUD_GIT:-git}
CURL=${CLOUD_CURL:-curl}
TAILSCALE=${CLOUD_TAILSCALE:-tailscale}
CRONTAB=${CLOUD_CRONTAB:-crontab}
PGREP=${CLOUD_PGREP:-pgrep}
SYSTEMCTL=${CLOUD_SYSTEMCTL:-systemctl}
POWEROFF=${CLOUD_POWEROFF:-sudo poweroff}
DF=${CLOUD_DF:-df}
runs=${CLOUD_RUNS:-$HOME/cloud-runs}
build_dir=${CLOUD_BUILD_DIR:-$HOME/rm-build}
root=${CLOUD_TEST_ROOT:-}
imds=${CLOUD_IMDS:-http://169.254.169.254}
watch_file=${CLOUD_IDLE_WATCH_FILE:-/etc/routemaker/idle-stop.watch}
scheduled=${CLOUD_SHUTDOWN_SCHEDULED:-/run/systemd/shutdown/scheduled}
T="$runs/.box-test"
session="$T/session"
lock_file="$runs/.box-test.lock"
sim_lock="$runs/.box-test.sim.lock"
build_lock="$runs/.box-rebuild.lock"
# What the owner sees of the tailnet name is public (HTTPS publishes it in the certificate log), so
# it says nothing (our default).
ts_hostname=spare
min_free_gb=10 # our default
MEMCACHED_IMAGE=docker.io/library/memcached:1.6.44-alpine@sha256:dfacdbd93e7a6f1ad63801753a1fc959dc678a5a1d2141ff438d57e6d8793fc3
variants=(standard no-trail ebike weekend offroad mtb paved paved-weekend)
routers=("${variants[@]/#/valhalla-}")
# Every key and sign-in setting compose.yaml hands the api: blank here, whatever .env says.
# tests/test_box_test.py holds the list to compose.yaml's.
blank=(DISCORD_CLIENT_ID DISCORD_REDIRECT_URI DISCORD_CLIENT_SECRET GOOGLE_CLIENT_ID GOOGLE_CLIENT_SECRET
	GOOGLE_REDIRECT_URI APPLE_CLIENT_ID APPLE_TEAM_ID APPLE_KEY_ID APPLE_PRIVATE_KEY APPLE_REDIRECT_URI
	GARMIN_CLIENT_ID GARMIN_CLIENT_SECRET GARMIN_REDIRECT_URI WAHOO_CLIENT_ID WAHOO_CLIENT_SECRET
	WAHOO_REDIRECT_URI BOOTSTRAP_INSTANCE_ADMIN_DISCORD_ID DC311_API_KEY FEEDBACK_WEBHOOK_URL
	ANDROID_APP_ID ANDROID_CERT_SHA256 WMATA_API_KEY SWIFTLY_API_KEY BIKESHARE_FEEDS MTA_BUS_API_KEY NJTRANSIT_USERNAME
	NJTRANSIT_PASSWORD MAPILLARY_ACCESS_TOKEN CENSUS_API_KEY DJANGO_DEBUG
	TEST_SITE_URL)

# The locks (8 the simulation's, 9 the session's) are never handed to a command: one that outlived
# this script would hold them.
quiet_fds() { "$@" 8>&- 9>&-; }
# shellcheck disable=SC2086 # empty in tests, or sudo with its options
root_do() { quiet_fds $SUDO "$@"; }
# shellcheck disable=SC2086 # a command and its words
power_off() {
	# A build may have started while the session was ending.
	if held "$build_lock"; then
		note "a build has started on this box: it stays up"
		drop_timer
		return 0
	fi
	quiet_fds $POWEROFF || true
}
compose() {
	local files=(-f compose.yaml -f compose.override.yaml)
	[ ! -e "$T/compose.test.yaml" ] || files+=(-f "$T/compose.test.yaml")
	(cd "$build_dir" && exec "$DOCKER" compose --progress quiet "${files[@]}" "$@") 8>&- 9>&-
}
# Nothing, and no failure, where the file is not there.
env_value() { [ ! -r "$build_dir/.env" ] || sed -n "s/^$1=//p" "$build_dir/.env" | tail -n1; }
data_root=$(env_value DATA_ROOT)
data_root=${data_root:-/srv/routemaker/data}
psql_() {
	local user db
	user=$(env_value PGUSER) db=$(env_value PGDATABASE)
	compose exec -T postgis psql -U "${user:-routemaker}" -d "${db:-routemaker}" -AtX \
		-v ON_ERROR_STOP=1 -c "$1" </dev/null
}
field() { { sed -n "s/^$1=//p" "$session" 2>/dev/null || true; } | tail -n1; }
set_field() {
	{ grep -v "^$1=" "$session" 2>/dev/null || true; echo "$1=$2"; } >"$session.part" && mv "$session.part" "$session"
}
# Read from the kernel's list, never by taking the lock: that could make a starting box-rebuild.sh
# think another copy runs.
held() {
	local inode
	inode=$(stat -c %i "$1" 2>/dev/null) || return 1
	grep -q ":$inode " "${CLOUD_LOCKS:-/proc/locks}"
}
build_waits() { grep -q '# rm-box-rebuild' <<<"$("$CRONTAB" -l 2>/dev/null)"; }
clock() { TZ=America/New_York date -d "@$1" '+%-I:%M %p %Z'; }
# The bucket's region, kept by launch.sh for the idle stop.
region=$(sed -n 's/^REGION=//p' "$watch_file" 2>/dev/null | tail -n1) || region=""
[ -z "$region" ] || export AWS_DEFAULT_REGION="$region" AWS_REGION="$region"

# --- the firewall ------------------------------------------------------------------------
# In three chains of our own, taken away at the end (a build needs the network):
#   filter, first in FORWARD: nothing from any container to AWS's credential address, and nothing
#     from the stack's own network to anywhere outside it. REJECT and not DROP, so the api's live
#     feeds fail at once and never hold a page.
#   mangle, before Tailscale's own filter rules, which accept: into the box from the tailnet only
#     the site (443), and nothing new out to it, from the box or from a container. An answer to the
#     phone is not new.
# RM-TEST-IN's first rule also counts the phone's requests for the idle stop. Packets under 120
# bytes are not counted, which leaves out the keep-alives of an open page (our default, unmeasured).
ipt() { root_do "${CLOUD_IPTABLES:-iptables}" -w "$@"; }
ipt6() { root_do "${CLOUD_IP6TABLES:-ip6tables}" -w "$@"; }
fw_down() {
	local f
	ipt -D FORWARD -j RM-TEST 2>/dev/null || true
	ipt -F RM-TEST 2>/dev/null || true
	ipt -X RM-TEST 2>/dev/null || true
	for f in ipt ipt6; do
		$f -t mangle -D PREROUTING -i tailscale0 -j RM-TEST-IN 2>/dev/null || true
		$f -t mangle -D OUTPUT -o tailscale0 -j RM-TEST-OUT 2>/dev/null || true
		$f -t mangle -D FORWARD -o tailscale0 -j RM-TEST-OUT 2>/dev/null || true
		for c in RM-TEST-IN RM-TEST-OUT; do
			$f -t mangle -F "$c" 2>/dev/null || true
			$f -t mangle -X "$c" 2>/dev/null || true
		done
	done
}
fw_up() { # BRIDGE: the stack's network
	local f
	fw_down
	ipt -N RM-TEST &&
		ipt -A RM-TEST -d 169.254.169.254/32 -j REJECT &&
		ipt -A RM-TEST -i "$1" ! -o "$1" -m conntrack --ctstate NEW -j REJECT &&
		ipt -I FORWARD 1 -j RM-TEST || return 1
	for f in ipt ipt6; do
		$f -t mangle -N RM-TEST-IN &&
			$f -t mangle -A RM-TEST-IN -p tcp --dport 443 -m length --length 120:65535 &&
			$f -t mangle -A RM-TEST-IN -p tcp --dport 443 -j RETURN &&
			$f -t mangle -A RM-TEST-IN -m conntrack --ctstate NEW -j DROP &&
			$f -t mangle -I PREROUTING 1 -i tailscale0 -j RM-TEST-IN &&
			$f -t mangle -N RM-TEST-OUT &&
			$f -t mangle -A RM-TEST-OUT -m conntrack --ctstate NEW -j DROP &&
			$f -t mangle -I OUTPUT 1 -o tailscale0 -j RM-TEST-OUT &&
			$f -t mangle -I FORWARD 1 -o tailscale0 -j RM-TEST-OUT || return 1
	done
}
requests_seen() { ipt -t mangle -nvxL RM-TEST-IN 2>/dev/null | awk 'NR == 3 { print $1 }'; }

# --- the end of a session ----------------------------------------------------------------
ts_up() { # SECONDS to wait for a sign-in, 0 for ever. The flags must be the same every time
	local wait=()
	[ "$1" = 0 ] || wait=(--timeout "${1}s")
	root_do "$TAILSCALE" up --hostname="$ts_hostname" --accept-dns=false --accept-routes=false --ssh=false \
		${wait[@]+"${wait[@]}"}
}
# The power-off a session set, taken back so that it cannot cut a build off. Another's (a launcher's or
# a build's own, set since) has another time, and stays.
drop_timer() {
	local ours now
	ours=$(cat "$T/power-off" 2>/dev/null) || return 0
	now=$(sed -n 's/^USEC=//p' "$scheduled" 2>/dev/null) || now=""
	if [ -n "$ours" ] && [ "$ours" = "$now" ]; then
		root_do shutdown -c >/dev/null 2>&1 || note "WARNING: could not take back the session's power-off: sudo shutdown -c"
	fi
	rm -f "$T/power-off"
}
# The map's schema gets the build's name again. 1 when that could not be done or seen: the note
# (.box-test/renamed) then stays for the next stop, start or yield.
put_back() {
	[ -e "$T/renamed" ] || return 0
	# Another run's database by now: its schemas are its build's.
	if [ "$(cat "$T/renamed")" = "$(box_run)" ]; then
		case "$(psql_ "SELECT to_regnamespace('live') IS NOT NULL AND to_regnamespace('staging') IS NULL" 2>/dev/null)" in
			t)
				compose stop api >/dev/null 2>&1
				psql_ "ALTER SCHEMA live RENAME TO staging" >/dev/null 2>&1 || return 1 ;;
			f) ;;
			*) return 1 ;;
		esac
	fi
	rm -f "$T/renamed"
}
# Everything the session started, by whoever holds its lock. The database's schema goes back first.
teardown() {
	set +e
	[ ! -e "$session" ] || set_field state ending
	put_back || note "WARNING: the map's schema may still be named live; the next start, stop or build looks again"
	# The database gets its time to close; nothing else holds anything.
	compose stop --timeout 120 postgis >/dev/null 2>&1
	# "*": without it, down leaves the four routers that are behind a profile.
	compose --profile "*" down --remove-orphans --timeout 10 >/dev/null 2>&1 || note "WARNING: docker compose down failed"
	fw_down
	root_do "$TAILSCALE" down >/dev/null 2>&1
	rm -rf "$T/site"
	[ ! -e "$session" ] || mv "$session" "$T/last-session"
	set -e
}
# What a session left, by whoever has taken its lock. 1 when the database could not be put back.
clear_up() {
	[ -e "$session" ] || [ -e "$T/renamed" ] || return 0
	if [ -e "$T/renamed" ] && ! psql_ "SELECT 1" >/dev/null 2>&1; then
		compose up -d --wait --wait-timeout 300 postgis >/dev/null 2>&1 || true
	fi
	teardown
	[ ! -e "$T/renamed" ]
}
# Ends the session another process holds: its holder is told to go, then this one has the lock. Told
# again every 5 seconds, since one that has only just begun has not said yet who it is.
take_over() {
	local pid n sig=TERM
	exec 9>>"$lock_file"
	for ((n = 0; n < 60; n++)); do
		pid=$(field pid)
		[ "$n" -lt 54 ] || sig=KILL
		if held "$lock_file" && [[ "$pid" =~ ^[0-9]+$ ]] &&
			[[ "$(tr '\0' ' ' 2>/dev/null <"/proc/$pid/cmdline")" == *box-test* ]]; then
			kill "-$sig" "$pid" 2>/dev/null || true
		fi
		! flock -w 5 9 || return 0
	done
	return 1
}
sim_running() { held "$sim_lock"; }
cut_sim() { # WHY
	local pid
	sim_running || return 0
	pid=$(sed -n 's/^pid=//p' "$T/sim" 2>/dev/null) || true
	echo "$1" >"$T/cut"
	note "stopping the simulation $(sed -n 's/^name=//p' "$T/sim"): $1"
	[[ "$pid" =~ ^[0-9]+$ ]] || return 0
	kill -TERM "$pid" 2>/dev/null || true
	# It sends what it has.
	for ((n = 0; n < 120; n++)); do sim_running || return 0; quiet_fds sleep 1; done
}
reclaim_notice() {
	local token
	token=$(quiet_fds "$CURL" -sf --connect-timeout 1 -m 2 -X PUT "$imds/latest/api/token" \
		-H 'X-aws-ec2-metadata-token-ttl-seconds: 60' 2>/dev/null) || return 1
	quiet_fds "$CURL" -sf --connect-timeout 1 -m 2 -H "X-aws-ec2-metadata-token: $token" \
		"$imds/latest/meta-data/spot/instance-action" >/dev/null 2>&1
}

# --- keeper ------------------------------------------------------------------------------
keeper() {
	local last seen="" now count off serve limit
	set_field pid "$$"
	set_field state ready
	off=$(field off) serve=$(field serve) last=$(date +%s)
	limit=${CLOUD_TEST_IDLE_S:-2700}
	[ "$serve" = 1 ] || limit=${CLOUD_TEST_SIM_IDLE_S:-600}
	while :; do
		quiet_fds sleep "${CLOUD_TEST_POLL_S:-30}"
		now=$(date +%s)
		if held "$build_lock"; then
			note "a build has started on this box: the session ends, the box stays up"
			cut_sim "a build started on the box"
			drop_timer
			teardown
			return 0
		fi
		if reclaim_notice; then touch "$T/reclaimed"; fi
		if sim_running; then last=$now; fi
		if [ "$serve" = 1 ]; then
			count=$(requests_seen) || count=""
			if [ -n "$count" ] && [ "$count" != "$seen" ]; then last=$now seen=$count; fi
		fi
		if [ "$now" -ge $((off - 240)) ]; then
			cut_sim "the session's time was up at $(clock "$off")"
			note "the session's time is up: powering off"
		elif [ $((now - last)) -ge "$limit" ]; then
			# A simulation takes its lock, then looks at the state; this looks the other way round.
			set_field state ending
			if sim_running; then set_field state ready; continue; fi
			note "nothing was asked of the box for $((limit / 60)) minutes: powering off"
		else
			continue
		fi
		teardown
		power_off
		return 0
	done
}

# --- start -------------------------------------------------------------------------------
# The run on the box, as RUN_URL. box-rebuild.sh writes DATA_ROOT/.cloud-run; .box-rebuild.db is its
# older record, a name alone.
box_run() {
	local name watch
	cat "$data_root/.cloud-run" 2>/dev/null && return 0
	name=$(cat "$runs/.box-rebuild.db" 2>/dev/null) || return 1
	watch=$(sed -n 's/^WATCH=//p' "$watch_file" 2>/dev/null) || true
	[ -n "$watch" ] || return 1
	echo "$watch/$name"
}
manifest() { sed -n "s/^$1=//p" "$runs/$run/$2/MANIFEST.txt" 2>/dev/null | tail -n1; }
write_compose() { # NAME IP
	local s k
	{
		echo "# Written by scripts/cloud/box-test.sh for one session; never committed."
		echo "services:"
		for s in postgis photon api caddy "${routers[@]}" rebuild worker; do
			echo "  $s:"
			echo "    restart: \"no\""
			case "$s" in
				postgis) ;;
				photon) printf '    volumes: ["%s:/photon/data"]\n' "$T/photon" ;;
				caddy)
					cat <<-EOC
						    ports: !override ["$2:443:443"]
						    environment: { CADDY_SITE_ADDRESS: "https://$1" }
						    volumes:
						      - "$T/caddy:/data"
						      - "$T/site:/srv/frontend:ro"
						      - "$T/tls:/tls:ro"
						      - "$T/Caddyfile:/etc/caddy/Caddyfile:ro"
					EOC
					;;
				api)
					echo "    environment:"
					for k in "${blank[@]}"; do echo "      $k: \"\""; done
					echo "      DJANGO_ALLOWED_HOSTS: \"localhost${1:+,$1}\""
					echo "      DJANGO_CSRF_TRUSTED_ORIGINS: \"${1:+https://$1}\""
					# The calmer route's later look runs only where the workers share a cache, as on the beta.
					echo "      ROUTE_CACHE_LOCATION: \"memcached:11211\"" ;;
			esac
		done
		# As in compose.beta.yaml.
		cat <<-EOC
			  memcached:
			    image: $MEMCACHED_IMAGE
			    restart: "no"
			    command: ["memcached", "-m", "48", "-t", "2", "-c", "64", "-U", "0"]
			    deploy: { resources: { limits: { memory: 64M, cpus: "0.25" } } }
		EOC
	} >"$T/compose.test.yaml"
}
# The run's own Caddyfile with one line more: the certificate Tailscale made, from two files. Caddy
# can also ask Tailscale for a .ts.net certificate itself, but only through tailscaled's control
# socket, which would have to be mounted into the container that faces the phone; a session is
# far shorter than a certificate's 90 days, so nothing has to renew it. Caddy stays the TLS end: its
# base map rule compares the page's address with the one it was asked for, which `tailscale serve` in
# front would change (http for https), and every base map request would be a 403.
write_caddyfile() { # FROM TO
	awk '{ print } $0 == "{$CADDY_SITE_ADDRESS} {" { print "\ttls /tls/site.crt /tls/site.key"; n++ }
		END { exit n != 1 }' "$1" >"$2"
}
# The front end of the run's commit, built on the box and kept for the next session. The published
# image (ghcr.io, frontend-<commit>) exists for released commits only, and a map's commit is mostly
# not one.
front_end() { # COMMIT
	local out="$T/front/$1" sum nm image
	[ ! -s "$out/index.html" ] || return 0
	image=$(bash "$here/../beta/frontend-build.sh" --print-image) || return 1
	sum=$(sha256sum "$build_dir/frontend/package-lock.json" | cut -c1-16)
	nm="$T/npm/$sum"
	quiet_fds "$DOCKER" image inspect "$image" >/dev/null 2>&1 || quiet_fds "$DOCKER" pull -q "$image" || return 1
	if [ ! -e "$nm/done" ]; then
		note "installing the front end's packages (npm ci)"
		rm -rf "$T/npm" && mkdir -p "$nm" &&
			cp "$build_dir/frontend/package.json" "$build_dir/frontend/package-lock.json" "$nm/" &&
			quiet_fds "$DOCKER" run --rm --init -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$nm:/app" -w /app "$image" \
				npm ci --no-audit --no-fund </dev/null && touch "$nm/done" || return 1
	fi
	note "building the front end of commit ${1:0:12}"
	rm -rf "$T/front"
	mkdir -p "$out.part"
	quiet_fds bash "$here/../beta/frontend-build.sh" --no-tests --docker-opt --init "$build_dir" "$nm/node_modules" "$out.part" \
		>"$T/front.log" 2>&1 || { tail -n 20 "$T/front.log" >&2; return 1; }
	mv "$out.part" "$out"
}
# The line in the corner of the app and the way back to the live site (frontend/src/lib/testMap.ts):
# in the served page only.
origin_re='^https://[a-z0-9-]+(\.[a-z0-9-]+)+(:[0-9]{1,5})?$'
live_site() { # its address, or nothing
	local at
	at=$(cat "$T/live" 2>/dev/null) || return 0
	[[ ! "$at" =~ $origin_re ]] || echo "$at"
}
mark_page() { # INDEX BUILD OFF
	local live marks="<meta name=\"routemaker-test-map\" content=\"$2;$3\">"
	live=$(live_site)
	[ -z "$live" ] || marks+="<meta name=\"routemaker-live-site\" content=\"$live\">"
	sed -i "s|<head>|<head>$marks|" "$1" && grep -q 'routemaker-test-map' "$1"
}
live() { # ADDRESS
	local at=${1:-}
	at=${at%/}
	at=${at,,}
	[[ $# = 1 && "$at" =~ $origin_re ]] || die "usage: box-test.sh live https://NAME (the live site's address, nothing after the name)"
	mkdir -p "$T"
	echo "$at" >"$T/live"
	echo "box-test: from the next start, the test site links back to $at"
}
# The base map is the run's when its stamp says what the run's own fetch_basemap.sh would write.
base_map_stamp() {
	RM_COVERAGE_AREAS=$areas sh "$build_dir/scripts/fetch_basemap.sh" --print-stamps 2>/dev/null |
		sed -n 's/^\.region\.source //p'
}
base_map() {
	local want
	want=$(base_map_stamp) || want=""
	if [ -n "$want" ] && [ -s "$data_root/basemap/region.pmtiles" ] &&
		[ "$(cat "$data_root/basemap/.region.source" 2>/dev/null)" = "$want" ]; then return 0; fi
	quiet_fds env CLOUD_DATA_ROOT="$data_root" bash "$here/box-extra.sh" basemap "$build_dir" "$areas" "$T/basemap"
}
# The day may be another (fetch_basemap.sh takes one near a day that is gone), the areas may not.
has_base_map() {
	local want got
	want=$(base_map_stamp) || return 1
	got=$(cat "$data_root/basemap/.region.source" 2>/dev/null) || return 1
	[ -s "$data_root/basemap/region.pmtiles" ] && [ -n "$want" ] && [ "${got##* }" = "${want##* }" ]
}
extras_in() { # what the run made beside the map; each is left out without harm
	local extras="$runs/$run/extras" from to="$data_root/basemap/contours.pmtiles"
	from="$extras/contours/contours.pmtiles"
	if ! has_contours; then
		rm -f "$T/contours.run"
		if [ ! -s "$from" ]; then
			# An earlier run's, whose areas may be others. A copy: that run's folder has its own.
			root_do rm -f "$to"
		elif root_do cp "$from" "$to.part" && root_do chmod a+r "$to.part" && root_do mv "$to.part" "$to"; then
			echo "$url" >"$T/contours.run"
		else
			note "WARNING: no topo lines: the copy failed"
		fi
	fi
	from="$extras/photon/photon.tar"
	if [ -s "$from" ] && ! has_photon; then
		if [ "$(free_bytes)" -lt $(($(stat -c %s "$from") + min_free_gb * 1073741824)) ]; then
			note "WARNING: no place search: too little room to unpack its index"
			return 0
		fi
		note "unpacking the place search index"
		rm -f "$T/photon.run"
		root_do rm -rf "$T/photon"
		if mkdir -p "$T/photon" && root_do tar -C "$T/photon" --numeric-owner -xf "$from"; then
			echo "$url" >"$T/photon.run"
		else
			root_do rm -rf "$T/photon"
			note "WARNING: no place search: its index could not be unpacked"
		fi
	fi
}
free_bytes() { "$DF" -B1 --output=avail "$data_root" | tail -n1 | tr -d ' '; }
has_photon() { [ "$(cat "$T/photon.run" 2>/dev/null)" = "$url" ]; }
has_contours() { [ "$(cat "$T/contours.run" 2>/dev/null)" = "$url" ] && [ -s "$data_root/basemap/contours.pmtiles" ]; }
lacks() { # what the site goes without, in words
	local out=""
	has_base_map || out+=", base map"
	has_contours || out+=", topo lines"
	has_photon || out+=", place search"
	echo "${out#, }"
}
# Each named service answers on the stack's own network, asked from the api's container.
answers() { # SECONDS NAME...
	local limit=$1 s
	shift
	set -- "${@/#/http://}"
	# shellcheck disable=SC2016 # python's
	compose exec -T api python3 -c 'import sys, time, urllib.request as u
until = time.time() + float(sys.argv[1])
for url in sys.argv[2:]:
    while True:
        try:
            u.urlopen(u.Request(url, headers={"Host": "localhost"} if "/healthz" in url else {}), timeout=5).read()
            break
        except OSError as e:
            if time.time() > until:
                sys.exit(f"no answer from {url}: {e}")
            time.sleep(2)' "$limit" "$@" </dev/null
}
bring_up() { # api | routers | photon ...
	local want=() ask=() r
	for r in "$@"; do
		case "$r" in
			db) ;;
			api) want+=(api memcached) ask+=(127.0.0.1:8000/healthz) ;;
			routers) want+=("${routers[@]}"); ask+=("${routers[@]/%/:8002/status}") ;;
			photon) if has_photon; then want+=(photon); ask+=(photon:2322/status); fi ;;
			*) echo "box-test: cannot start '$r' (api, routers, photon)" >&2; return 1 ;;
		esac
	done
	[ "${#want[@]}" -gt 0 ] || return 0
	compose --profile "*" up -d --no-deps "${want[@]}" || return 1
	# The questions are asked from the api, so without it the caller waits for its own.
	[[ " ${want[*]} " != *" api "* ]] || answers "${CLOUD_TEST_READY_S:-300}" "${ask[@]}"
}

# A long step of start, in the background, so that a TERM (a build's yield) is acted on at once and
# not when the step has ended. In a process group of its own, which start_failed ends.
child=""
long() {
	local rc=0
	set -m
	"$@" </dev/null 8>&- 9>&- &
	child=$!
	set +m
	wait "$child" || rc=$?
	child=""
	return "$rc"
}
mine=0
start_failed() {
	local rc=$?
	trap - EXIT
	trap '' TERM INT
	sf_fail_open
	if [ -n "$child" ]; then
		cut_child "$child"
		# The one container that does not end with its command.
		quiet_fds "$DOCKER" rm -f rm-box-basemap >/dev/null 2>&1 || true
	fi
	# Never for a session file an earlier one left: this one may have refused because a build runs.
	if [ "$rc" != 0 ] && [ "$mine" = 1 ]; then
		note "stopping what was started"
		teardown
	fi
	sf_finish "$rc"
	exit "$rc"
}
start() {
	local hours=4 serve=1 asked="" name="" ip="" img v free out schemas bridge off
	while [ $# -gt 0 ]; do
		case "$1" in
			--hours) [[ "${2:-}" =~ ^([1-9]|1[0-2])$ ]] || die "--hours takes a whole number from 1 to 12"; hours=$2; shift 2 ;;
			--no-serve) serve=0; shift ;;
			-*) die "unknown option $1" ;;
			*) [ -z "$asked" ] || die "one RUN only"; asked=${1%/}; shift ;;
		esac
	done
	mkdir -p "$T"
	# Goes on when its window closes. Set before the log's tee starts, which must outlive the window
	# too, and a Ctrl-C, so that start_failed can still write.
	trap '' HUP INT
	sf_log_to "$T/box-test.log"
	trap - INT
	exec 9>>"$lock_file"
	if ! flock -n 9; then
		[ "$(field state)" = ready ] || die "another box-test.sh is starting or ending a session; look with: box-test.sh status"
		[ "$serve" = 0 ] || [ "$(field serve)" = 1 ] ||
			die "a session with no site is up (a simulation's). End it first: box-test.sh stop --no-power-off"
		note "a session is up already"
		status_
		return 0
	fi
	trap start_failed EXIT
	trap 'exit 143' TERM
	trap 'exit 130' INT
	sf_begin box-test $((serve == 1 ? 11 : 8))

	# Before the timer, since setting it would replace a build's own.
	sf_test "no build is running on this box, or waiting to be carried on"
	! held "$build_lock" || die "BUILD IN PROGRESS: box-rebuild.sh is running; nothing was changed. Follow it with tail -f ~/cloud-rebuild.log"
	! build_waits || die "BUILD IN PROGRESS: a run on this box has not finished (its @reboot line); nothing was changed. Carry it on, or give it up: crontab -l | grep -v '# rm-box-rebuild' | crontab -"
	sf_pass
	sf_test "the box powers itself off in $hours hours, whatever happens"
	off=$(($(date +%s) + hours * 3600))
	printf 'pid=%s\nstate=starting\noff=%s\nserve=%s\nstarted=%s\n' "$$" "$off" "$serve" "$(date +%s)" >"$session"
	mine=1
	# Not cut between the two: yield can only take back a power-off that is written down.
	trap '' TERM INT
	root_do shutdown -P "+$((hours * 60))" "RouteMaker box-test: the session's time is up" >/dev/null 2>&1 ||
		die "could not schedule the power-off; nothing was started"
	sed -n 's/^USEC=//p' "$scheduled" 2>/dev/null >"$T/power-off" || true
	trap 'exit 143' TERM
	trap 'exit 130' INT
	rm -f "$T/reclaimed" "$T/cut"
	# Reinstalled, so that the idle stop knows a session's lock.
	root_do bash "$here/box-idle-stop.sh" install >/dev/null 2>&1 || note "WARNING: could not install the idle stop (box-idle-stop.sh)"
	sf_pass
	sf_test "the box's run is finished and uploaded"
	url=$(box_run) || die "nothing on this box says whose map it holds ($data_root/.cloud-run); no run was built here"
	run=${url##*/}
	[[ "$url" =~ ^s3://[a-z0-9.-]+/[A-Za-z0-9._/-]+$ && "$run" =~ ^[a-z0-9][a-z0-9-]{0,62}$ ]] || die "$data_root/.cloud-run names no run"
	[ -z "$asked" ] || [ "$asked" = "$run" ] || [ "$asked" = "$url" ] ||
		die "the box holds the map of run $run, not of ${asked##*/}: a box keeps its newest run's database only"
	[ -e "$runs/$run/state/upload.done" ] || die "run $run is not uploaded yet, so its map is only here; nothing was changed"
	build=$(manifest build out) commit=$(manifest commit in) areas=$(manifest areas in)
	areas=${areas:-dc-baltimore}
	[[ "$build" =~ ^[0-9]{8}T[0-9]{6}Z(-[0-9]+)?$ ]] || die "$runs/$run/out/MANIFEST.txt names no build"
	set_field run "$run"; set_field url "$url"; set_field build "$build"; set_field commit "$commit"
	sf_pass
	sf_test "the box still has the run's code and images"
	[ "$("$GIT" -C "$build_dir" rev-parse HEAD 2>/dev/null)" = "$commit" ] || die "$build_dir is not on the run's commit"
	[ -s "$build_dir/compose.override.yaml" ] || die "$build_dir has no compose.override.yaml"
	for img in api pipeline; do
		quiet_fds "$DOCKER" image inspect "ghcr.io/macrophage87/routemaker-$img:$(env_value TAG)" >/dev/null 2>&1 ||
			die "the $img image is gone from the box"
	done
	sf_pass
	sf_test "the map's eight routing graphs are on the disk"
	for v in "${variants[@]}"; do
		[ -s "$data_root/tiles/$v/$build/tiles.tar" ] || die "$v has no graph of build $build"
		[ "$(basename "$(readlink "$data_root/tiles/$v/current")")" = "$build" ] || die "$v serves another build than $build"
	done
	sf_pass
	sf_test "at least $min_free_gb GB are free on the disk"
	free=$(free_bytes)
	[ "$free" -ge $((min_free_gb * 1073741824)) ] || die "$((free / 1073741824)) GB are free"
	sf_pass
	write_compose "" 127.0.0.1
	sf_test "the database is this run's"
	# What the build left running comes back with the box (the rebuild's worker); it goes first.
	compose rm -sf rebuild worker api caddy >/dev/null 2>&1 || true
	long compose up -d --wait --wait-timeout 300 postgis >/dev/null 2>&1 || die "the database did not start"
	[ "$(psql_ "SELECT count(DISTINCT build_id) || ' ' || max(build_id) FROM valhalla_upstream")" = "1 $build" ] ||
		die "the database does not serve build $build"
	schemas=$(psql_ "SELECT (to_regnamespace('live') IS NOT NULL)::int || ' ' || (to_regnamespace('staging') IS NOT NULL)::int || ' ' || (to_regnamespace('live_old') IS NOT NULL)::int")
	case "$schemas" in "0 1 "* | "1 0 "*) echo "$url" >"$T/renamed" ;; esac
	case "$schemas" in
		"0 1 "*) psql_ "ALTER SCHEMA staging RENAME TO live" >/dev/null ;;
		"1 0 "*) ;; # a session the power cut off
		*) die "expected the new map's schema as staging or as live, one of them (live staging live_old: $schemas)" ;;
	esac
	if [ "${schemas##* }" = 1 ]; then set_field old live_old; else set_field old ""; fi
	sf_pass
	sf_test "containers reach neither AWS's credentials nor anything else outside"
	# Docker's name for a network's bridge, when none is given: br- and 12 characters of its id.
	bridge=$(quiet_fds "$DOCKER" network inspect -f '{{.Id}}' "$(env_value COMPOSE_PROJECT_NAME)_default" 2>/dev/null) ||
		die "the stack has no network"
	bridge="br-${bridge:0:12}"
	fw_up "$bridge" || die "could not set the box's firewall"
	long bring_up api || die "the api did not start"
	# Tried for real: any answer, a refusal too, means it was reached.
	# shellcheck disable=SC2016 # python's
	out=$(compose exec -T api python3 -c 'import socket
for host, port in (("169.254.169.254", 80), ("1.1.1.1", 443)):
    try:
        socket.create_connection((host, port), 4).close()
        print("reached", host)
    except OSError:
        pass
print("tried")' </dev/null) || out=failed
	[ "$out" = tried ] || die "the firewall does not hold: ${out//$'\n'/, }"
	sf_pass
	if [ "$serve" = 1 ]; then
		sf_test "Tailscale is signed in, with HTTPS on"
		long ts_up 60 >/dev/null 2>&1 || die "Tailscale is not signed in on this box (or its key ran out): run box-test.sh setup"
		read -r name ip <<<"$(quiet_fds "$TAILSCALE" status --json | python3 -I -c 'import json, sys
s = json.load(sys.stdin)["Self"]
four = [a for a in s.get("TailscaleIPs") or [] if "." in a]
print(s.get("DNSName", "").rstrip(".") or "-", four[0] if four else "-")')" || true
		[[ "$name" =~ ^[a-z0-9-]+(\.[a-z0-9-]+)*\.ts\.net$ && "$ip" =~ ^100\.[0-9.]+$ ]] ||
			die "Tailscale gave this box no name and address (MagicDNS off?)"
		mkdir -p "$T/tls" "$T/caddy"
		# A certificate still good for longer than any session is kept.
		long root_do "$TAILSCALE" cert --min-validity 24h --cert-file "$T/tls/site.crt" --key-file "$T/tls/site.key" "$name" >"$T/cert.log" 2>&1 ||
			die "no certificate: $(tail -n1 "$T/cert.log" | sed "s/$name/<name>/g"). Is HTTPS on for the tailnet (docs/OPERATIONS.md, \"The test box\")?"
		sf_pass
		sf_test "the front end of the run's commit"
		long front_end "$commit" || die "it did not build (above)"
		{ rm -rf "$T/site" && cp -a "$T/front/$commit" "$T/site" && mark_page "$T/site/index.html" "$build" "$off"; } ||
			die "could not put the front end in place"
		grep -rqs 'routemaker-test-map' "$T/site/assets" ||
			note "this commit's app is older than the Test map chip, so the corner says Beta"
		sf_pass
		long base_map || note "WARNING: the base map could not be fetched. The map's own lines still show"
		long extras_in
		write_caddyfile "$build_dir/Caddyfile" "$T/Caddyfile" || die "the run's Caddyfile has no site line to add the certificate to"
		write_compose "$name" "$ip"
		sf_test "the site answers over HTTPS at its Tailscale name"
		long bring_up api routers photon || die "a service did not answer (above)"
		long compose up -d --no-deps caddy || die "the edge did not start"
		long site_answers "$name" "$ip" || die "no answer over HTTPS; the edge's log: $(compose logs --no-color --tail 3 caddy 2>&1 | tail -n1 | cut -c1-300)"
		sf_pass
		set_field missing "$(lacks)"
		set_field address "https://$name/"
	fi
	# The keeper has the lock from here (its fd 9), and this script lets go of it.
	quiet_keeper
	for ((n = 0; n < 100; n++)); do [ "$(field state)" != ready ] || break; sleep 0.1 9>&-; done
	[ "$(field state)" = ready ] || die "the session's keeper did not start"
	exec 9>&-
	trap - EXIT TERM INT
	status_
	sf_finish 0
}
quiet_keeper() {
	setsid nohup bash "$self" keeper </dev/null >>"$T/box-test.log" 2>&1 8>&- &
}
site_answers() { # NAME IP
	local n page
	for ((n = 0; n < 30; n++)); do
		if page=$(quiet_fds "$CURL" -sf --noproxy '*' -m 10 --resolve "$1:443:$2" "https://$1/" 2>/dev/null) &&
			[[ "$page" == *routemaker-test-map* ]] &&
			quiet_fds "$CURL" -sf --noproxy '*' -m 10 -o /dev/null --resolve "$1:443:$2" "https://$1/healthz" 2>/dev/null; then
			return 0
		fi
		quiet_fds sleep 1
	done
	return 1
}

# --- status ------------------------------------------------------------------------------
status_() { # three lines at most; test-box.sh reads them
	local at line
	if ! held "$lock_file"; then
		if held "$build_lock"; then
			echo "site: not up; a map build is running"
		elif build_waits; then
			echo "site: not up; a map build waits to be carried on"
		else
			echo "site: not up"
		fi
		return 0
	fi
	at=$(field address) line=$(field state)
	if [ "$line" != ready ]; then echo "site: ${line:-starting}"; else echo "site: ${at:-not up}"; fi
	[ -n "$(field off)" ] || return 0
	line="off by $(clock "$(field off)"), sooner if unused. Map: $(field run)"
	if sim_running; then line+=". Simulation $(sed -n 's/^name=//p' "$T/sim" 2>/dev/null || true) is running"; fi
	echo "$line"
	line=$(field missing)
	[ -z "$line" ] || echo "missing: $line"
}
sim_line() {
	local v
	v() { sed -n "s/^$1=//p" "$T/sim" | tail -n1; }
	if [ -z "$(v ended)" ] && sim_running; then
		echo "simulation: $(v name) running since $(clock "$(v began)")"
	elif [ -z "$(v ended)" ]; then
		echo "simulation: $(v name) was cut off with no result (began $(clock "$(v began)"))"
	else
		echo "simulation: $(v name) ended, exit $(v rc); sent: $(v sent)"
	fi
}

summary() {
	local out
	[ -e "$T/sim" ] || die "no simulation has left a summary"
	sim_line # first: test-box.sh waits for it to change
	! sim_running || return 0
	out=$(sed -n 's/^out=//p' "$T/sim")
	cat "${out:-/nonexistent}/SUMMARY.md" 2>/dev/null || die "it left no summary"
}

# --- sim ---------------------------------------------------------------------------------
sim() {
	local detach=0 name file needs session_up=1
	if [ "${1:-}" = --detach ]; then detach=1; shift; fi
	[ $# -ge 1 ] || die "usage: box-test.sh sim [--detach] NAME [ARG...]; there are: $(cd "$here/sims" && echo *.sh | sed 's/\.sh\>//g')"
	name=$1
	[[ "$name" =~ ^[a-z0-9][a-z0-9-]{0,39}$ ]] || die "a simulation's name is lowercase letters, digits and hyphens"
	file="$here/sims/$name.sh"
	[ -f "$file" ] || die "there is no simulation $name; there are: $(cd "$here/sims" && echo *.sh | sed 's/\.sh\>//g')"
	for a in "${@:2}"; do [[ "$a" =~ ^[A-Za-z0-9._,:=/+-]{1,200}$ ]] || die "an argument has a character that is not allowed"; done
	! sim_running || die "a simulation is running already: $(sim_line)"
	held "$lock_file" || session_up=0
	if [ "$session_up" = 0 ]; then
		# In a process of its own: its exit and its messages are its own.
		bash "$self" start --no-serve || exit $?
	fi
	[ "$(field state)" = ready ] || die "the session is starting or ending; try again in a minute"
	needs=$(sed -n 's/^# SIM-NEEDS: *//p' "$file" | head -n1)
	url=$(field url)
	if [ "$(field serve)" != 1 ] && [ -n "$needs" ]; then
		[[ " $needs " != *" photon "* ]] || { run=$(field run); extras_in; }
		note "starting what $name needs: $needs"
		# shellcheck disable=SC2086 # words
		bring_up $needs || die "what the simulation needs did not start"
	fi
	if [ "$detach" = 1 ]; then
		rm -f "$T/sim"
		setsid nohup bash "$self" run-sim "$@" </dev/null >>"$T/box-test.log" 2>&1 &
		for ((n = 0; n < 100; n++)); do [ ! -e "$T/sim" ] || break; sleep 0.1; done
		[ -e "$T/sim" ] || die "the simulation did not start; the log is $T/box-test.log"
		note "$name is running; follow it with: box-test.sh summary"
	else
		run_sim "$@"
	fi
}
# A TERM, then a KILL, to a simulation and all it started here (it leads its own process group).
# As root: a step of start may be one of sudo's.
# shellcheck disable=SC2329 # invoked by run_sim's trap
cut_child() {
	local n
	root_do kill -TERM -- "-$1" 2>/dev/null || return 0
	for ((n = 0; n < ${CLOUD_TEST_CUT_S:-30}; n++)); do
		root_do kill -0 -- "-$1" 2>/dev/null || return 0
		quiet_fds sleep 1
	done
	root_do kill -KILL -- "-$1" 2>/dev/null || true
}
run_sim() {
	local name=$1 stamp out rc=0 pid cpus mem dest sent=no old
	shift
	exec 8>>"$sim_lock"
	flock -n 8 || die "a simulation is running already"
	[ "$(field state)" = ready ] || die "the session is ending"
	run=$(field run) url=$(field url) old=$(field old)
	stamp=$(date -u +%Y%m%dT%H%M%SZ)
	out="$runs/$run/sims/$name-$stamp" dest="sims/$name-$stamp"
	mkdir -p "$out"
	rm -f "$T/cut"
	printf 'name=%s\npid=%s\nbegan=%s\nout=%s\n' "$name" "$$" "$(date +%s)" "$out" >"$T/sim"
	cpus=$(nproc)
	# With the site up, two cores are left to it (our default).
	if [ "$(field serve)" = 1 ] && [ "$cpus" -gt 4 ]; then cpus=$((cpus - 2)); fi
	# What is free now, less 4 GB for the database to grow into (our default).
	mem=$(awk '/^MemAvailable:/ { m = int($2 / 1024) - 4096; print (m > 1024 ? m : 1024) }' "${CLOUD_MEMINFO:-/proc/meminfo}")
	note "simulation $name on run $run, $cpus cores, $mem MiB; it writes to $out"
	SIM_SCHEMA=live SIM_OLD_SCHEMA=$old SIM_RUN=$run SIM_CPUS=$cpus SIM_MEM_MIB=$mem SIM_RUN_DIR="$runs/$run" \
		SIM_API_URL=http://api:8000 SIM_API_HOST=localhost \
		setsid bash "$here/sims/$name.sh" "$build_dir" "$data_root" "$out" "$@" </dev/null >"$out/log.txt" 2>&1 8>&- 9>&- &
	pid=$!
	trap 'cut_child "$pid"' TERM INT
	wait "$pid" || rc=$?
	# A signal ends the wait before the child has ended.
	while kill -0 "$pid" 2>/dev/null; do rc=0; wait "$pid" || rc=$?; done
	trap '' TERM
	if [ -e "$T/cut" ]; then
		{ echo "# $name: CUT OFF"; echo; echo "Stopped before its end: $(cat "$T/cut"). What is here is not the whole result."; echo; cat "$out/SUMMARY.md" 2>/dev/null; } >"$out/SUMMARY.part"
		mv "$out/SUMMARY.part" "$out/SUMMARY.md"
		[ "$rc" != 0 ] || rc=143
	elif [ ! -s "$out/SUMMARY.md" ]; then
		{ echo "# $name: no summary"; echo; echo "It ended with exit $rc and wrote no summary. The end of its log:"; echo; tail -n 20 "$out/log.txt" | sed 's/^/    /'; } >"$out/SUMMARY.md"
		[ "$rc" != 0 ] || rc=1
	fi
	printf 'simulation=%s\narguments=%s\nrun=%s\nbuild=%s\ncommit=%s\nended=%s\nexit=%s\n' "$name" "$*" "$run" \
		"$(field build)" "$(field commit)" "$(date -u +%Y%m%dT%H%M%SZ)" "$rc" >"$out/MANIFEST.txt"
	# shellcheck disable=SC2094 # left out by name
	(cd "$out" && find . -type f ! -name SHA256SUMS -printf '%P\0' | sort -z | xargs -0 sha256sum -- >SHA256SUMS)
	for ((n = 1; n <= 3; n++)); do
		if quiet_fds "$AWS" s3 cp "$out/" "$url/$dest/" --recursive --exclude SHA256SUMS --only-show-errors &&
			quiet_fds "$AWS" s3 cp "$out/SHA256SUMS" "$url/$dest/SHA256SUMS" --only-show-errors; then
			sent="$run/$dest"
			break
		fi
		quiet_fds sleep $((n * 5))
	done
	[ "$sent" != no ] || note "WARNING: could not send the result; it stays in $out"
	printf 'ended=%s\nrc=%s\nsent=%s\n' "$(date +%s)" "$rc" "$sent" >>"$T/sim"
	note "$name ended, exit $rc; sent: $sent"
	return "$rc"
}

# --- setup and boot ----------------------------------------------------------------------
last_line() {
	local rc=$?
	trap - EXIT
	sf_finish "$rc"
	exit "$rc"
}
setup() {
	local codename keyring=$root/usr/share/keyrings/tailscale-archive-keyring.gpg state
	mkdir -p "$T"
	sf_log_to "$T/box-test.log"
	sf_begin box-test 4
	trap last_line EXIT
	trap 'exit 129' HUP # else a closed window reads PASSED in the log
	! held "$build_lock" || die "BUILD IN PROGRESS: box-rebuild.sh is running; run setup when it is done"
	sf_test "Tailscale is installed, from its own package source"
	if ! command -v "$TAILSCALE" >/dev/null 2>&1; then
		codename=$(sed -n 's/^VERSION_CODENAME=//p' "$root/etc/os-release" | tr -d '"')
		[[ "$codename" =~ ^[a-z]+$ ]] || die "cannot read this Ubuntu's name in /etc/os-release"
		# The steps of https://tailscale.com/docs/install/ubuntu
		root_do mkdir -p "$root/usr/share/keyrings" "$root/etc/apt/sources.list.d"
		{ "$CURL" -fsSL "https://pkgs.tailscale.com/stable/ubuntu/$codename.noarmor.gpg" | root_do tee "$keyring" >/dev/null &&
			"$CURL" -fsSL "https://pkgs.tailscale.com/stable/ubuntu/$codename.tailscale-keyring.list" |
			root_do tee "$root/etc/apt/sources.list.d/tailscale.list" >/dev/null &&
			root_do apt-get update -qq && root_do env DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l apt-get install -y -qq tailscale; } ||
			die "Tailscale did not install"
	fi
	sf_pass
	sf_test "this box is signed in to your tailnet"
	echo "box-test: if a link shows below, open it on your phone and approve this box"
	ts_up 0 || die "the sign-in did not finish; run setup again for a new link"
	sf_pass
	sf_test "the tailnet gives certificates (HTTPS)"
	state=$("$TAILSCALE" status --json | python3 -I -c 'import json, sys
s = json.load(sys.stdin)
print("yes" if s.get("CertDomains") else "no")') || state=unknown
	held "$lock_file" || root_do "$TAILSCALE" down >/dev/null 2>&1 || true
	[ "$state" = yes ] || die "HTTPS is off. In Tailscale's admin console open DNS, turn on MagicDNS, then HTTPS Certificates, Enable HTTPS. Then run setup again"
	sf_pass
	sf_test "a box started by hand brings the site up by itself"
	root_do mkdir -p "$root/etc/systemd/system"
	# KillMode=process: the keeper outlives the unit's own script.
	root_do tee "$root/etc/systemd/system/routemaker-box-test.service" >/dev/null <<-EOU
		[Unit]
		Description=RouteMaker: the test site, when this box is started by hand
		Wants=network-online.target
		After=network-online.target docker.service tailscaled.service
		ConditionPathExists=$self

		[Service]
		Type=simple
		User=$(id -un)
		KillMode=process
		ExecStart=/bin/bash $self boot

		[Install]
		WantedBy=multi-user.target
	EOU
	{ root_do "$SYSTEMCTL" daemon-reload && root_do "$SYSTEMCTL" enable routemaker-box-test.service >/dev/null 2>&1; } ||
		die "could not enable the boot unit"
	sf_pass
}
boot() {
	local waited=0
	mkdir -p "$T"
	sf_log_to "$T/box-test.log"
	note "the box came up"
	if build_waits || held "$build_lock"; then note "a build is to be carried on; the test site stays down"; return 0; fi
	if [ -e "$T/reclaimed" ]; then
		rm -f "$T/reclaimed"
		note "AWS took the box back in the last session and has started it again; nobody asked for it, so it powers off"
		power_off
		return 0
	fi
	while [ "$waited" -lt "${CLOUD_TEST_GRACE_S:-180}" ]; do
		if "$PGREP" -f -- 'ssm-document-worker|ssm-session-worker' >/dev/null 2>&1; then
			note "someone is sending this box commands; the box is theirs"
			return 0
		fi
		if held "$lock_file"; then note "a session was started already"; return 0; fi
		sleep 5
		waited=$((waited + 5))
	done
	for ((n = 0; n < 60; n++)); do ! "$DOCKER" info >/dev/null 2>&1 || break; sleep 5; done
	start
}
yield_() {
	local check=0 name
	if [ "${1:-}" = --check ]; then check=1; shift; fi
	[ -d "$T" ] || return 0
	if sim_running; then
		name=$(sed -n 's/^name=//p' "$T/sim" 2>/dev/null) || true
		echo "box-test: the simulation ${name:-?} is running on this box, until $(clock "$(field off)") at the latest. Wait, or end it: box-test.sh stop --no-power-off" >&2
		return 1
	fi
	if [ "$check" = 1 ]; then
		! held "$lock_file" || echo "box-test: a test session is up; the build will end it"
		return 0
	fi
	if held "$lock_file" || [ -e "$session" ] || [ -e "$T/renamed" ]; then
		note "a build is starting: ending the test session, or what one left"
		take_over || { echo "box-test: the test session does not let go of the box" >&2; return 1; }
	fi
	# Also one that outlived its session: it would end the build.
	drop_timer
	clear_up && return 0
	# Only the same run (its --refire) reads this database again; another restores its own.
	if [ "$(cat "$T/renamed")" = "${1:-}" ]; then
		echo "box-test: the test session's database did not start, so this run's map could not be put back; look with: docker ps -a" >&2
		return 1
	fi
	rm -f "$T/renamed"
}
stop() {
	local power=1
	if [ "${1:-}" = --no-power-off ]; then power=0; shift; fi
	[ $# = 0 ] || die "usage: box-test.sh stop [--no-power-off]"
	mkdir -p "$T"
	sf_log_to "$T/box-test.log"
	sf_begin box-test 1
	trap last_line EXIT
	! held "$build_lock" || die "BUILD IN PROGRESS: box-rebuild.sh is running; it powers the box off itself"
	[ "$power" = 0 ] || ! build_waits ||
		die "BUILD IN PROGRESS: a run on this box waits to be carried on (its @reboot line), so the box is left on. To stop it all the same, use the EC2 console"
	sf_test "the session is over"
	cut_sim "the session was stopped by hand"
	take_over || die "the session's keeper does not let go; try again"
	clear_up || true # it says so
	sf_pass
	[ "$power" = 1 ] || note "the box stays up; its own power-off stays set"
	trap - EXIT
	sf_finish 0
	[ "$power" = 0 ] || power_off
}

run="" url="" build="" commit="" areas=""
action=${1:-}
[ $# = 0 ] || shift
case "$action" in
	setup) setup ;;
	start) start "$@" ;;
	sim) sim "$@" ;;
	run-sim) run_sim "$@" ;;
	keeper) keeper ;;
	boot) boot ;;
	yield) yield_ "$@" ;;
	status) status_ ;;
	summary) summary ;;
	stop) stop "$@" ;;
	live) live "$@" ;;
	-h | --help) sed -n '2,/^set -E/p' "$0" | sed '$d; s/^# \{0,1\}//' ;;
	*) die "usage: box-test.sh setup | start | sim | status | summary | stop | live (--help says more)" ;;
esac
