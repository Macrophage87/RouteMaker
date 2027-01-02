#!/bin/sh
# docker compose for the beta: always the base file plus the overlay, always this
# checkout's .env, and refusing the commands that would start the wrong things.
#
#   scripts/beta/beta-compose.sh <compose arguments>
#   scripts/beta/beta-compose.sh up -d postgis
#   scripts/beta/beta-compose.sh up -d api worker photon valhalla-standard ...
#
# What it refuses, because each one has bitten or would bite:
#   * caddy, rebuild, renderer or bot (or the not-in-beta profile) named ANYWHERE after the
#     subcommand, under EVERY subcommand: up, run, create, start, restart, pull, build, exec,
#     logs, and the rest. Compose enables a service's profile when the service is named
#     explicitly, so `run --rm rebuild` would otherwise start the parked rebuild. The word
#     is refused even as an option value or a command argument (`exec api echo bot` too):
#     the check does not depend on parsing compose's options right.
#   * `up` or `create` with no service named (a bare `up -d` starts everything the overlay
#     did not park, and the next person to add a service would be starting it by accident).
#     Option values are skipped properly, so `up -d --pull never` is a bare up, not an up
#     of a service called "never".
#   * -p/--project-name (the project is COMPOSE_PROJECT_NAME in .env), -f/--file,
#     --env-file, --project-directory and its hidden alias --workdir (the wrapper decides those);
#   * clustered short options after the subcommand (-dt 5, -fsv, -tv): write them separately;
#   * any --profile but `offroad` and `longtrips` (so not `--profile '*'` and not not-in-beta);
#   * COMPOSE_PROFILES, COMPOSE_FILE, COMPOSE_PROJECT_NAME, COMPOSE_PATH_SEPARATOR or
#     COMPOSE_ENV_FILES in the environment, and COMPOSE_PROFILES or COMPOSE_FILE in .env:
#     each would change the project, the files or the profiles behind the wrapper's back;
#   * RESTART_POLICY (other than unset, empty or unless-stopped) or a non-empty DJANGO_DEBUG,
#     in the environment or in .env;
#   * starting `longtrips` (the very long trips' planner) without the routers' shared limit: there is
#     no memory for it otherwise (compose.beta.yaml's header);
#   * --scale (a second copy of a service doubles its memory cap), and `run -p/--publish`
#     (it would publish a port on every interface, not 127.0.0.1);
#   * `down` or `rm` with -v/--volumes, and `down --rmi` (nothing durable is in a volume
#     here, but the habit is the danger);
#   * running without .env or without COMPOSE_PROJECT_NAME in it (a missing project name
#     makes compose use the directory name, which can be another project's).
# Everything else (ps, logs, exec, run, build, pull, stop, restart, config, down) passes
# through. As a backstop, compose.beta.yaml also caps caddy and rebuild tiny.
#
# The routers' shared limit: compose.beta.routers.yaml (larger router caps inside one 5 GiB limit) is
# added only while router-limit.sh beside this script finds that limit in force on this host. Any
# other answer, or no answer, is compose.beta.yaml alone: each router on its own smaller cap. `up`
# and `create` say so when the limit was set up and is not in force.
#
# Compose itself runs under `env -i` with PATH, HOME, DOCKER_HOST and DOCKER_CONFIG only: the
# same four variables scripts/check_beta_compose.py --env-file renders with, so what the gate
# checked is what `up` gets. A shell variable beats .env in compose's substitution, so without
# this a stray DATA_ROOT, TAG or BETA_WEB_CONCURRENCY in the operator's shell would bind other
# directories, run another image or undo the memory budget, and the gate could not see it.
# (Chosen over refusing each shell variable that is also a key in .env: that would still let
# through the variables compose files default with ${VAR:-...} and .env does not set, such as
# RESTART_POLICY, BETA_API_PORT or BETA_WEB_CONCURRENCY. The refusals above stay, so a variable
# somebody set on purpose is reported rather than silently ignored.) A docker context chosen
# with `docker context use` still applies (it lives in DOCKER_CONFIG / HOME); DOCKER_CONTEXT,
# DOCKER_TLS_VERIFY and DOCKER_CERT_PATH in the environment are refused (above), not dropped.
#
# One shared store for the routers' graphs: compose.beta.shared-graphs.yaml is added only with
# BETA_SHARED_GRAPHS=1 in .env (docs/OPERATIONS.md, "One shared store for the routing graphs").
# Without it, `up`, `create`, `start`, `restart` and `run` refuse a router whose map has no tiles.tar,
# only the store: it would run and find no road.
#
# BETA_ENV_FILE names the env file [<repo>/.env]; DOCKER is the docker binary [docker]
# (tests point it at a stub).
set -eu

