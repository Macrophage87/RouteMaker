#!/bin/sh
# The api service's default command. PLAN.md:64: "the API runs under gunicorn
# with a worker count set from the host's cores".
#
# A script rather than an exec-form CMD because the count is a function of the
# host, which is not known at build time. It is CMD and not ENTRYPOINT on
# purpose: compose overrides the command for the `worker` and `migrate`
# services with ["./manage.py", ...], and an ENTRYPOINT would swallow those
# arguments into gunicorn's argv instead of running them.
set -eu

# The worker count, when compose has not already set one. `compose.yaml` does
# set it - `WEB_CONCURRENCY: ${WEB_CONCURRENCY:-7}` on the api service, from
# `.env` - so this is the fallback for a container run by hand, and it is the
# fallback that has to be right, because it is the one nobody is looking at.
#
# It reads the cgroup cpu quota before it reads `nproc`, and that ordering is
# the whole of the fix. `nproc` reports the *host*: a compose `cpus:` limit is
# a cgroup quota and does not change it. On PLAN:293's 8-vCPU host the old
# `nproc * 2 + 1` was 17 sync gunicorn workers - 17 full Django processes -
# inside this service's 2 GB limit, which is an OOM kill rather than a
# throughput setting. PLAN.md:64 asks for a count "set from the host's cores",
# and the cgroup quota is that number for a service that is given a slice of
# the host rather than the whole of it.
#
# cgroup v2 only. /sys/fs/cgroup/cpu.max is "<quota> <period>" in
# microseconds, or "max <period>" when there is no limit at all - which is the
# honest case for falling through to nproc, since then the service really does
# have the machine. A v1 host, or a cgroup namespace that does not expose the
# file, falls through the same way.
# The path is a variable so the suite can point the function at a stub file.
# A build box is usually *not* under a cgroup v2 cpu quota, so without this the
# only branch a test can reach is the nproc fallback, and the arithmetic that
# this whole block exists for - the rounding, and the floor of one core - would
# never be run. Nothing sets it in production; the default is the real file.
CGROUP_CPU_MAX_FILE=${CGROUP_CPU_MAX_FILE:-/sys/fs/cgroup/cpu.max}

cgroup_cpus() {
    [ -r "$CGROUP_CPU_MAX_FILE" ] || return 1
    read -r quota period < "$CGROUP_CPU_MAX_FILE" || return 1
    case "$quota" in
        ''|*[!0-9]*) return 1 ;;
    esac
    case "$period" in
        ''|*[!0-9]*|0) return 1 ;;
    esac
    # Rounded up, so a fractional limit is worth one core rather than none.
    cpus=$(( (quota + period - 1) / period ))
    [ "$cpus" -ge 1 ] || cpus=1
    echo "$cpus"
}

if [ -z "${WEB_CONCURRENCY:-}" ]; then
    if cores=$(cgroup_cpus); then
        :
    else
        cores=$(nproc)
    fi
    WEB_CONCURRENCY=$(( cores * 2 + 1 ))
    export WEB_CONCURRENCY
fi

# Sync workers, which is the right class here and not a default left alone:
# PLAN.md:64 - "Views are synchronous, since the request path is a single
# routing call plus database queries".
#
# The access-log format is set rather than defaulted, and what it leaves out is
# the point. gunicorn's default is
#
#     %(h)s %(l)s %(u)s %(t)s "%(r)s" %(s)s %(b)s "%(f)s" "%(a)s"
#
# and two of those fields carry a Discord id into the container log - which
# compose's json-file driver keeps on disk under /var/lib/docker/containers,
# and which is read by whoever can read the host rather than by whoever the
# admin lets in.
#
#   %(r)s is the request line, "GET /internal-8f3a/core/user/?q=1234... HTTP/1.1".
#         The admin's user and instance-admin listings search by Discord id, so
#         every such search writes the id it searched for.
#   %(f)s is the Referer, and settings.SECURE_REFERRER_POLICY is "same-origin",
#         so the browser sends the full previous URL - query string included -
#         on every link followed away from that search.
#
# %(U)s is the path with no query string, which is the substitution that fixes
# it, and %(m)s the method: together they are the half of %(r)s worth keeping.
# %(h)s is dropped as well, for a different reason - behind Caddy it is the
# proxy's address on the compose network, the same value on every line.
# Duration (%(D)s, microseconds) is in because a slow request is the thing
# these logs are actually read for.
#
# The path itself can say too much as well: a live ride's or a shared route's
# link id, an assistant's GPX token, and the z/x/y of every map tile, which
# follows the rider's map to a few blocks. config.access_log.Logger writes each
# of those as its route's shape (/api/rides/:id/here, /tiles/stress/:zxy), so
# the method, status and timing of every request stay in the log.
#
# Workers are recycled. A sync worker keeps the memory a large plan grew it to,
# and without a recycle the beta's six workers sat at 170 to 542 MB each and its
# 2 GiB api was OOM-killed many times a day (2026-12-21 to 12-23). The config
# module (src/config/gunicorn_conf.py) retires a worker after a request that left
# it over GUNICORN_RECYCLE_RSS_MB resident (300: our default, unmeasured), unless
# a later look for a calmer route runs in it. --max-requests (plus up to the
# jitter, so they do not all restart at once) is the backstop: 200 and 50, our
# default, unmeasured. A worker restarts only between requests, so no request is
# cut off. The flags below override the config module's settings.
exec gunicorn config.wsgi:application \
    --config python:config.gunicorn_conf \
    --bind "${GUNICORN_BIND:-0.0.0.0:8000}" \
    --workers "${WEB_CONCURRENCY}" \
    --timeout "${GUNICORN_TIMEOUT:-100}" \
    --graceful-timeout "${GUNICORN_GRACEFUL_TIMEOUT:-30}" \
    --max-requests "${GUNICORN_MAX_REQUESTS:-200}" \
    --max-requests-jitter "${GUNICORN_MAX_REQUESTS_JITTER:-50}" \
    --access-logfile - \
    --logger-class config.access_log.Logger \
    --access-logformat '%(t)s "%(m)s %(U)s" %(s)s %(b)s %(D)s "%(a)s"' \
    --error-logfile - \
    --capture-output
