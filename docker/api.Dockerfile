# The api, worker and migrate services (compose.yaml: routemaker/api:${TAG}).
#
# Python 3.11 because pyproject.toml says `requires-python = ">=3.11"` and the
# repository's .venv runs 3.11.15 - that is the interpreter the suite is green
# on, so it is the interpreter the image runs.
#
# Debian because GeoDjango needs GDAL, GEOS and PROJ as shared libraries and
# Debian carries all three, and because pg_dump 16 has to come from the
# PostgreSQL project's apt repository to match postgis/postgis:16-3.4.
#
# Built for every release since v0.8: on the beta by the release agent
# (scripts/beta/auto-release.sh) and at home by `docker compose build api`. Its
# direct Python dependencies are pinned (docker/requirements.txt); the transitive
# ones are still resolved by pip at build time.

ARG PYTHON_VERSION=3.11
ARG DEBIAN_SUITE=bookworm
# The base image by digest as well as tag, so a rebuild of the same release gets the same
# base (review sec-infra-6). Its tag must agree with PYTHON_VERSION and DEBIAN_SUITE
# (tests/test_images.py). To move it: `docker pull python:3.11-slim-bookworm`, then
# `docker image inspect -f '{{index .RepoDigests 0}}' python:3.11-slim-bookworm`.
ARG PYTHON_IMAGE=python:3.11-slim-bookworm@sha256:94a8fee35252d06ab75856f15f12c7bae67b10e8a6da93c7fded82b2610926cd
# Major 16, to match the server in compose.yaml (postgis/postgis:16-3.4).
# pg_dump refuses an archive from a server newer than itself, and the nightly
# backup's `pg_restore --list` readback would be the thing that discovered a
# mismatch, at 07:00 UTC, in the one job whose whole purpose is to be trusted.
ARG PG_MAJOR=16


# --- wheels -------------------------------------------------------------------
# Everything that might compile happens here and nothing from this stage but the
# wheel directory reaches the runtime image, so a C toolchain is never shipped.
FROM ${PYTHON_IMAGE} AS wheels

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends build-essential; \
    rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY docker/requirements.txt docker/requirements-api.txt ./
RUN pip wheel --wheel-dir /wheels -r requirements-api.txt


# --- runtime ------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS runtime

ARG DEBIAN_SUITE
ARG PG_MAJOR

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