die() { echo "beta-compose: $*" >&2; exit 2; }

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
cd "$repo"

# Compose runs under env -i (the end of this file), which would drop these silently: the wrapper
# would talk to the local engine while bare `docker` commands followed the context or TLS settings.
for var in DOCKER_CONTEXT DOCKER_TLS_VERIFY DOCKER_CERT_PATH; do
	if printenv "$var" >/dev/null 2>&1; then
		die "$var is set in the environment; unset it (the beta uses the local Docker engine, and compose runs with only PATH, HOME, DOCKER_HOST and DOCKER_CONFIG)"
	fi
done
for var in COMPOSE_PROFILES COMPOSE_FILE COMPOSE_PROJECT_NAME COMPOSE_PATH_SEPARATOR COMPOSE_ENV_FILES; do
	if printenv "$var" >/dev/null 2>&1; then
		die "$var is set in the environment; unset it (.env and this wrapper decide the project, files and profiles)"
	fi
done

# RESTART_POLICY=no is the Docker Desktop home machine's setting (compose.yaml, x-restart); on
# this server it would stop every container coming back after an OOM kill or a reboot. Empty is
# allowed: compose's ${RESTART_POLICY:-unless-stopped} treats it as unset. DJANGO_DEBUG must stay
# off on a public site. Compose runs under env -i (the end of this file), so neither could reach
# it from the shell anyway; they are refused so that whoever set one learns it does nothing.
if [ -n "${RESTART_POLICY:-}" ] && [ "$RESTART_POLICY" != unless-stopped ]; then
	die "RESTART_POLICY is set to '$RESTART_POLICY' in the environment; unset it (the beta restarts unless-stopped)"
fi
if [ -n "${DJANGO_DEBUG:-}" ]; then
	die "DJANGO_DEBUG is set in the environment; unset it (debug stays off on the beta)"
fi

env_file=${BETA_ENV_FILE:-$repo/.env}
[ -r "$env_file" ] || die "no readable $env_file (scripts/beta/make-env.sh creates it)"
grep -q '^COMPOSE_PROJECT_NAME=.' "$env_file" || die "COMPOSE_PROJECT_NAME is not set in $env_file"
# [^A-Za-z#]* also catches a byte-order mark or other junk before the name, and [=:] compose's
# `KEY: value` form, both of which compose's dotenv reader accepts.
if LC_ALL=C grep -Eq '^[^A-Za-z#]*(export[[:space:]]+)?COMPOSE_(PROFILES|FILE)[[:space:]]*[=:]' "$env_file"; then
	die "$env_file sets COMPOSE_PROFILES or COMPOSE_FILE; remove that line"
fi
if LC_ALL=C grep -Eq '^[^A-Za-z#]*(export[[:space:]]+)?COMPOSE_[A-Z_]+[[:space:]]*:' "$env_file"; then
	die "$env_file has a COMPOSE_... line in the KEY: value form; write it as KEY=value (or remove it)"
fi
# The value of every KEY line in .env (either form, any prefix junk), the separator and the
# blanks around the value removed. Only compared here, never printed.
env_values() {
	LC_ALL=C sed -n -E "s/^[^A-Za-z#]*(export[[:space:]]+)?$1[[:space:]]*[=:][[:space:]]*//p" "$env_file" |
		tr -d '\r' | sed -E 's/[[:space:]]+$//'
}
# RESTART_POLICY: empty or unless-stopped (quoted or not), nothing else; a value with a trailing
# comment is refused too, which errs closed. DJANGO_DEBUG: empty only (even 0 is refused: it has
# no business in the beta's .env). The checker's --env-file gate refuses the same lines.
for value in $(env_values RESTART_POLICY | sed 's/^$/(empty)/'); do
	case "$value" in
		'(empty)' | unless-stopped | '"unless-stopped"' | "'unless-stopped'" | '""' | "''") ;;
		*) die "$env_file sets RESTART_POLICY to something other than unless-stopped; remove that line (the beta restarts unless-stopped)" ;;
	esac
done
for value in $(env_values DJANGO_DEBUG | sed 's/^$/(empty)/'); do
	case "$value" in
		'(empty)' | '""' | "''") ;;
		*) die "$env_file sets DJANGO_DEBUG; remove that line (debug stays off on the beta)" ;;
	esac
done
[ -r compose.yaml ] && [ -r compose.beta.yaml ] || die "compose.yaml and compose.beta.yaml must both be in $repo"

parked="caddy rebuild renderer bot not-in-beta"
is_parked() {
	for p in $parked; do
		[ "$1" != "$p" ] || return 0
	done
	return 1
}
check_profile() {
	case "$1" in
		offroad | longtrips) ;;
		not-in-beta) die "the not-in-beta profile parks caddy and rebuild; they do not run on the beta" ;;
		*) die "--profile '$1' is refused; the beta's profiles are offroad and longtrips" ;;
	esac
}

sub=""; expect=""; names=""; dashdash=0
for arg in "$@"; do
	if [ -z "$sub" ]; then
		# --- global options, before the subcommand ---
		if [ -n "$expect" ]; then
			[ "$expect" != --profile ] || check_profile "$arg"
			expect=""
			continue
		fi
		case "$arg" in
			-p | -p?* | --project-name | --project-name=*) die "$arg is refused: the project name is COMPOSE_PROJECT_NAME in .env" ;;
			-f | -f?* | --file | --file=*) die "$arg is refused: the wrapper always uses compose.yaml and compose.beta.yaml" ;;
			--env-file | --env-file=*) die "$arg is refused: name the file with BETA_ENV_FILE" ;;
			--project-directory | --project-directory=* | --workdir | --workdir=*) die "$arg is refused: the wrapper runs in its own checkout" ;;
			--profile) expect=--profile ;;
			--profile=*) check_profile "${arg#--profile=}" ;;
			--ansi | --parallel | --progress) expect=$arg ;;
			-*) ;;
			*) sub=$arg ;;
		esac
		continue
	fi
	# --- after the subcommand: a parked name is refused wherever it appears ---
	for word in "$arg" "${arg%%=*}" "${arg#*=}"; do
		if is_parked "$word"; then
			die "$word is not part of the beta stack (refused under every subcommand, here '$sub')"
		fi
	done
	if [ -n "$expect" ]; then
		expect=""
		continue
	fi
	if [ "$dashdash" = 1 ]; then
		names="$names $arg"
		continue
	fi
	# For run and exec, everything after the service is the container's command, not compose's
	# options (`exec api ls -la` is fine); the parked-name check above still applies to it.
	case "$sub" in
		run | exec)
			if [ -n "$names" ]; then
				names="$names $arg"
				continue
			fi
			;;
	esac
	# A cluster of short options (-dt 5, -fsv, -tv) would hide a value-taking or refused flag from
	# the parsing below, so it is refused: write the options separately.
	case "$arg" in
		--*) ;;
		-??*) die "combined short options ('$arg') are refused; write them separately, such as -d -t 5" ;;
	esac
	case "$arg" in
		--) dashdash=1 ;;
		--scale | --scale=*) die "--scale is refused: a second copy of a service doubles its memory cap" ;;
		-p | -p?* | --publish | --publish=*)
			[ "$sub" != run ] || die "run $arg is refused: it would publish on every interface, not 127.0.0.1"
			case "$arg" in -p | --publish) expect=$arg ;; esac
			;;
		-v | --volumes | --volumes=*)
			case "$sub" in
				down | rm) die "$sub $arg is refused here" ;;
				run) [ "$arg" != -v ] || expect=$arg ;;
			esac
			;;
		--rmi | --rmi=*) [ "$sub" != down ] || die "down $arg is refused here"; [ "$arg" != --rmi ] || expect=$arg ;;
		--volume) expect=$arg ;;
		# options that take a value as the next word, across compose's subcommands
		--pull | --wait-timeout | -t | --timeout | --exit-code-from | --attach | --no-attach | \
			-e | --env | -u | --user | -w | --workdir | --entrypoint | --name | -l | --label | \
			--index | --tail | --since | --until | --format | --status | --filter | --cap-add | \
			--cap-drop | --build-arg | --ssh | --builder | --signal | -s | -m | --memory | --progress | \
			--hash | --output | -o)
			expect=$arg
			;;
		-*) ;;
		*) names="$names $arg" ;;
	esac