# gdal-bin rather than a version-numbered libgdal: the package name carries the
# ABI number (libgdal32 on bookworm, libgdal34 on noble) and would have to be
# revised with the base image, while gdal-bin is stable and pulls whichever
# libgdal the suite ships - along with libgeos_c and libproj, which GeoDjango
# needs and nothing else here would drag in. settings.py sets neither
# GDAL_LIBRARY_PATH nor GEOS_LIBRARY_PATH, so GeoDjango resolves both through
# ctypes.util.find_library, which reads ldconfig's cache; the RUN below asserts
# that resolution at build time rather than leaving it to the first request.
#
# libpq5 is for pg_dump and pg_restore. Django does not need it: Django uses
# psycopg 3 where it imports, and the psycopg-binary wheel (as psycopg2-binary's)
# carries its own libpq. age encrypts the nightly dump
# to the owner's public key (config.procrastinate.perform_backup), which
# refuses to dump at all without it.
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates curl gnupg; \
    install -d /usr/share/postgresql-common/pgdg; \
    curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc \
        -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc; \
    echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt ${DEBIAN_SUITE}-pgdg main" \
        > /etc/apt/sources.list.d/pgdg.list; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
        "postgresql-client-${PG_MAJOR}" \
        age \
        gdal-bin \
        libpq5; \
    apt-get purge -y --auto-remove gnupg; \
    rm -rf /var/lib/apt/lists/*

# Two build-time assertions, because the failures they catch are otherwise
# discovered by a request. A missing libgdal or libgeos_c is an ImportError from
# django.contrib.gis at the first import; a pg_dump of the wrong major is a
# nightly backup that fails against the 16 server months later.
RUN set -eux; \
    python -c "import ctypes.util as u, sys; m = [n for n in ('gdal', 'geos_c') if not u.find_library(n)]; sys.exit('GeoDjango cannot resolve: ' + ', '.join(m) if m else 0)"; \
    pg_dump --version | grep -Eq "[[:space:]]${PG_MAJOR}\."; \
    pg_restore --version | grep -Eq "[[:space:]]${PG_MAJOR}\."; \
    age --version

COPY --from=wheels /wheels /wheels
COPY docker/requirements.txt docker/requirements-api.txt /tmp/
RUN set -eux; \
    pip install --no-index --find-links=/wheels -r /tmp/requirements-api.txt; \
    rm -rf /wheels /tmp/requirements.txt /tmp/requirements-api.txt

# A fixed uid, not a name: ${DATA_ROOT}/backups is a host bind mount and the
# nightly dump writes into it, so the host directory has to be owned by this
# number. docs/DEPLOYMENT.md says so in the one place an operator will look.
RUN set -eux; \
    groupadd --system --gid 10001 routemaker; \
    useradd --system --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin routemaker

# /app, because compose runs ["./manage.py", ...] for the worker and migrate
# services: the command is relative to WORKDIR, and manage.py has to be there
# and executable for execve to find it.
WORKDIR /app

# The source stays laid out as it is in the repository and goes on PYTHONPATH
# rather than into site-packages. That is deliberate and it is not a shortcut:
# settings.py computes `BASE_DIR = Path(__file__).resolve().parents[2]`, so a
# `config` package installed at .../site-packages/config/settings.py would put
# BASE_DIR at .../python3.11, and DATA_ROOT's default and VALHALLA_CONFIG_DIR
# would both resolve under the interpreter's library directory. The layout is
# part of the settings contract.
COPY --chown=root:root manage.py ./manage.py
COPY --chown=root:root src ./src
# A data folder the api reads at request time that is not under src/: the
# National Zoo's outline and access spur (src/routemaker/zoo.py), read by every
# plan() to move a point inside the Zoo to its bike racks. Without it every
# /api/route fails with FileNotFoundError (REBUILD-BUNDLE correctness review 1).
# tests/test_images.py holds every request-time file to this image's COPY set.
COPY --chown=root:root fixtures/zoo ./fixtures/zoo
# DC's circle parks (src/routemaker/circleparks.py), read by every plan() to keep a
# trip point inside a circle off the road tunnel beneath it.
COPY --chown=root:root fixtures/circle_parks ./fixtures/circle_parks
# The Capitol grounds' and the Mall's outlines (routemaker.capitolgrounds via cbd.AOC_FILE,
# routemaker.mallgrounds), read by every bike plan to time a park walk shared with people on
# foot (routemaker.walk_shared, route-fitness review 2026-12-10). cbd's other files come along.
COPY --chown=root:root fixtures/cbd ./fixtures/cbd
COPY --chown=root:root fixtures/mall_grounds ./fixtures/mall_grounds
# The lean rater brief the re-rate agent gives Claude (core.rerate_agent), on the worker.
COPY --chown=root:root docs/stress/briefs/RATER-BRIEF-LEAN.md ./docs/stress/briefs/RATER-BRIEF-LEAN.md
# The junction brief and its regional notes the junction batch job gives Claude
# (core.junction_batch), on the worker.
COPY --chown=root:root docs/stress/briefs/JUNCTION-BRIEF-LEAN.md ./docs/stress/briefs/JUNCTION-BRIEF-LEAN.md
COPY --chown=root:root docs/stress/briefs/regions ./docs/stress/briefs/regions
# The rater runs' facts files (pipeline.rated_facts), read by the nightly check of pinned roads'
# facts against the live map (core.rated_facts_live), on the worker.
COPY --chown=root:root fixtures/rated-facts ./fixtures/rated-facts
# The trained rating model for streets, which orders the re-rate agent's queue
# (`routemaker.street_model`).
COPY --chown=root:root scripts/rating_model/features.py ./scripts/rating_model/features.py
COPY --chown=root:root scripts/rating_model/models/streets.json.xz ./scripts/rating_model/models/streets.json.xz
# The survey spot list (core.survey_spots), read by /api/survey/* at request time.
COPY --chown=root:root fixtures/survey ./fixtures/survey
# The Climbs layer's file, which the hill seek reads at request time
# (src/core/hillseek.py, FOLLOWUP-HILL-SEEK). Without it Mountain Goat's climb
# search compares the router's own alternatives only, as before, and says so.
COPY --chown=root:root frontend/src/climb-data/climbs.json frontend/src/climb-data/event-climbs.json ./frontend/src/climb-data/
# The Intervals layer's file, which /api/intervals-near reads (src/core/intervals_near.py).
COPY --chown=root:root frontend/src/interval-data/intervals.json ./frontend/src/interval-data/intervals.json
# The site's own MCP connector (src/core/connector.py, v0.10.0) runs the assistant's module from
# mcp/, as a rider's own computer does, with the Metro stations it measures routes against.
COPY --chown=root:root mcp/routemaker_mcp.py ./mcp/routemaker_mcp.py
# The route view the connector shows in an assistant app that can (mcp/routemaker_mcp.py VIEW_URI).
COPY --chown=root:root mcp/route_view.html ./mcp/route_view.html
# The studies the advocacy tool `studies` answers from (mcp/routemaker_mcp.py STUDIES_FILE).
COPY --chown=root:root mcp/studies.json ./mcp/studies.json
COPY --chown=root:root frontend/src/rail-data/metro-stations.geojson ./frontend/src/rail-data/metro-stations.geojson
# And the stations' entrances and elevators beside it, so a route to or through a station goes to
# its bike entrance as the map's does, not to the platform point (issue #39; mcp/routemaker_mcp.py
# station_entrances). Without them the connector routes to the station points, as before.
COPY --chown=root:root frontend/src/rail-data/metro-entrances.geojson ./frontend/src/rail-data/metro-entrances.geojson
COPY --chown=root:root frontend/src/rail-data/metro-osm-elevators.geojson ./frontend/src/rail-data/metro-osm-elevators.geojson
# The transit timetables' refresh, on the worker (src/core/transit_refresh.py), runs these three as
# their own processes; the build reads the Metro stations above.
COPY --chown=root:root scripts/fetch_transit_gtfs.py scripts/build_transit_schedule.py scripts/merge_transit_schedule.py ./scripts/
# Reach (src/core/reach.py, Stephen 2026-11-04) counts the places inside each ring: bike racks,
# places to eat and places to see, the files the page's own layers read (and the Metro stations above).
COPY --chown=root:root frontend/src/amenity-data/bike-parking.json ./frontend/src/amenity-data/bike-parking.json
COPY --chown=root:root frontend/src/amenity-data/food.json ./frontend/src/amenity-data/food.json
COPY --chown=root:root frontend/src/amenity-data/places.json ./frontend/src/amenity-data/places.json
# The campsites near a very long trip's towns (mcp/routemaker_mcp.py campsites_near).
COPY --chown=root:root frontend/src/amenity-data/campsites.json ./frontend/src/amenity-data/campsites.json
# Which ferries are seasonal, and when they run (src/core/ferries.py).
COPY --chown=root:root frontend/src/amenity-data/ferries.json ./frontend/src/amenity-data/ferries.json
# The kinds of place a search can ask for, and the map's own restrooms, water and repair stands, which
# Photon mostly lacks (src/core/place_kinds.py).
COPY --chown=root:root frontend/src/lib/place-kinds.json ./frontend/src/lib/place-kinds.json
COPY --chown=root:root frontend/src/amenity-data/water-restrooms.json ./frontend/src/amenity-data/water-restrooms.json
# The trail mile lines a park closure given by milepost is placed on (routemaker.park_alerts).
COPY --chown=root:root frontend/src/amenity-data/trail-miles.json ./frontend/src/amenity-data/trail-miles.json
# The closed sites and their gates: a trip point inside one goes to its gate (routemaker.restricted_sites).
COPY --chown=root:root frontend/src/restricted-data/restricted-sites.json ./frontend/src/restricted-data/restricted-sites.json
ENV PYTHONPATH=/app/src

# Read-only to the process that runs it: nothing in the application writes to
# its own source tree, and the one directory it does write (the backups bind
# mount) is owned by this uid on the host.
USER 10001:10001

# gunicorn's default bind. Caddy is the only service that publishes a port; this
# is reachable on the compose network alone.
EXPOSE 8000

# No secrets are baked in. KEY_ENCRYPTION_KEY, DJANGO_SECRET_KEY,
# DISCORD_CLIENT_SECRET and PGPASSWORD arrive from the environment at runtime,
# scoped per service by compose.yaml - which is also why there is no build-time
# `manage.py collectstatic` here: settings.py raises ImproperlyConfigured
# without KEY_ENCRYPTION_KEY, so any build-time management command would need
# the secret in the build. collectstatic is a deploy step; docs/DEPLOYMENT.md
# has the command. (It used to say here that the step could not run at all
# because settings.py defined no STATIC_ROOT. It does now - `DATA_ROOT /
# "static"`, the directory Caddy mounts - so that sentence was describing a
# fixed defect as a current one.)
COPY --chown=root:root docker/api-entrypoint.sh /usr/local/bin/routemaker-api
CMD ["routemaker-api"]