done
[ -n "$sub" ] || die "no compose command given"

# The routers' graphs from one shared store (the header). The last such line counts, as in compose.
shared_graphs=$(env_values BETA_SHARED_GRAPHS | tail -n 1)
packed_only() { # router: whether the graph it is to serve is only in the shared store
	dir="$data_root/tiles/${1#valhalla-}/current"
	[ -L "$dir" ] && [ ! -e "$dir/tiles.tar" ] && [ -e "$data_root/tiles/shared/$(basename "$(readlink "$dir")")/${1#valhalla-}.map" ]
}
case "$shared_graphs:$sub" in
	1:*) ;;
	*:up | *:create | *:start | *:restart | *:run)
		data_root=$(env_values DATA_ROOT | tail -n 1 | sed "s/^['\"]//; s/['\"]\$//")
		for router in ${names:-standard no-trail ebike weekend offroad mtb paved paved-weekend}; do
			[ -n "$names" ] || router="valhalla-$router"
			case "$router" in valhalla-*) ;; *) continue ;; esac
			! packed_only "$router" ||
				die "$router's map is packed in the shared store and has no tiles.tar, and $env_file does not set BETA_SHARED_GRAPHS=1: it would find no road. Set it, or make the files again first (scripts/pack_graphs.py unpack; docs/OPERATIONS.md, \"A map shipped packed\")"
		done
		;;
esac
case "$shared_graphs" in
	1) set -- -f compose.beta.shared-graphs.yaml "$@" ;;
	'' | 0) ;;
	*) die "$env_file sets BETA_SHARED_GRAPHS to something other than 1 or 0" ;;
esac

case "$sub" in
	up | create)
		[ -n "$names" ] || die "name the services to start; a bare '$sub' is refused (see docs/BETA-RUNBOOK.md for the order)"
		;;
esac

# One memory limit for the routers together, only where it is really enforced (the header).
limit=""
if [ -r compose.beta.routers.yaml ] && limit=$("$here/router-limit.sh" check 2>/dev/null); then
	set -- -f compose.beta.routers.yaml --env-file "$env_file" "$@"
else
	case "$sub:$limit" in
		*:*"not set up"*) ;; # the usual host: nothing to say
		up:?* | create:?*) echo "beta-compose: $limit; each router gets its own smaller cap" >&2 ;;
	esac
	case "$sub: $names " in
		up:*" longtrips "* | create:*" longtrips "* | start:*" longtrips "* | restart:*" longtrips "* | run:*" longtrips "*)
			die "longtrips needs the routers' shared memory limit, and it is not in force: scripts/beta/router-limit.sh check (docs/BETA-RUNBOOK.md, \"Very long trips\")" ;;
	esac
	set -- --env-file "$env_file" "$@"
fi
# A clean environment for compose (see the header): only these four variables, the ones the
# checker's gate renders with.
set -- "${DOCKER:-docker}" compose -f compose.yaml -f compose.beta.yaml "$@"
[ -z "${DOCKER_CONFIG+set}" ] || set -- "DOCKER_CONFIG=$DOCKER_CONFIG" "$@"
[ -z "${DOCKER_HOST+set}" ] || set -- "DOCKER_HOST=$DOCKER_HOST" "$@"
exec env -i "PATH=$PATH" "HOME=${HOME:-/}" "$@"
