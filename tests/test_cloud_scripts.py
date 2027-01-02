"""scripts/cloud/: the cloud rebuild's three scripts, against fake aws, docker, sudo and git.

Nothing here reaches AWS or Docker. The fake `aws` maps s3://bucket/... onto a local
directory, the fake `docker` answers the handful of compose commands and SQL the scripts
send and records every call, and the fake `sudo` runs its command without privilege
(prepare_data_root.sh becomes a mkdir). What is asserted is the order of the steps, what
is refused, and what reaches the bucket: the commands themselves are each the documented
one (OPERATIONS.md, "Restoring one", "Firing a rebuild by hand").
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SEND = REPO / "scripts" / "cloud" / "send-inputs.sh"
BOX = REPO / "scripts" / "cloud" / "box-rebuild.sh"
IMPORT = REPO / "scripts" / "cloud" / "import-result.sh"
BUILD = "20261011T093012Z"
OLD_MAP = "20261001T093012Z"
COMMIT = "a" * 40
VARIANTS = ("standard", "no-trail", "ebike", "weekend", "offroad", "mtb", "paved", "paved-weekend")

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")

FAKE_AWS = r"""#!/usr/bin/env bash
printf 'aws %s\n' "$*" >>"$FAKE_DIR/calls.log"
[ "$1" = --profile ] && shift 2
# box-anthropic-token.sh: STS mints a token, its count in the middle part. FAKE_DIR/sts_fails:
# it fails, as it does with the account's outbound web identity federation off.
if [ "$1" = sts ]; then
  [ -e "$FAKE_DIR/sts_fails" ] && {
    echo "An error occurred (OutboundWebIdentityFederationDisabledException)" >&2; exit 254; }
  n=$(( $(cat "$FAKE_DIR/sts_n" 2>/dev/null || echo 0) + 1 )); echo "$n" >"$FAKE_DIR/sts_n"
  echo "eyJhbGciOiJSUzI1NiJ9.eyJuIjo$n.c2ln"; exit 0
fi
map() { case "$1" in s3://*) echo "$FAKE_S3/${1#s3://}" ;; *) echo "$1" ;; esac; }
# head-object: the size, and the sha256 kept with the object by `cp --metadata sha256=...`
# (in FAKE_DIR/meta, beside the bucket so listings never show it), else None.
if [ "$1 $2" = "s3api head-object" ]; then
  shift 2; b="" k=""
  while [ $# -gt 0 ]; do
    case "$1" in --bucket) b=$2; shift ;; --key) k=$2; shift ;; esac; shift
  done
  [ -f "$FAKE_S3/$b/$k" ] || exit 254
  sha=$(cat "$FAKE_DIR/meta/$b/$k" 2>/dev/null || echo None)
  printf '%s\t%s\n' "$(stat -c %s "$FAKE_S3/$b/$k")" "$sha"
  exit 0
fi
# Multipart uploads (send-inputs.sh's big files): each upload a folder in FAKE_DIR/mpu, its
# parts kept there until the finish joins them. FAKE_DIR/parts_ok: how many more parts go
# through before the network drops (none after); every part sent is in FAKE_DIR/parts.log.
if [ "$1" = s3api ]; then
  op=$2; shift 2; b="" k="" id="" n="" body="" sha="" meta="" parts=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --bucket) b=$2; shift ;; --key) k=$2; shift ;; --upload-id) id=$2; shift ;;
      --part-number) n=$2; shift ;; --body) body=$2; shift ;; --checksum-sha256) sha=$2; shift ;;
      --metadata) meta=${2#sha256=}; shift ;; --multipart-upload) parts=${2#file://}; shift ;;
    esac; shift
  done
  u="$FAKE_DIR/mpu/$id"
  gone() { echo "An error occurred (NoSuchUpload) when calling the $1 operation" >&2; exit 254; }
  case "$op" in
    create-multipart-upload)
      id="up$(ls "$FAKE_DIR/mpu" 2>/dev/null | wc -l)-$RANDOM"; mkdir -p "$FAKE_DIR/mpu/$id"
      echo "$b/$k" >"$FAKE_DIR/mpu/$id/key"; echo "$meta" >"$FAKE_DIR/mpu/$id/meta"; echo "$id" ;;
    upload-part)
      [ -d "$u" ] || gone UploadPart
      if [ -e "$FAKE_DIR/parts_ok" ]; then
        left=$(cat "$FAKE_DIR/parts_ok")
        [ "$left" -gt 0 ] || { echo "Could not connect to the endpoint URL" >&2; exit 255; }
        echo $((left - 1)) >"$FAKE_DIR/parts_ok"
      fi
      got=$(printf '%b' "$(sha256sum "$body" | cut -c1-64 | sed 's/../\\x&/g')" | base64)
      [ "$got" = "$sha" ] || { echo "An error occurred (BadDigest)" >&2; exit 254; }
      cp "$body" "$u/part-$n"; echo "$(cat "$u/key") $n" >>"$FAKE_DIR/parts.log"
      echo "\"etag-$n\"" ;;
    complete-multipart-upload)
      [ -d "$u" ] || gone CompleteMultipartUpload
      python3 -I - "$parts" "$u" "$FAKE_S3/$b/$k" <<'PY' || exit 254
import base64, hashlib, json, pathlib, sys
parts = json.load(open(sys.argv[1]))["Parts"]
u, out = pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3])
assert [p["PartNumber"] for p in parts] == list(range(1, len(parts) + 1)), parts
assert len(parts) == len(list(u.glob("part-*"))), "a part S3 holds is not listed"
data = b""
for p in parts:
    body = (u / f"part-{p['PartNumber']}").read_bytes()
    assert p["ETag"] == f'"etag-{p["PartNumber"]}"', p
    assert p["ChecksumSHA256"] == base64.b64encode(hashlib.sha256(body).digest()).decode(), p
    data += body
out.parent.mkdir(parents=True, exist_ok=True)
out.write_bytes(data)
PY
      mkdir -p "$(dirname "$FAKE_DIR/meta/$b/$k")"; cp "$u/meta" "$FAKE_DIR/meta/$b/$k"
      echo "$b/$k" >>"$FAKE_DIR/s3-order.log"; rm -rf "$u" ;;
    abort-multipart-upload)
      [ -d "$u" ] || gone AbortMultipartUpload
      rm -rf "$u"; echo "$id" >>"$FAKE_DIR/aborted.log" ;;
  esac
  exit 0
fi
[ "$1" = s3 ] || exit 1
# A box that has powered off sends nothing more.
[ -e "$FAKE_DIR/powered_off" ] && exit 1
# FAKE_DIR/progress_fails: no copy to or from RUN_URL/progress/ goes through; s3_fails: none of
# the object whose name it holds.
case "$*" in "s3 cp "*s3://*/progress/*)
  [ ! -e "$FAKE_DIR/progress_fails" ] || { echo "upload failed: no network" >&2; exit 1; }
  if [ -s "$FAKE_DIR/s3_fails" ]; then
    case "$*" in *"$(cat "$FAKE_DIR/s3_fails")"*) echo "no network" >&2; exit 1 ;; esac
  fi ;;
esac
case "$2" in
  ls)
    # --recursive: every object under the prefix, by its whole key; a size from
    # FAKE_DIR/s3_size_<name> when a test sets one, else 5
    if [ "$3" = --recursive ]; then
      target=$(map "$4"); u=${4#s3://}; root="$FAKE_S3/${u%%/*}/"
      [ -d "$target" ] || exit 1
      find "$target" -type f | sort | while IFS= read -r f; do
        size=$(cat "$FAKE_DIR/s3_size_${f##*/}" 2>/dev/null || echo 5)
        echo "2026-10-11 07:00:00 $size ${f#"$root"}"
      done
      exit 0
    fi
    target=$(map "$3")
    case "$3" in
      */) [ -d "$target" ] || exit 1
          for entry in "$target"*; do
            [ -e "$entry" ] || continue
            if [ -d "$entry" ]; then echo "                           PRE ${entry##*/}/"
            else echo "2026-10-11 07:00:00          5 ${entry##*/}"; fi
          done ;;
      *) [ -e "$target" ] ;;
    esac ;;
  rm) if [ "$4" = --recursive ]; then rm -rf "$(map "$3")"; else rm -f "$(map "$3")"; fi ;;
  sync)
    src=$(map "$3"); dst=$(map "$4"); shift 4
    # --exclude (one pattern), and --delete: files in dst that src lacks go, but an excluded
    # one stays, as aws does
    exclude="" delete=0
    while [ $# -gt 0 ]; do
      case "$1" in
        --exclude) exclude=$2; shift ;;
        --delete) delete=1 ;;
      esac; shift
    done
    [ -d "$src" ] || exit 0
    mkdir -p "$dst"
    (cd "$src" && find . -type f | sed 's|^\./||') | while IFS= read -r rel; do
      # shellcheck disable=SC2254
      case "$rel" in $exclude) continue ;; esac
      mkdir -p "$(dirname "$dst/$rel")"; cp "$src/$rel" "$dst/$rel"
    done
    if [ "$delete" = 1 ]; then
      (cd "$dst" && find . -type f | sed 's|^\./||') | while IFS= read -r rel; do
        # shellcheck disable=SC2254
        case "$rel" in $exclude) continue ;; esac
        [ -e "$src/$rel" ] || rm -f "$dst/$rel"
      done
    fi ;;
  cp)
    src=$(map "$3"); dst=$(map "$4"); to=$4; shift 4
    recursive=0 excludes=" " sha=""
    while [ $# -gt 0 ]; do
      case "$1" in
        --recursive) recursive=1 ;;
        --exclude) excludes="$excludes$2 "; shift ;;
        --metadata) sha=${2#sha256=}; shift ;;
      esac; shift
    done
    if [ "$recursive" = 1 ]; then
      [ -d "$src" ] || exit 1
      [ -e "$FAKE_DIR/cp_fails" ] && exit 1
      # FAKE_DIR/cp_rec_fail_n: the next n folder copies fail (the network drops)
      n=$(cat "$FAKE_DIR/cp_rec_fail_n" 2>/dev/null || echo 0)
      if [ "$n" -gt 0 ]; then echo $((n - 1)) >"$FAKE_DIR/cp_rec_fail_n"; exit 1; fi
      mkdir -p "$dst"
      # Like the real one: every file under src, links followed, excludes matched on the
      # path relative to src.
      (cd "$src" && find -L . -type f | sed 's|^\./||' | sort) | while IFS= read -r rel; do
        case "$excludes" in *" $rel "*) continue ;; esac
        mkdir -p "$(dirname "$dst/$rel")"
        cp -L "$src/$rel" "$dst/$rel"
        echo "${dst#"$FAKE_S3"/}$rel" >>"$FAKE_DIR/s3-order.log"
      done
    else
      [ -f "$src" ] || exit 1
      # `cp s3://... -`: the object to standard output
      if [ "$to" = - ]; then cat "$src"; exit 0; fi
      # FAKE_DIR/cp_fails: every upload fails (the network is down); FAKE_DIR/cp_fail_n: the
      # next n uploads do (a network that drops, then comes back)
      case "$to" in s3://*)
        [ ! -e "$FAKE_DIR/cp_fails" ] || exit 1
        n=$(cat "$FAKE_DIR/cp_fail_n" 2>/dev/null || echo 0)
        if [ "$n" -gt 0 ]; then echo $((n - 1)) >"$FAKE_DIR/cp_fail_n"; exit 1; fi ;;
      esac
      mkdir -p "$(dirname "$dst")" 2>/dev/null; cp "$src" "$dst" 2>/dev/null || exit 1
      # FAKE_DIR/cp_cut_n: the next n uploads arrive cut short, though aws says they went
      n=$(cat "$FAKE_DIR/cp_cut_n" 2>/dev/null || echo 0)
      if [ "$n" -gt 0 ]; then echo $((n - 1)) >"$FAKE_DIR/cp_cut_n"; head -c 1 "$src" >"$dst"; fi
      meta="$FAKE_DIR/meta/${dst#"$FAKE_S3"/}"
      rm -f "$meta"
      [ -z "$sha" ] || { mkdir -p "$(dirname "$meta")"; echo "$sha" >"$meta"; }
      echo "${dst#"$FAKE_S3"/}" >>"$FAKE_DIR/s3-order.log"
    fi ;;
esac
"""

FAKE_DOCKER = (
    r"""#!/usr/bin/env bash
printf 'docker %s\n' "$*" >>"$FAKE_DIR/calls.log"
[ "$1" = info ] && [ -e "$FAKE_DIR/docker_info_fails" ] && exit 1
# build_contours.py in GDAL's image (box-extra.sh): it writes contours.pmtiles into the folder
# mounted at /out. FAKE_DIR/contours_fails: it fails.
if [ "$1" = run ]; then
  case "$*" in *build_contours.py*)
    # FAKE_DIR/contours_slow: at work until the beta's bundle is being made.
    for _ in $(seq 600); do
      [ -e "$FAKE_DIR/contours_slow" ] && ! grep -q '^ship-data' "$FAKE_DIR/calls.log" || break
      sleep 0.1
    done
    [ -e "$FAKE_DIR/contours_fails" ] && { echo "gdal: no such cell" >&2; exit 1; }
    for a in "$@"; do case "$a" in *:/out) echo topo >"${a%:/out}/contours.pmtiles" ;; esac; done ;;
  # fetch_basemap.sh in the curl image. FAKE_DIR/basemap_fails: it fails.
  *fetch_basemap.sh*)
    [ -e "$FAKE_DIR/basemap_fails" ] && { echo "curl: (22) 404" >&2; exit 1; }
    for a in "$@"; do case "$a" in *:*/basemap)
      echo region >"${a%%:*}/region.pmtiles"
      echo "build=1 bbox=2" >"${a%%:*}/.region.source"; echo a >"${a%%:*}/.assets.source" ;;
    esac; done ;;
  esac
  exit 0
fi
# The rebuild container's restarts and whether it was OOM-killed (FAKE_DIR/inspect).
if [ "$1" = inspect ] && [[ "$*" == *StartedAt* ]]; then
  # One line of FAKE_DIR/started per question, the last one for good.
  [ -s "$FAKE_DIR/started" ] || exit 0
  head -n1 "$FAKE_DIR/started"
  [ "$(wc -l <"$FAKE_DIR/started")" -le 1 ] || sed -i 1d "$FAKE_DIR/started"
  exit 0
fi
if [ "$1" = inspect ]; then cat "$FAKE_DIR/inspect" 2>/dev/null || echo "0 false"; exit 0; fi
# FAKE_DIR/rm_hang: Docker never answers a request to remove the places' container.
[ "$*" = "rm -f rm-box-places" ] && [ -e "$FAKE_DIR/rm_hang" ] && sleep 60
[ "$1" = compose ] || exit 0
shift
[ "$1" = --profile ] && shift 2
root=$(sed -n 's/^DATA_ROOT=//p' .env 2>/dev/null | tail -n1)
case "$1" in
  ps) case "$*" in *" rebuild"*) echo rebuild-container ;;
        *) cat "$FAKE_DIR/offroad_running" 2>/dev/null ;; esac; exit 0 ;;
  run)
    # note_batch run (box-rebuild.sh --notes): records the token and the state it was given,
    # then writes what the real one does into the folder mounted at /notes.
    # FAKE_DIR/notes_fails: it fails.
    case "$*" in *"note_batch run"*)
      for a in "$@"; do case "$a" in
        *:/notes) notes=${a%:/notes} ;;
        *:/run/anthropic:ro) tokens=${a%:/run/anthropic:ro} ;;
      esac; done
      cat "$tokens/token" >"$FAKE_DIR/token_seen" 2>/dev/null
      cat "$notes/state.json" >"$FAKE_DIR/state_seen" 2>/dev/null
      [ -e "$FAKE_DIR/notes_fails" ] && { echo "CommandError: no credentials" >&2; exit 1; }
      # FAKE_DIR/notes_term: box-rebuild.sh (the nearest one above) is sent a TERM meanwhile.
      if [ -e "$FAKE_DIR/notes_term" ]; then
        p=$PPID
        until [ "$p" -le 1 ] || tr '\0' ' ' </proc/$p/cmdline | grep -q 'box-rebuild\.sh'; do
          p=$(ps -o ppid= -p "$p" | tr -d ' ')
        done
        [ "$p" -gt 1 ] && kill -TERM "$p"; exit 1
      fi
      mkdir -p "$notes/export" "$notes/requests"
      echo '{"version": 1, "groups": []}' >"$notes/export/2026-12-21-noteless-notes.json"
      echo '{"id": "x", "why": "missing"}' >"$notes/flagged.jsonl"
      echo '{"month": "2026-12", "spent_usd": 1.25, "batches": {}}' >"$notes/state.json"
      echo "2026-12-21T10:00:00Z 1 stretches asked in 1 batch(es)" >"$notes/cost.txt"
      echo '{"requests": {}}' >"$notes/requests/msgbatch_1.json"
      exit 0 ;;
    esac
    # The timezone database fetched before the fire. FAKE_DIR/timezones_fail: GitHub is down.
    case "$*" in *"pipeline.tiles fetch-timezones"*)
      printf '%s\n' "$*" >>"$FAKE_DIR/timezones.log"
      [ -e "$FAKE_DIR/timezones_fail" ] &&
        { echo "could not fetch the timezone database; GitHub may be down, try later"; exit 1; }
      echo "timezone database: ${@: -1}"; exit 0 ;;
    esac
    # refresh_places.py in the worktree mounted at /work: it changes two of the tree's files
    # and writes the census into HOME (/after). FAKE_DIR/places_fails: it fails;
    # places_fails_once: this once; places_replace: this once the rebuild replaces the extract
    # under it; places_hang: it goes on for a minute, or the seconds in it; places_fails_late: the
    # first fails that many seconds after the build's own files are made (just before the wait for
    # the places), noting when, and the next hangs.
    while [ $# -gt 0 ]; do
      [ "$1" = -v ] && case "$2" in
        *:/work) tree=${2%:/work} ;;
        *:/after) after=${2%:/after} ;;
      esac
      shift
    done
    echo "refresh: food"
    [ -e "$FAKE_DIR/places_fails" ] && { echo "Traceback: no osmium" >&2; exit 1; }
    rm "$FAKE_DIR/places_fails_once" 2>/dev/null && exit 137
    if late=$(cat "$FAKE_DIR/places_fails_late" 2>/dev/null); then
      rm "$FAKE_DIR/places_fails_late"; touch "$FAKE_DIR/places_hang"
      for _ in $(seq 600); do grep -q build_climbs "$FAKE_DIR/calls.log" && break; sleep 0.1; done
      sleep "$late"; date -u +%H:%M:%S >"$FAKE_DIR/places_failed_at"; exit 1
    fi
    if rm "$FAKE_DIR/places_replace" 2>/dev/null; then
      echo "a newer clip" >"$root/extracts/new"
      mv "$root/extracts/new" "$root/extracts/source.osm.pbf"
      sleep 60
    fi
    if [ -e "$FAKE_DIR/places_hang" ]; then n=$(cat "$FAKE_DIR/places_hang"); sleep "${n:-60}"; fi
    echo new >"$tree/frontend/src/amenity-data/food.json"
    echo new >"$tree/src/core/geodata/barriers.json"
    echo census >"$after/barrier-census-2026-12-01.md"
    echo "- food: 1 -> 2 (+1, -0)"
    exit 0 ;;
  logs) echo "rebuild | stage tiles"; exit 0 ;;
  exec)
    # Under nohup there is no terminal, and docker refuses an exec without -T.
    shift; [ "$1" = -T ] || exit 1; shift
    service=$1; shift
    all="$*"
    case "$all" in
      # The staging schema as box_progress.py sees it, all of it in FAKE_DIR/staging_schema:
      # "<comment> <segment rows> <border crossings> <steps done>". pg_dump writes that file out and
      # pg_restore of the bucket's copy (mounted at /cloud-in) puts it back.
      *obj_description*) cut -d' ' -f1 "$FAKE_DIR/staging_schema" 2>/dev/null ;;
      *"count(*) FROM staging.rebuild_step"*) cut -d' ' -f4 "$FAKE_DIR/staging_schema" ;;
      *pg_total_relation_size*) echo 1000 ;;
      *"count(*) FROM staging.segment"*) cut -d' ' -f2 "$FAKE_DIR/staging_schema" ;;
      *"count(*) FROM staging.border_crossing"*) cut -d' ' -f3 "$FAKE_DIR/staging_schema" ;;
      *"DROP SCHEMA IF EXISTS staging"*)
        [ ! -e "$FAKE_DIR/progress_sql_fails" ] || { echo "psql: starting up" >&2; exit 2; }
        rm -f "$FAKE_DIR/staging_schema" ;;
      *pg_dump*lock-wait-timeout*)
        [ ! -e "$FAKE_DIR/progress_dump_fails" ] || { echo "pg_dump: error: no" >&2; exit 1; }
        cat "$FAKE_DIR/staging_schema" ;;
      *pg_restore*/cloud-in/progress.dump*)
        [ ! -e "$FAKE_DIR/progress_restore_hangs" ] || sleep 60
        [ ! -e "$FAKE_DIR/progress_restore_fails" ] || { echo "connection lost" >&2; exit 1; }
        cp "$(sed -n 's|^ *- "\(.*\):/cloud-in:ro"$|\1|p' compose.override.yaml)/progress.dump" \
          "$FAKE_DIR/staging_schema" ;;
      # The rebuild's cgroup (FAKE_DIR/memory_events: its oom_kill line).
      *memory.events*) cat "$FAKE_DIR/memory_events" 2>/dev/null || echo "oom_kill 0" ;;
      # The pipeline's own pre-flight. FAKE_DIR/no_rebuild_preflight: a build without it;
      # FAKE_DIR/rebuild_preflight_fails: an input missing.
      *"rebuild_preflight"*)
        [ -e "$FAKE_DIR/no_rebuild_preflight" ] && { echo "Unknown command" >&2; exit 1; }
        printf '%s\n' "$all" >>"$FAKE_DIR/rebuild_preflight.log"
        case "$all" in *--help*) echo "usage: rebuild_preflight"; exit 0 ;; esac
        [ -e "$FAKE_DIR/rebuild_preflight_fails" ] &&
          { echo "Test 2 of 3: reference/volume.json ... FAIL: missing"; exit 1; }
        echo "Test 1 of 1: inputs ... PASS" ;;
      *"SELECT attempts FROM procrastinate_jobs"*) cat "$FAKE_DIR/attempts" 2>/dev/null ;;
      # Photon inside its container (import-result.sh's test searches). FAKE_DIR/photon_answer:
      # what /reverse and /api answer instead of a place in the home box.
      *"localhost:2322/status"*) echo '{"status":"Ok"}' ;;
      *"localhost:2322/"*)
        printf '%s\n' "${all#*localhost:2322}" >>"$FAKE_DIR/photon-queries.log"
        cat "$FAKE_DIR/photon_answer" 2>/dev/null || echo $PHOTON_PLACE ;;
      # The map the run was sent, and its table's schema once the box has swapped (box-report.sh).
      # FAKE_DIR/old_oid: another schema is in live_old (an earlier try's map).
      *"'live'::regnamespace::oid"*) echo "16500 OLDMAP" ;;
      *"to_regnamespace('live_old')::oid"*)
        [ ! -e "$FAKE_DIR/oid_fails" ] || exit 1
        cat "$FAKE_DIR/old_oid" 2>/dev/null || echo 16500 ;;
      *"SELECT status FROM procrastinate_jobs"*)
        if [ -s "$FAKE_DIR/job_status" ]; then
          head -n1 "$FAKE_DIR/job_status"
          [ "$(wc -l <"$FAKE_DIR/job_status")" -gt 1 ] && sed -i 1d "$FAKE_DIR/job_status"
        fi ;;
      # The build served: home's until a job was fired (its swap names the new one).
      *"count(DISTINCT build_id)"*)
        [ -e "$FAKE_DIR/fired.log" ] || { echo "1 20261001T070000Z"; exit 0; }
        cat "$FAKE_DIR/builds" 2>/dev/null || echo "1 BUILD" ;;
      *"max(build_id)"*) echo BUILD ;;
      # The change report's facts, its test routes and its page (the real one makes it).
      # FAKE_DIR/facts_fails, routes_fails: that part fails; routes_hang: it plans one trip and
      # goes on for a minute; route_status: the status its one trip ends with.
      *"manage.py change_report"*)
        [ -e "$FAKE_DIR/facts_fails" ] && { echo "live_old.segment does not exist" >&2; exit 1; }
        mkdir -p "$root/rebuild/change-report"
        home=true; case "$all" in *--old-not-home*) home=false ;; esac
        echo '{"build": "BUILD", "old_build": "OLDMAP", "graphs": {"standard": true},' \
          '"old_is_home": '"$home}" \
          >"$root/rebuild/change-report/facts.json" ;;
      *"cat >/data/rebuild/change-report/old-routes.json"*)
        mkdir -p "$root/rebuild/change-report"
        cat >"$root/rebuild/change-report/old-routes.json" ;;
      *"route_scorecard.py http"*)
        [ -e "$FAKE_DIR/routes_fails" ] && exit 1
        mkdir -p "$root/rebuild/change-report"
        echo '{"rows": {"mall|default|base": {"trip": "mall", "preset": "default",' \
          '"variant": "base", "status":' "$(cat "$FAKE_DIR/route_status" 2>/dev/null || echo 200)" \
          ', "miles": 3.0, "minutes": 20.0}}}' >"$root/rebuild/change-report/routes.json"
        [ ! -e "$FAKE_DIR/routes_hang" ] || sleep 60 ;;
      *"-m routemaker.change_report"*)
        [ -e "$FAKE_DIR/page_fails" ] && exit 1
        # shellcheck disable=SC2086
        PYTHONPATH="$REPO/src" python3 $(sed "s|/data/|$root/|g" <<<"${all#*python3 }") ;;
      *"to_regnamespace('live') IS NOT NULL"*) echo t ;;
      *"to_regclass('staging.segment')"*) echo t ;;
      *"to_regnamespace('staging') IS NULL"*)
        cat "$FAKE_DIR/staging_absent" 2>/dev/null || echo t ;;
      # scripts/cloud/ratings-fingerprint.sql. FAKE_DIR/ratings: home's ratings now.
      *"junction_override"*)
        cat "$FAKE_DIR/ratings" 2>/dev/null ||
          echo "override=2:aa junction_override=1:bb avoid_junction=0:- newest=20261010T000000Z" ;;
      *"string_agg"*) cat "$FAKE_DIR/in_flight" 2>/dev/null ;;
      *"to_regclass('live.segment')"*)
        [ ! -e "$FAKE_DIR/psql_fails" ] || { echo "psql: connection refused" >&2; exit 2; }
        cat "$FAKE_DIR/live_table" 2>/dev/null || echo t ;;
      *"DISTINCT volume_source"*) cat "$FAKE_DIR/live_sources" 2>/dev/null ;;
      *"cat > /tmp/cloud.use"*) cat >"$FAKE_DIR/cloud.use" ;;
      *" -q -1 "*) cat >>"$FAKE_DIR/blanked.sql" ;;
      *"run_rebuild_now --help"*)
        # FAKE_DIR/help_fails: how many more probes fail (the container not ready yet)
        if [ -s "$FAKE_DIR/help_fails" ] && [ "$(cat "$FAKE_DIR/help_fails")" -gt 0 ]; then
          echo $(($(cat "$FAKE_DIR/help_fails") - 1)) >"$FAKE_DIR/help_fails"
          echo "service rebuild is not running" >&2; exit 1
        fi
        # FAKE_DIR/no_run_key: a build commit older than run keys
        [ -e "$FAKE_DIR/no_run_key" ] && { echo "usage: run_rebuild_now [--fresh]"; exit 0; }
        echo "usage: run_rebuild_now [--fresh] [--run-key KEY]" ;;
      *"manage.py noteless_ratings"*)
        # FAKE_DIR/noteless_fails: it fails.
        [ -e "$FAKE_DIR/noteless_fails" ] && { echo "noteless_ratings: no table" >&2; exit 1; }
        mkdir -p "$root/rebuild/noteless"
        echo '{"adjustment_id": "x"}' | gzip >"$root/rebuild/noteless/noteless-ratings.jsonl.gz"
        echo '{"stretches": 1}' >"$root/rebuild/noteless/noteless-ratings-summary.json"
        echo '{"adjustment_id": "y"}' | gzip >"$root/rebuild/noteless/unshown-notes.jsonl.gz" ;;
      # The streets our raters have rated. FAKE_DIR/rated_fails: it fails.
      *"manage.py rating_export --rated"*)
        [ -e "$FAKE_DIR/rated_fails" ] && { echo "rating_export: no street" >&2; exit 1; }
        mkdir -p "$root/rebuild/rated"
        echo r1 | gzip >"$root/rebuild/rated/rated-roads.jsonl.gz" ;;
      *"manage.py junction_export --rated"*)
        [ -e "$FAKE_DIR/rated_junctions_fail" ] && { echo "no junction" >&2; exit 1; }
        mkdir -p "$root/rebuild/rated"
        echo j1 | gzip >"$root/rebuild/rated/rated-junctions.jsonl.gz" ;;
      # What there is to rate (--rate-areas). FAKE_DIR/rating_export_fails, junction_export_fails.
      *"manage.py rating_export"* | *"manage.py junction_export"*)
        what=${all#*manage.py }; what=${what%% *}
        [ -e "$FAKE_DIR/${what}_fails" ] && { echo "$what: no road" >&2; exit 1; }
        d="$root/rebuild/to-rate"; mkdir -p "$d/junctions"
        if [ "$what" = junction_export ]; then
          echo j2 | gzip >"$d/junctions/items.jsonl.gz"
          echo "junction	node" >"$d/junctions/junction-nodes.tsv"
        else
          echo w1 | gzip >"$d/ways-to-rate.jsonl.gz"; echo o1 | gzip >"$d/other-roads.jsonl.gz"
          echo g1 | gzip >"$d/groups-to-rate.jsonl.gz"
          echo '{"ways": 1}' >"$d/to-rate-summary.json"
        fi ;;
      *"manage.py build_climbs"* | *"manage.py build_intervals"*)
        # FAKE_DIR/<what>_fails: that builder fails.
        what=${all#*manage.py build_}; what=${what%% *}
        [ -e "$FAKE_DIR/${what}_fails" ] && { echo "build_$what: no rows" >&2; exit 1; }
        echo "{\"$what\": []}" >"$root/rebuild/$what.json" ;;
      *run_rebuild_now*)
        printf '%s\n' "$all" >>"$FAKE_DIR/fired.log"
        # FAKE_DIR/new_tiles: elevation tiles the rebuild fetches for a new area.
        [ -d "$FAKE_DIR/new_tiles" ] && cp -r "$FAKE_DIR/new_tiles/." "$root/elevation/"
        # The graphs the rebuild writes (built_tiles), put back after the restore cleared tiles/.
        [ -d "$root/../built-tiles" ] && mkdir -p "$root/tiles" \
          && cp -rn "$root/../built-tiles/." "$root/tiles/"
        # FAKE_DIR/on_fire: what the rebuild makes once fired (tests/test_cloud_progress.py).
        [ ! -x "$FAKE_DIR/on_fire" ] || "$FAKE_DIR/on_fire" "$root"
        [ -e "$FAKE_DIR/rebuild_now_fails" ] && { echo "already in flight" >&2; exit 1; }
        # pipeline.census_setting at LOAD_REFERENCE_DATA: with the Census folder set in the
        # override, the folder mounted at /census is recorded and setting.json written to the
        # work folder. FAKE_DIR/census_fails: a state's file missing, so none is written.
        if grep -q '_CENSUS_DIR: /census$' compose.override.yaml 2>/dev/null; then
          census=$(sed -n 's|^ *- "\(.*\):/census:ro"$|\1|p' compose.override.yaml)
          ls "$census" >"$FAKE_DIR/census_seen"
          if [ -e "$FAKE_DIR/census_fails" ]; then
            mkdir -p "$root/rebuild/reports"
            echo "missing tl_2020_24_tabblock20.zip" >"$root/rebuild/reports/census-failed.txt"
          else
            echo '{"1": [10, 4, 3, 0.8]}' >"$root/rebuild/setting.json"
          fi
        fi
        echo "queued weekly_rebuild as job 7 on the rebuild queue. The rebuild service runs it." ;;
      *unwedge_job*)
        # FAKE_DIR/unwedge_refuses: the first try is refused (the heartbeat is still fresh).
        ! rm "$FAKE_DIR/unwedge_refuses" 2>/dev/null || exit 1
        echo "requeued" ;;
      *pg_restore*) cat >/dev/null; exit "$(cat "$FAKE_DIR/restore_rc" 2>/dev/null || echo 0)" ;;
      *pg_dump*) echo "DUMP of $all" ;;
      *import_cloud_build*) echo "import_cloud_build $all" ;;
    esac ;;
esac
exit 0
""".replace("BUILD", BUILD)
    .replace("OLDMAP", OLD_MAP)
    .replace(
        "$PHOTON_PLACE",
        '\'{"features":[{"geometry":{"coordinates":[-77.03,38.96]},'
        '"properties":{"name":"Takoma Park"}}]}\'',
    )
)

FAKE_SUDO = r"""#!/usr/bin/env bash
printf 'sudo %s\n' "$*" >>"$FAKE_DIR/calls.log"
case "$*" in
  *prepare_data_root.sh*)
    root=$(sed -n 's/^DATA_ROOT=//p' .env | tail -n1)
    mkdir -p "$root/tiles" "$root/postgres" "$root/rebuild" ;;
  poweroff*) touch "$FAKE_DIR/powered_off" ;;
  shutdown*) ;;  # logged above; never the real one
  # sudo asked for up front, and kept fresh: FAKE_DIR/sudo_refused, the password not given
  -v | "-n -v") [ ! -e "$FAKE_DIR/sudo_refused" ] ;;
  *) "$@" ;;
esac
"""

FAKE_GIT = r"""#!/usr/bin/env bash
printf 'git %s\n' "$*" >>"$FAKE_DIR/calls.log"
case "$*" in
  clone*) dir="${@: -1}"; mkdir -p "$dir/.git" "$dir/scripts"
          cp "$REPO/.env.example" "$dir/.env.example" ;;
  *rev-parse*) cat "$FAKE_DIR/head" 2>/dev/null || echo COMMIT ;;
  # A worktree holds three tracked files; diff names the ones changed since.
  *"worktree add"*)
    tree="${@: -2:1}"
    mkdir -p "$tree/frontend/src/amenity-data" "$tree/src/core/geodata"
    for f in README.md frontend/src/amenity-data/food.json src/core/geodata/barriers.json; do
      echo old >"$tree/$f"
    done ;;
  *"diff --name-only"*)
    tree=$2
    for f in README.md frontend/src/amenity-data/food.json src/core/geodata/barriers.json; do
      [ "$(cat "$tree/$f")" = old ] || echo "$f"
    done ;;
  *"worktree remove"*) rm -rf "${@: -1}" ;;
  *status*) cat "$FAKE_DIR/dirty" 2>/dev/null ;;
  *"branch -r --contains"*) cat "$FAKE_DIR/remote" 2>/dev/null || echo "  origin/main" ;;
esac
exit 0
""".replace("COMMIT", COMMIT)


# The ubuntu user's crontab, kept in a file: `crontab -l` prints it (fails when there is
# none), `crontab -` replaces it.
FAKE_CRONTAB = r"""#!/usr/bin/env bash
tab="$FAKE_DIR/crontab"
case "$1" in
  -l) [ -e "$tab" ] || { echo "no crontab for ubuntu" >&2; exit 1; }; cat "$tab" ;;
  -) cat >"$tab" ;;
esac
"""


# The box's disk: `df -B1 --output=size,used,avail`, from FAKE_DIR/df ("size used avail" in
# bytes) when a test sets it, else a 145 GiB volume with 40 GiB used.
FAKE_DF = r"""#!/usr/bin/env bash
echo "1B-blocks Used Avail"
cat "$FAKE_DIR/df" 2>/dev/null || echo "155692564480 42949672960 112742891520"
"""

GIB = 1024**3


@pytest.fixture
def fake(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (
        ("aws", FAKE_AWS),
        ("docker", FAKE_DOCKER),
        ("sudo", FAKE_SUDO),
        ("git", FAKE_GIT),
        ("crontab", FAKE_CRONTAB),
        ("df", FAKE_DF),
    ):
        path = bin_dir / name
        path.write_text(body)
        path.chmod(0o755)
    state = tmp_path / "fake"
    state.mkdir()
    s3 = tmp_path / "s3"
    s3.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    env = {
        **os.environ,
        "HOME": str(home),
        "FAKE_DIR": str(state),
        "FAKE_S3": str(s3),
        "REPO": str(REPO),
        "CLOUD_AWS": str(bin_dir / "aws"),
        "CLOUD_DOCKER": str(bin_dir / "docker"),
        "CLOUD_SUDO": str(bin_dir / "sudo"),
        "CLOUD_GIT": str(bin_dir / "git"),
        "CLOUD_POLL_S": "0",
        "CLOUD_DEADLINE_S": "",
        "CLOUD_POWEROFF": f"{bin_dir / 'sudo'} poweroff",
        "CLOUD_CRONTAB": str(bin_dir / "crontab"),
        # the box's own scheduled power-off, as systemd keeps it (none unless a test writes it)
        "CLOUD_SHUTDOWN_SCHEDULED": str(state / "shutdown-scheduled"),
        # no instance metadata here: refused at once, so no spot notice
        "CLOUD_IMDS": "http://127.0.0.1:9",
        "CLOUD_BOOT_GRACE_S": "0",
        "CLOUD_FIRE_PROBE_WAIT_S": "0",
        "CLOUD_LAUNCH_MARKER": str(state / "launch-marker"),
        "CLOUD_SEND_BACKOFF_S": "0",
        "CLOUD_DF": str(bin_dir / "df"),
        "CLOUD_RETRY_S": "0",
        "CLOUD_BOX_ID": "i-0aaaaaaaaaaaaaaaa",
        "CLOUD_PROGRESS_FLOOR_GB": "0",
        # an r7i.2xlarge's 64 GiB (a test may give another)
        "CLOUD_MEMINFO": str(state / "meminfo"),
        "AWS_DEFAULT_REGION": "us-west-2",
    }
    (state / "meminfo").write_text(f"MemTotal:       {64 * 1024 * 1024} kB\n")

    class Fake:
        root = tmp_path
        dir = state
        bucket = s3
        url = "s3://bucket/rebuild-checkpoints/transfer/cloud-20261011"

        def __init__(self) -> None:
            self.env = env

        def run(self, script: Path, *args: str, cwd: Path | None = None, **more: str):
            return subprocess.run(
                ["bash", str(script), *args],
                env={**env, **more},
                cwd=cwd or tmp_path,
                capture_output=True,
                text=True,
                timeout=60,
            )

        def calls(self) -> str:
            log = state / "calls.log"
            return log.read_text() if log.exists() else ""

        def in_bucket(self, part: str) -> Path:
            return s3 / "bucket/rebuild-checkpoints/transfer/cloud-20261011" / part

    return Fake()


# ship-data.sh's db part, as send-inputs.sh runs it: the stripped dump and one blanked table.
FAKE_SHIP_DB = r"""#!/usr/bin/env bash
printf 'ship-db %s\n' "$*" >>"$FAKE_DIR/calls.log"
while [ $# -gt 0 ]; do [ "$1" = --stage ] && stage=$2; shift; done
[ -e "$FAKE_DIR/ship_db_fails" ] && exit 2
mkdir -p "$stage/db/blanked"
echo "stripped dump" >"$stage/db/routemaker.dump"
printf 'id\tosm_way_id\tcreated_by_id\n1\t5\t\\N\n' >"$stage/db/blanked/override.copy"
printf 'live.segment\t1\n' >"$stage/db/row-counts.tsv"
"""


AGENCY_LTS = (
    '[{"id": "m", "agency": "moco"}, {"id": "d", "agency": "ddot"}, {"agency": "mdot-sha"}]'
)

SCENIC = '[{"id":"r","source":"moco-rustic"},{"id":"b","source":"md-byways"}]'


@pytest.fixture
def home(fake):
    """A live checkout (its .env), a DATA_ROOT with a nightly backup and the three inputs,
    and the fake ship-data.sh that makes the run's own dump."""
    live = fake.root / "live"
    live.mkdir()
    data = fake.root / "data"
    (live / ".env").write_text(f"TAG=dev\nDATA_ROOT={data}\nPGUSER=routemaker\n")
    (data / "backups").mkdir(parents=True)
    (data / "backups" / "routemaker-20261011T070000Z.dump").write_text("nightly, with accounts")
    for part in ("reference", "elevation", "extracts"):
        (data / part).mkdir()
        (data / part / f"{part}.file").write_text(part)
    (data / "reference" / "agency-lts.json").write_text(AGENCY_LTS)
    (data / "reference" / "scenic.json").write_text(SCENIC)
    (data / "reference" / "bikeshare-trips.json").write_text('{"stations":[],"pairs":[],"days":1}')
    ship = fake.root / "bin" / "ship-db"
    ship.write_text(FAKE_SHIP_DB)
    ship.chmod(0o755)
    return live, data


def send(fake, home, *extra: str):
    live, _ = home
    return fake.run(
        SEND,
        "--live-dir",
        str(live),
        *extra,
        fake.url,
        CLOUD_SHIP_DATA=str(fake.root / "bin" / "ship-db"),
    )


# --- send-inputs.sh ------------------------------------------------------------------


def test_send_uploads_a_stripped_dump_and_the_three_inputs_checksums_last(fake, home) -> None:
    done = send(fake, home)
    assert done.returncode == 0, done.stderr

    sent = fake.in_bucket("in")
    names = sorted(p.name for p in sent.iterdir())
    assert names == [
        "MANIFEST.txt",
        "SHA256SUMS",
        "db.tar",
        "elevation.tar",
        "extracts.tar",
        "reference.tar",
    ], "never the nightly backup, which carries accounts and Homes"
    ship = next(line for line in fake.calls().splitlines() if line.startswith("ship-db"))
    assert "--no-transfer" in ship and f"--live-dir {home[0]}" in ship
    for part in ("tiles", "elevation", "basemap", "photon", "transit", "frontend"):
        assert f"--without {part}" in ship
    assert "--without db" not in ship
    packed = subprocess.run(["tar", "-tf", str(sent / "db.tar")], capture_output=True, text=True)
    assert set(packed.stdout.split()) >= {"db/routemaker.dump", "db/blanked/override.copy"}
    manifest = (sent / "MANIFEST.txt").read_text()
    assert f"commit={COMMIT}" in manifest and "backup=db.tar" in manifest
    assert re.search(r"^read_at=\d{8}T\d{6}Z$", manifest, re.M)
    # home's ratings at launch, for the owner's go (import-result.sh --approve-beta)
    ratings = "override=2:aa junction_override=1:bb avoid_junction=0:- newest=20261010T000000Z"
    assert f"\nratings={ratings}\n" in manifest
    order = (fake.dir / "s3-order.log").read_text().splitlines()
    assert order[-1].endswith("in/SHA256SUMS"), "the checksums go last"
    assert sum(line.endswith("SHA256SUMS") for line in order) == 1, "and only last"
    check = subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=sent, capture_output=True)
    assert check.returncode == 0


def test_send_clears_an_earlier_send_so_a_stopped_upload_leaves_no_checksums(fake, home) -> None:
    sent = fake.in_bucket("in")
    sent.mkdir(parents=True)
    (sent / "SHA256SUMS").write_text("from an earlier send")
    (sent / "routemaker-20261001T070000Z.dump").write_text("an earlier backup")
    (fake.dir / "cp_fails").touch()

    done = send(fake, home)

    assert done.returncode != 0
    assert not sent.exists() or not list(sent.iterdir()), "nothing the box would build from"


def test_send_tries_again_after_a_dropped_network_and_checks_what_arrived(fake, home) -> None:
    """2026-12-22: the Wi-Fi dropped part way and the AWS CLI gave up. Now each file is tried
    again, and one that arrived cut short is sent again."""
    (fake.dir / "cp_fail_n").write_text("3")
    (fake.dir / "cp_cut_n").write_text("0")

    done = send(fake, home)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "sending db.tar: try 3 of 8 failed" in done.stdout
    sent = fake.in_bucket("in")
    assert subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=sent).returncode == 0

    (fake.dir / "cp_cut_n").write_text("1")
    (fake.dir / "s3-order.log").unlink()
    (fake.dir / "meta" / "bucket/rebuild-checkpoints/transfer/cloud-20261011/in/db.tar").unlink()
    again = send(fake, home)
    assert again.returncode == 0, again.stdout + again.stderr
    assert "try 1 of 8 failed" in again.stdout, "the cut-short file is caught by its size"
    assert subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=sent).returncode == 0


def test_send_again_skips_what_arrived_and_resends_what_differs(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "s3-order.log").unlink()
    # extracts.tar's copy in the bucket is not the file it says it is
    meta = fake.dir / "meta" / "bucket/rebuild-checkpoints/transfer/cloud-20261011/in"
    (meta / "extracts.tar").write_text("0" * 64 + "\n")

    again = send(fake, home)

    assert again.returncode == 0, again.stdout + again.stderr
    resent = [line.rsplit("/", 1)[1] for line in (fake.dir / "s3-order.log").read_text().split()]
    assert "extracts.tar" in resent
    assert "elevation.tar" not in resent and "reference.tar" not in resent
    assert "elevation.tar: already sent, skipped" in again.stdout
    assert resent[-1] == "SHA256SUMS"


def test_send_that_cannot_upload_fails_with_no_checksums_and_its_log(fake, home) -> None:
    (fake.dir / "cp_fails").touch()

    done = send(fake, home)

    assert done.returncode == 2
    assert "db.tar did not arrive" in done.stderr and "after 8 tries" in done.stderr
    assert not (fake.in_bucket("in") / "SHA256SUMS").exists()
    assert done.stderr.rstrip().splitlines()[-1].startswith("send-inputs: FAILED. Log: ")


def test_send_numbers_its_checks_asks_for_sudo_first_and_ends_passed(fake, home) -> None:
    done = send(fake, home)

    assert done.returncode == 0, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    tests = [line for line in lines if line.startswith("Test ")]
    assert [t.split(":")[0] for t in tests] == [f"Test {n} of 9" for n in range(1, 10)]
    assert all(t.endswith(" ... PASS") for t in tests) and "sudo" in tests[0]
    assert fake.calls().startswith("sudo -v\n"), "the prompt comes before anything is read"
    (log,) = (fake.root / "home" / "cloud-runs" / "cloud-20261011" / "logs").iterdir()
    assert lines[-1] == f"send-inputs: PASSED. Log: {log}"


# --- 2026-12-22: a send that carries on after a drop or a PC restart -------------------
# The tars here are about 10 KB, so 4 KB parts make each a multipart upload of 3 parts (this fake
# takes parts under S3's 5 MiB minimum; CLOUD_TEST_SMALL_PARTS lets send-inputs.sh send them).


def send_in_parts(fake, home, **env: str):
    live, _ = home
    return fake.run(
        SEND, "--live-dir", str(live), fake.url,
        CLOUD_SHIP_DATA=str(fake.root / "bin" / "ship-db"), CLOUD_SEND_PART_BYTES="4096",
        CLOUD_TEST_SMALL_PARTS="1", CLOUD_SEND_TRIES="2", **env,
    )  # fmt: skip


def test_parts_under_s3s_minimum_are_refused_before_anything_is_sent(fake, home) -> None:
    live, _ = home
    done = fake.run(
        SEND, "--live-dir", str(live), fake.url,
        CLOUD_SHIP_DATA=str(fake.root / "bin" / "ship-db"), CLOUD_SEND_PART_BYTES="4096",
    )  # fmt: skip

    assert done.returncode == 2
    assert "CLOUD_SEND_PART_BYTES must be 5 MiB (5242880) or more" in done.stderr
    assert not fake.in_bucket("in").exists(), "nothing sent"


def parts_sent(fake) -> list[str]:
    log = fake.dir / "parts.log"
    return log.read_text().splitlines() if log.exists() else []


def stage(fake) -> Path:
    return fake.root / "home" / "cloud-runs" / "cloud-20261011" / "in"


def test_a_dropped_upload_carries_on_the_same_upload_and_sends_no_part_twice(fake, home) -> None:
    (fake.dir / "parts_ok").write_text("2")

    dropped = send_in_parts(fake, home)

    assert dropped.returncode == 2
    assert "db.tar did not arrive. Run the same command again" in dropped.stderr
    assert not (fake.in_bucket("in") / "SHA256SUMS").exists()
    (fake.dir / "parts_ok").unlink()

    again = send_in_parts(fake, home)

    assert again.returncode == 0, again.stdout + again.stderr
    assert "db.tar: carrying on its upload (2 of 3 parts sent before)" in again.stdout
    sent = parts_sent(fake)
    assert len(sent) == len(set(sent)) == 12, "4 tars of 3 parts, each sent once"
    calls = fake.calls()
    assert calls.count("create-multipart-upload") == 4, (
        "db.tar's upload is the first one, carried on"
    )
    assert "abort-multipart-upload" not in calls
    order = (fake.dir / "s3-order.log").read_text().splitlines()
    assert order[-1].endswith("in/SHA256SUMS")
    assert (
        subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=fake.in_bucket("in")).returncode == 0
    )
    assert not list((stage(fake) / ".uploads").glob("*.tar")), "finished uploads leave no state"


def test_a_rerun_after_a_pc_restart_keeps_the_dump_and_sends_only_what_is_missing(
    fake, home
) -> None:
    (fake.dir / "parts_ok").write_text("7")  # db.tar and reference.tar arrive, then the drop
    assert send_in_parts(fake, home).returncode == 2
    manifest = (stage(fake) / "MANIFEST.txt").read_text()
    (fake.dir / "parts_ok").unlink()
    # Ratings edited after the dump: the run keeps the first dump's fingerprint (the freeze).
    (fake.dir / "ratings").write_text(
        "override=3:cc junction_override=1:bb avoid_junction=0:- newest=20261011T000000Z\n"
    )
    (fake.dir / "s3-order.log").unlink()

    again = send_in_parts(fake, home)

    assert again.returncode == 0, again.stdout + again.stderr
    assert "keeping the stage dumped at" in again.stdout
    assert sum(line.startswith("ship-db") for line in fake.calls().splitlines()) == 1, "no new dump"
    assert (stage(fake) / "MANIFEST.txt").read_text() == manifest
    assert (fake.in_bucket("in") / "MANIFEST.txt").read_text() == manifest
    assert "override=2:aa" in manifest
    assert "db.tar: already sent, skipped" in again.stdout
    assert "reference.tar: already sent, skipped" in again.stdout
    sent = [line.rsplit("/", 1)[1] for line in (fake.dir / "s3-order.log").read_text().split()]
    assert "db.tar" not in sent and "reference.tar" not in sent
    assert sent[-1] == "SHA256SUMS"
    assert len(parts_sent(fake)) == len(set(parts_sent(fake))) == 12


def test_a_rerun_with_everything_in_s3_sends_nothing(fake, home) -> None:
    assert send_in_parts(fake, home).returncode == 0
    (fake.dir / "s3-order.log").unlink()

    again = send_in_parts(fake, home)

    assert again.returncode == 0, again.stdout + again.stderr
    assert "nothing sent" in again.stdout
    assert not (fake.dir / "s3-order.log").exists()
    assert (fake.in_bucket("in") / "SHA256SUMS").exists()


def test_a_stage_that_no_longer_matches_is_dumped_again_and_its_old_upload_aborted(
    fake, home
) -> None:
    (fake.dir / "parts_ok").write_text("4")  # db.tar, then one part of reference.tar
    assert send_in_parts(fake, home).returncode == 2
    (fake.dir / "parts_ok").unlink()
    with open(stage(fake) / "extracts.tar", "ab") as tar:
        tar.write(b"corrupt")
    (home[1] / "reference" / "reference.file").write_text("newer")

    again = send_in_parts(fake, home)

    assert again.returncode == 0, again.stdout + again.stderr
    assert (
        f"the stage in {stage(fake)} is unfinished or does not match its SHA256SUMS: dumping again"
        in again.stdout
    )
    assert sum(line.startswith("ship-db") for line in fake.calls().splitlines()) == 2
    assert "reference.tar: aborting the upload begun for an older copy of it" in again.stdout
    assert len((fake.dir / "aborted.log").read_text().split()) == 1
    assert (
        subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=fake.in_bucket("in")).returncode == 0
    )


def test_an_upload_s3_no_longer_has_is_begun_again(fake, home) -> None:
    (fake.dir / "parts_ok").write_text("2")
    assert send_in_parts(fake, home).returncode == 2
    (fake.dir / "parts_ok").unlink()
    shutil.rmtree(fake.dir / "mpu")  # the bucket's lifecycle rule ended it

    again = send_in_parts(fake, home)

    assert again.returncode == 0, again.stdout + again.stderr
    assert "db.tar: S3 no longer has its upload; beginning again" in again.stdout
    assert (
        subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=fake.in_bucket("in")).returncode == 0
    )


def test_a_half_written_part_record_is_sent_again(fake, home) -> None:
    (fake.dir / "parts_ok").write_text("2")
    assert send_in_parts(fake, home).returncode == 2
    (fake.dir / "parts_ok").unlink()
    with open(stage(fake) / ".uploads" / "db.tar", "a") as state:
        state.write('part 3 "etag-3" q1w2e3\n')  # a power cut mid-line

    again = send_in_parts(fake, home)

    assert again.returncode == 0, again.stdout + again.stderr
    assert parts_sent(fake).count(f"bucket/{fake.url.split('/', 3)[3]}/in/db.tar 3") == 1
    assert oct((stage(fake) / ".uploads").stat().st_mode & 0o777) == "0o700"


def test_a_stage_of_another_commit_is_not_carried_on(fake, home) -> None:
    (fake.dir / "parts_ok").write_text("2")
    assert send_in_parts(fake, home).returncode == 2
    (fake.dir / "parts_ok").unlink()
    (fake.dir / "head").write_text("b" * 40 + "\n")

    again = send_in_parts(fake, home)

    assert again.returncode == 2
    assert "was dumped at another commit or for other areas" in again.stderr
    assert sum(line.startswith("ship-db") for line in fake.calls().splitlines()) == 1


def with_area_files(home, *names: str) -> None:
    areas = home[0] / "src" / "config" / "areas"
    areas.mkdir(parents=True, exist_ok=True)
    for name in names:
        (areas / f"{name}.json").write_text("{}")


def test_send_with_areas_builds_them_and_leaves_the_live_env_alone(fake, home) -> None:
    """A trial of areas the live map does not serve yet (2026-12-24, the rest of Virginia, West
    Virginia and the Delmarva): --areas goes to the box in MANIFEST.txt; .env is not edited."""
    live, _ = home
    with open(live / ".env", "a") as env:
        env.write("RM_COVERAGE_AREAS=dc-baltimore,virginia\n")
    env_before = (live / ".env").read_text()
    with_area_files(home, "virginia", "virginia-rest", "west-virginia")

    done = send(fake, home, "--areas", "dc-baltimore,virginia,virginia-rest,west-virginia")

    assert done.returncode == 0, done.stderr
    manifest = (fake.in_bucket("in") / "MANIFEST.txt").read_text()
    assert "\nareas=dc-baltimore,virginia,virginia-rest,west-virginia\n" in manifest
    assert (live / ".env").read_text() == env_before


def test_send_with_areas_carries_on_only_with_the_same_areas(fake, home) -> None:
    with_area_files(home, "virginia-rest")
    assert send(fake, home, "--areas", "dc-baltimore,virginia-rest").returncode == 0

    same = send(fake, home, "--areas", "dc-baltimore,virginia-rest")
    assert same.returncode == 0, same.stderr
    assert "no new dump" in same.stdout + same.stderr
    other = send(fake, home)  # .env's areas: the home area alone

    assert other.returncode == 2
    assert "was dumped at another commit or for other areas" in other.stderr
    assert sum(line.startswith("ship-db") for line in fake.calls().splitlines()) == 1


@pytest.mark.parametrize(
    ("given", "said"),
    [
        ("dc-baltimore,atlantis", "has no src/config/areas/atlantis.json"),
        ("dc-baltimore,,virginia", "is not a comma-separated list"),
        ("virginia,dc-baltimore", "must start with dc-baltimore"),
        ("virginia", "must start with dc-baltimore"),
        ("dc-baltimore;virginia", "is not a comma-separated list"),
    ],
)
def test_send_refuses_areas_it_cannot_build(fake, home, given, said) -> None:
    with_area_files(home, "virginia")

    done = send(fake, home, "--areas", given)

    assert done.returncode == 2
    assert said in done.stderr
    assert not any(line.startswith("ship-db") for line in fake.calls().splitlines())


def test_send_with_sudo_refused_reads_and_sends_nothing(fake, home) -> None:
    (fake.dir / "sudo_refused").touch()

    done = send(fake, home)

    assert done.returncode == 2
    assert "Test 1 of 9: sudo, for reading and packing DATA_ROOT ... FAIL" in done.stderr
    assert "send-inputs: FAILED" in done.stderr
    assert "s3 cp" not in fake.calls()


def test_send_refuses_a_commit_that_is_not_pushed(fake, home) -> None:
    (fake.dir / "remote").write_text("")

    done = send(fake, home)

    assert done.returncode == 2 and "push it first" in done.stderr
    assert not fake.in_bucket("in").exists()


@pytest.mark.parametrize(
    "key", ["COVERAGE_POLYGON", "ROUTEMAKER_LIVE_SCHEMA", "ROUTEMAKER_STAGING_SCHEMA"]
)
def test_send_refuses_a_deployment_the_box_would_build_differently(fake, home, key) -> None:
    live, _ = home
    with (live / ".env").open("a") as env:
        env.write(f"{key}=custom-value\n")

    done = send(fake, home)

    assert done.returncode == 2 and key in done.stderr
    assert "custom-value" not in done.stdout + done.stderr, "only whether it is set is read"


def test_send_refuses_a_checkout_with_uncommitted_changes(fake, home) -> None:
    (fake.dir / "dirty").write_text(" M src/pipeline/run.py\n")

    done = send(fake, home)

    assert done.returncode == 2
    assert "uncommitted changes" in done.stderr
    assert not fake.in_bucket("in").exists()


def test_send_refuses_when_ship_data_makes_no_dump(fake, home) -> None:
    (fake.dir / "ship_db_fails").touch()

    done = send(fake, home)

    assert done.returncode == 2 and "no database dump" in done.stderr
    assert not fake.in_bucket("in").exists()


def test_send_refuses_a_reference_folder_missing_a_live_count_source(fake, home) -> None:
    """The v0.7.0 staging run was sent a folder without MDOT SHA's counts: 5,954 busy
    roads lost their count and their volume step-ups."""
    _, data = home
    (fake.dir / "live_sources").write_text("ddot\nmdot-sha\nvdot\n")
    (data / "reference" / "volume.json").write_text(
        '[{"id": "a", "agency": "vdot"}, {"id": "b", "agency":"ddot"}]'
    )

    done = send(fake, home)

    assert done.returncode == 2 and "no traffic counts from mdot-sha" in done.stderr
    assert not fake.in_bucket("in").exists()

    (data / "reference" / "volume.json").write_text(
        '[{"agency": "vdot"}, {"agency": "ddot"}, {"agency": "mdot-sha"}]'
    )
    assert send(fake, home).returncode == 0


def test_send_reads_count_agencies_across_both_files_one_line_and_empty(fake, home) -> None:
    """volume.json and roadway.json are one-line files of hundreds of MB (2026-12-24), read
    with Python, not `grep -o`: the agencies of both files count, and an empty file is none."""
    _, data = home
    (fake.dir / "live_sources").write_text("ddot\nmdot-sha\nvdot\n")
    (data / "reference" / "volume.json").write_text(
        '[{"id":"a","agency":"vdot"},{"agency":  "ddot", "n": 1}]' * 3
    )
    (data / "reference" / "roadway.json").write_text("")
    done = send(fake, home)
    assert done.returncode == 2 and "no traffic counts from mdot-sha, which" in done.stderr

    (data / "reference" / "roadway.json").write_text('{"agency": "mdot-sha"}')
    assert send(fake, home).returncode == 0

    (data / "reference" / "roadway.json").unlink()
    (data / "reference" / "roadway.json").mkdir()  # unreadable: refused, not read as none
    done = send(fake, home)
    assert done.returncode == 2 and "could not read the traffic-count agencies" in done.stderr


@pytest.mark.parametrize(
    "body, message",
    [
        (None, "agency-lts.json is missing or empty"),
        ("", "agency-lts.json is missing or empty"),
        ('[{"agency": "moco"}, {"agency": "ddot"}]', "no stress ratings from mdot-sha"),
    ],
)
def test_send_refuses_a_reference_folder_without_every_agencys_ratings(
    fake, home, body, message
) -> None:
    """v0.8.0 was built where agency-lts.json had never been installed; the box's rebuild
    now refuses such a folder, so the send refuses it first, before any upload."""
    _, data = home
    path = data / "reference" / "agency-lts.json"
    if body is None:
        path.unlink()
    else:
        path.write_text(body)

    done = send(fake, home)

    assert done.returncode == 2 and message in done.stderr
    assert not fake.in_bucket("in").exists()


@pytest.mark.parametrize("body", [None, ""])
def test_send_refuses_a_reference_folder_without_the_bikeshare_trips(fake, home, body) -> None:
    """The popular corridors' trip counts are optional to the rebuild, which only warns, as
    the Scenic layer's were; the send refuses a folder without them before any upload."""
    _, data = home
    path = data / "reference" / "bikeshare-trips.json"
    if body is None:
        path.unlink()
    else:
        path.write_text(body)

    done = send(fake, home)

    assert done.returncode == 2 and "bikeshare-trips.json is missing or empty" in done.stderr
    assert not fake.in_bucket("in").exists()


def test_the_sends_agency_list_is_the_approved_agencies() -> None:
    from routemaker.agency_lts import AGENCIES

    script = SEND.read_text()
    (line,) = [x for x in script.splitlines() if x.startswith("AGENCY_LTS_AGENCIES=(")]
    assert line.removeprefix("AGENCY_LTS_AGENCIES=(").rstrip(")").split() == list(AGENCIES)


@pytest.mark.parametrize(
    "body, message",
    [
        (None, "scenic.json is missing or empty"),
        ("", "scenic.json is missing or empty"),
        ('[{"id":"b","source":"md-byways"}]', "no lines from moco-rustic"),
    ],
)
def test_send_refuses_a_reference_folder_without_the_scenic_lines(
    fake, home, body, message
) -> None:
    """v0.8.0 was built where scenic.json had never been installed, so the Scenic layer had
    no Rustic Road; the send refuses such a folder before any upload."""
    _, data = home
    path = data / "reference" / "scenic.json"
    if body is None:
        path.unlink()
    else:
        path.write_text(body)

    done = send(fake, home)

    assert done.returncode == 2 and message in done.stderr
    assert not fake.in_bucket("in").exists()


def test_the_sends_scenic_list_is_the_scenic_sources() -> None:
    from routemaker.scenic import SOURCES

    script = SEND.read_text()
    (line,) = [x for x in script.splitlines() if x.startswith("SCENIC_SOURCES=(")]
    assert line.removeprefix("SCENIC_SOURCES=(").rstrip(")").split() == list(SOURCES)


def test_a_first_deployment_with_no_live_map_skips_the_count_check(fake, home) -> None:
    (fake.dir / "live_table").write_text("f\n")
    (fake.dir / "live_sources").write_text("mdot-sha\n")

    done = send(fake, home)

    assert done.returncode == 0, done.stderr
    assert "no live segment table here" in done.stdout


def test_a_database_that_does_not_answer_is_said_not_swallowed(fake, home) -> None:
    (fake.dir / "psql_fails").touch()

    done = send(fake, home)

    assert done.returncode == 2
    assert "psql: connection refused" in done.stderr and "is it running" in done.stderr
    assert not fake.in_bucket("in").exists()


def test_send_takes_another_reference_folder_only_with_the_live_builds_files(fake, home) -> None:
    _, data = home
    (data / "reference" / "agency").mkdir()
    (data / "reference" / "agency" / "layer.json").write_text("live layer")
    other = fake.root / "other-reference"
    (other / "agency").mkdir(parents=True)
    (other / "reference.file").write_text("an older copy")
    (other / "agency-lts.json").write_text(AGENCY_LTS)
    (other / "scenic.json").write_text(SCENIC)
    (other / "bikeshare-trips.json").write_text('{"stations":[],"pairs":[],"days":1}')
    (other / "agency" / "layer.json").write_text("live layer")

    done = send(fake, home, "--reference-dir", str(other))
    assert done.returncode == 2 and "reference.file differs from" in done.stderr

    (other / "reference.file").write_text("reference")
    (other / "agency" / "layer.json").write_text("an older layer")
    done = send(fake, home, "--reference-dir", str(other))
    assert done.returncode == 2 and "agency/layer.json differs from" in done.stderr, "recursive"

    (other / "agency" / "layer.json").unlink()
    done = send(fake, home, "--reference-dir", str(other))
    assert done.returncode == 2 and "has no agency/layer.json" in done.stderr

    (other / "agency" / "layer.json").write_text("live layer")
    (other / "volume.json").write_text("[]")
    done = send(fake, home, "--reference-dir", str(other))
    assert done.returncode == 0, done.stderr
    packed = subprocess.run(
        ["tar", "-tf", str(fake.in_bucket("in") / "reference.tar")], capture_output=True, text=True
    )
    assert {"reference/reference.file", "reference/volume.json"} <= {
        name.rstrip("/") for name in packed.stdout.split()
    }


def test_send_runs_git_with_the_checkout_marked_safe(fake, home) -> None:
    live, _ = home
    assert send(fake, home).returncode == 0
    gits = [line for line in fake.calls().splitlines() if line.startswith("git ")]
    assert gits and all(f"-c safe.directory={live} " in line for line in gits)


def test_send_refuses_a_stage_inside_data_root(fake, home) -> None:
    _, data = home
    done = send(fake, home, "--stage", str(data / "stage"))

    assert done.returncode == 2 and "inside DATA_ROOT" in done.stderr
    assert not (data / "stage").exists(), "refused before anything is written there"


@pytest.mark.parametrize(
    "url", ["s3://bucket", "https://bucket/x", "s3://bucket/transfer/Cloud_Run", "/tmp/x"]
)
def test_send_refuses_a_run_url_it_cannot_name_a_run_from(fake, home, url) -> None:
    live, _ = home
    done = fake.run(SEND, "--live-dir", str(live), url)

    assert done.returncode == 2


# --- box-rebuild.sh -------------------------------------------------------------------


def box(fake, *extra: str, **env: str):
    data = fake.root / "box" / "data"
    return fake.run(
        BOX,
        "--build-dir",
        str(fake.root / "box" / "build"),
        "--data-root",
        str(data),
        *extra,
        fake.url,
        **env,
    ), data


def built_tiles(data: Path) -> None:
    """The graphs the rebuild writes: on the box now, and again when the fake rebuild is fired
    (the restore clears the earlier runs' graphs before it)."""
    for root in (data / "tiles", data.parent / "built-tiles"):
        for variant in VARIANTS:
            build = root / variant / BUILD
            build.mkdir(parents=True, exist_ok=True)
            (build / "tiles.tar").write_text(variant)
            (build / "tiles" / "2").mkdir(parents=True, exist_ok=True)
            (build / "tiles" / "2" / "000.gph").write_text("packed in tiles.tar")


def test_the_box_runs_restore_rebuild_export_upload_and_powers_off(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("todo\ndoing\nsucceeded\n")
    built_tiles(fake.root / "box" / "data")

    done, data = box(fake)

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    order = [
        "compose build api rebuild",
        "compose down",
        "compose up -d --wait postgis",
        "pg_restore --list",
        "pg_restore --no-owner --no-privileges -U routemaker -d routemaker -L /tmp/cloud.use",
        "psql -U routemaker -d routemaker -q -1",
        "SET status = 'cancelled' WHERE status IN ('todo', 'doing')",
        "CHECKPOINT",
        "compose up -d rebuild",
        "run_rebuild_now --fresh",
        "ALTER SCHEMA live RENAME TO staging",
        "pg_dump -U routemaker -d routemaker -Fc -n staging",
        "out/SHA256SUMS",
        "sudo poweroff",
    ]
    positions = [calls.index(step) for step in order]
    assert positions == sorted(positions), f"steps out of order:\n{calls}"
    assert "createdb" not in calls, "the fresh volume's database, with its postgis extensions"
    blanked = (fake.dir / "blanked.sql").read_text()
    assert blanked.startswith("COPY public.override (id,osm_way_id,created_by_id) FROM stdin")
    assert "setval(pg_get_serial_sequence('public.override', 'id')" in blanked
    assert " SCHEMA - public " not in (fake.dir / "cloud.use").read_text()
    run_in = fake.root / "home" / "cloud-runs" / "cloud-20261011" / "in"
    assert (run_in / "db.tar").exists() and not (run_in / "db").exists(), (
        "this run's dump is kept; only its unpacked copy goes"
    )

    out = fake.in_bucket("out")
    names = {p.name for p in out.iterdir()}
    assert {f"tiles-{v}.tar" for v in VARIANTS} <= names
    assert {"staging.dump", "MANIFEST.txt", "SHA256SUMS"} <= names
    manifest = (out / "MANIFEST.txt").read_text()
    sent = (fake.in_bucket("in") / "MANIFEST.txt").read_text()
    read_at = re.search(r"^read_at=(\S+)$", sent, re.M).group(1)
    assert f"build={BUILD}" in manifest and f"read_at={read_at}" in manifest
    upload = [
        line for line in (fake.dir / "s3-order.log").read_text().splitlines() if "/out/" in line
    ]
    assert upload[-1].endswith("out/SHA256SUMS")
    assert subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=out).returncode == 0

    env = (fake.root / "box" / "build" / ".env").read_text()
    assert "change-me" not in "".join(
        line
        for line in env.splitlines()
        if line.startswith(
            ("PGPASSWORD", "DJANGO_SECRET_KEY", "KEY_ENCRYPTION_KEY", "BOT_INTERNAL_SECRET")
        )
    ), "the box gets its own secrets"
    assert "WEEKLY_REBUILD_PAUSED=1" in env and f"DATA_ROOT={data}" in env
    override = (fake.root / "box" / "build" / "compose.override.yaml").read_text()
    assert "memory: 44G" in override
    assert 'REBUILD_MAX_ATTEMPTS: "2"' in override, "two attempts of the job at most"


def test_a_run_new_to_the_box_passes_its_checks_before_anything_is_fetched(fake, home) -> None:
    """The other tests send from the box's own folder; on a real box no input is there yet."""
    assert send(fake, home).returncode == 0
    shutil.rmtree(fake.root / "home" / "cloud-runs")

    done, _ = box(fake, "--preflight-only")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "BOX PREFLIGHT: ALL" in done.stdout


def _box_settings(fake, home, mem_kib: int, cpus: int, *extra: str, **more: str):
    import yaml

    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")
    meminfo = fake.root / "meminfo"
    meminfo.write_text(f"MemTotal:       {mem_kib} kB\nMemFree:        1 kB\n")
    done, _ = box(fake, *extra, CLOUD_MEMINFO=str(meminfo), CLOUD_NPROC=str(cpus), **more)
    assert done.returncode == 0, done.stdout + done.stderr
    build = fake.root / "box" / "build"
    override = yaml.safe_load((build / "compose.override.yaml").read_text())
    env = dict(
        line.split("=", 1) for line in (build / ".env").read_text().splitlines() if "=" in line
    )
    return override, env


def _pg_flags(override) -> dict[str, str]:
    command = override["services"]["postgis"]["command"]
    return dict(
        item.split("=", 1) for prev, item in zip(command, command[1:], strict=False) if prev == "-c"
    )


def test_the_box_gives_each_attempt_its_whole_wait_past_the_backup_window(fake, home) -> None:
    """The box has no nightly backup, so its budget is not held to 23 hours: an attempt gets
    as long as box-rebuild.sh waits (--deadline-hours), not the 8-hour default that dropped
    a long prep with no checkpoint."""
    _, env = _box_settings(fake, home, 64 * 1024 * 1024, 8)
    assert env["REBUILD_ON_CLOUD_BOX"] == "1"
    assert env["REBUILD_TIMEOUT_S"] == str(24 * 3600)


def test_a_longer_deadline_is_a_longer_budget_up_to_thirty_days(fake, home) -> None:
    _, env = _box_settings(fake, home, 64 * 1024 * 1024, 8, "--deadline-hours", "100")
    assert env["REBUILD_TIMEOUT_S"] == str(100 * 3600)


@pytest.mark.parametrize("hours", ["0", "721", "1000", "x"])
def test_a_deadline_past_thirty_days_is_refused(fake, home, hours) -> None:
    done, _ = box(fake, "--deadline-hours", hours)
    assert done.returncode == 2 and "from 1 to 720" in done.stderr


def test_postgis_on_the_box_is_sized_from_its_memory_and_keeps_the_logging_settings(
    fake, home
) -> None:
    import yaml

    # A box of exactly 64 GiB with the 44G rebuild cap: 64 - 44 - 2 = 18 GiB for PostGIS (a
    # real r7i.2xlarge reports a little less, so about 16 GiB).
    override, _ = _box_settings(fake, home, 64 * 1024 * 1024, 8)
    postgis = override["services"]["postgis"]
    base = yaml.safe_load((REPO / "compose.yaml").read_text())["services"]["postgis"]
    command = postgis["command"]
    assert command[: len(base["command"])] == base["command"], (
        "the override's command replaces the base one: its logging settings come first"
    )
    flags = _pg_flags(override)
    assert flags == {
        **_pg_flags({"services": {"postgis": base}}),
        "shared_buffers": "4608MB",
        "maintenance_work_mem": "1152MB",
        "max_parallel_maintenance_workers": "4",
        "synchronous_commit": "off",
        "max_wal_size": "8GB",
        "checkpoint_timeout": "30min",
    }
    assert "fsync" not in flags and "work_mem" not in flags, "nothing that risks the data or a plan"
    assert postgis["deploy"]["resources"]["limits"] == {"memory": "18432M", "cpus": "8"}
    assert override["services"]["rebuild"]["deploy"]["resources"]["limits"]["memory"] == "44G"
    assert "-j 4 /cloud-in/db/routemaker.dump" in fake.calls(), "a job per vCPU, at most 4"
    assert "cat > /tmp/cloud.dump" not in fake.calls(), "no second copy of the dump"
    run_in = fake.root / "home" / "cloud-runs" / "cloud-20261011" / "in"
    assert postgis["volumes"] == [f"{run_in}:/cloud-in:ro"]


def test_the_box_turns_up_the_parallel_stages_in_its_env(fake, home) -> None:
    """Our default (unmeasured), only on the box: beside REBUILD_TILE_CONCURRENCY."""
    _, env = _box_settings(fake, home, 64 * 1024 * 1024, 8)
    assert env["REBUILD_GRAPH_PARALLELISM"] == "2"
    assert env["REBUILD_CONFLATION_WORKERS"] == "2"
    assert env["REBUILD_EXTRACT_WRITERS"] == "2"
    assert env["REBUILD_TILE_CONCURRENCY"] == "4"


@pytest.mark.parametrize(
    ("gib", "cpus", "cap", "graphs", "conflation", "writers"),
    [
        (128, 16, "96G", "4", "2", "2"),
        (128, 8, "96G", "2", "2", "2"),  # the vCPUs are the limit
        (256, 32, "192G", "8", "4", "4"),
        (64, 16, "44G", "2", "2", "2"),  # the memory is
        (64, 8, "20480M", "2", "2", "2"),
    ],
)
def test_a_larger_box_turns_the_parallel_stages_up_further(
    fake, home, gib, cpus, cap, graphs, conflation, writers
) -> None:
    _, env = _box_settings(fake, home, gib * 1024 * 1024, cpus, "--rebuild-memory", cap)
    assert env["REBUILD_GRAPH_PARALLELISM"] == graphs
    assert env["REBUILD_CONFLATION_WORKERS"] == conflation
    assert env["REBUILD_EXTRACT_WRITERS"] == writers


def test_the_parallel_stages_take_options(fake, home) -> None:
    _, env = _box_settings(
        fake,
        home,
        64 * 1024 * 1024,
        8,
        "--graph-parallelism",
        "3",
        "--conflation-workers",
        "6",
        "--extract-writers",
        "1",
    )
    assert env["REBUILD_GRAPH_PARALLELISM"] == "3"
    assert env["REBUILD_CONFLATION_WORKERS"] == "6"
    assert env["REBUILD_EXTRACT_WRITERS"] == "1"


@pytest.mark.parametrize(
    "option", ["--graph-parallelism", "--conflation-workers", "--extract-writers"]
)
def test_a_parallel_setting_must_be_a_whole_number(fake, home, option) -> None:
    done, _ = box(fake, option, "0")
    assert done.returncode == 2 and option in done.stderr


def test_a_deadline_past_a_day_sets_the_power_off_past_the_launchers(fake, home) -> None:
    """The launcher's dead-man power-off is 48 hours at most; a longer run re-arms it."""
    _box_settings(fake, home, 64 * 1024 * 1024, 8, "--deadline-hours", "100")
    assert f"sudo shutdown -P +{(100 + 6) * 60} " in fake.calls()


def test_a_one_day_deadline_leaves_the_launchers_power_off(fake, home) -> None:
    _box_settings(fake, home, 64 * 1024 * 1024, 8)
    assert "shutdown -P" not in fake.calls()


def test_a_memory_cap_that_leaves_postgis_no_room_is_refused_before_anything(fake, home) -> None:
    # 32 GB (m7i.2xlarge): the 44G default does not fit beside PostGIS's 4G and the system's 2G;
    # the box used to start the rebuild over-committed and fail hours later.
    assert send(fake, home).returncode == 0
    (fake.dir / "meminfo").write_text(f"MemTotal:       {32 * 1000 * 1000} kB\n")
    (fake.dir / "calls.log").unlink()

    done, _ = box(fake)

    assert done.returncode == 2
    assert "Test 7 of 9: the rebuild's memory cap (44G) leaves PostGIS its 4G" in done.stderr
    assert "--rebuild-memory" in done.stderr and "31250 MiB" in done.stderr
    # "docker compose", not "compose": a logged PATH may name a folder such as PHP's composer.
    calls = fake.calls().replace("docker compose version", "")  # only asks whether it is there
    assert "--recursive" not in calls and "docker compose" not in calls, "nothing done"


def test_on_a_small_box_postgis_settings_fit_what_the_cap_leaves(fake, home) -> None:
    # 32 GB with a 24G cap: 31250 - 24576 - 2048 = 4626 MiB for PostGIS.
    override, _ = _box_settings(fake, home, 32 * 1000 * 1000, 2, "--rebuild-memory", "24G")
    flags = _pg_flags(override)
    assert override["services"]["postgis"]["deploy"]["resources"]["limits"]["memory"] == "4626M"
    assert flags["shared_buffers"] == "1156MB" and flags["maintenance_work_mem"] == "289MB"
    assert flags["max_parallel_maintenance_workers"] == "1"
    assert "-j 2 /cloud-in/db/routemaker.dump" in fake.calls(), "a job per vCPU"


def test_a_failed_rebuild_saves_its_log_uploads_nothing_and_powers_off(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("doing\nfailed\n")

    done, _ = box(fake)

    assert done.returncode == 1
    assert "ended failed" in done.stdout
    assert "sudo poweroff" in fake.calls()
    assert not fake.in_bucket("out").exists()
    [log] = (fake.root / "home" / "cloud-runs" / "cloud-20261011").glob("rebuild-*.log.gz")
    # Sent before the power-off, to be read from home without starting the box.
    assert (fake.in_bucket("failed") / log.name).read_bytes() == log.read_bytes()
    order = fake.calls()
    assert order.index(f"failed/{log.name}") < order.index("sudo poweroff")


def test_after_a_reclaim_it_carries_on_and_unwedges_the_job_the_dead_worker_held(
    fake, home
) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("doing\nfailed\n")
    box(fake, "--no-stop")
    assert "poweroff" not in fake.calls(), "--no-stop keeps the box up"
    (fake.dir / "calls.log").unlink()

    # The box came back: the state says fired, and the job is `doing` with no worker.
    state = fake.root / "home" / "cloud-runs" / "cloud-20261011" / "state"
    (state / "wait.done").unlink(missing_ok=True)
    (fake.dir / "job_status").write_text("doing\ndoing\nsucceeded\n")
    built_tiles(fake.root / "box" / "data")
    done, _ = box(fake)

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    assert "pg_restore" not in calls and "compose build" not in calls, "done steps are skipped"
    assert "run_rebuild_now" not in calls, "the same job, not a second rebuild"
    assert "unwedge_job 7" in calls


def boot_lines(fake) -> list[str]:
    tab = fake.dir / "crontab"
    lines = tab.read_text().splitlines() if tab.exists() else []
    return [line for line in lines if line.endswith("# rm-box-rebuild")]


def test_a_run_under_way_carries_itself_on_after_a_reboot_and_the_line_goes_at_its_end(
    fake, home
) -> None:
    # The owner, 2026-11-30: a reclaimed box sat idle all night because no watcher at
    # home was started. The box carries its own run on.
    assert send(fake, home).returncode == 0
    (fake.dir / "crontab").write_text("@daily something-else\n")
    (fake.dir / "job_status").write_text("doing\n" * 200)
    data = fake.root / "box" / "data"
    proc = subprocess.Popen(
        [
            "bash",
            str(BOX),
            "--build-dir",
            str(fake.root / "box" / "build"),
            "--data-root",
            str(data),
            "--refire",
            "--fresh",
            "--beta-bundle",
            fake.url,
        ],
        env={**fake.env, "CLOUD_POLL_S": "1"},
        cwd=fake.root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        for _ in range(200):
            # the job's first poll comes after `mark fire`, so the signal lands in the wait
            if "FROM procrastinate_jobs WHERE id" in fake.calls() and boot_lines(fake):
                break
            time.sleep(0.1)
        [line] = boot_lines(fake)
        assert line.startswith("@reboot ") and "--from-boot" in line and fake.url in line
        assert "--beta-bundle" in line and "--refire" not in line, "never a second job"
        assert "--fresh" not in line
        # The box shuts down under the script (a spot reclaim): the line stays.
        proc.send_signal(signal.SIGTERM)
        said = "\n".join(proc.communicate(timeout=30))
    finally:
        proc.kill()
    assert boot_lines(fake), f"a shutdown is not the run's end: {said[-3000:]}"
    assert "@daily something-else" in (fake.dir / "crontab").read_text()
    assert "poweroff" not in fake.calls() and not fake.in_bucket("failed").exists()

    # Back up: the @reboot run carries the same job on and, at its end, drops the line.
    (fake.dir / "calls.log").unlink()
    (fake.dir / "job_status").write_text("doing\nsucceeded\n")
    built_tiles(data)
    done, _ = box(fake, "--from-boot")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "run_rebuild_now" not in fake.calls(), "the same job, not a second rebuild"
    assert boot_lines(fake) == []
    assert "@daily something-else" in (fake.dir / "crontab").read_text()


@pytest.fixture
def spot_notice():
    """Instance metadata with AWS's spot interruption notice up: the box is being taken back."""
    import http.server
    import threading

    class Imds(http.server.BaseHTTPRequestHandler):
        def do_PUT(self):  # noqa: N802
            self._answer(b"token")

        def do_GET(self):  # noqa: N802
            if self.path.endswith("/spot/instance-action"):
                self._answer(b'{"action": "stop"}')
            else:
                self.send_error(404)

        def _answer(self, body: bytes) -> None:
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Imds)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def _schedule_own_power_off(fake, seconds_from_now: int) -> None:
    usec = (int(time.time()) + seconds_from_now) * 1_000_000
    (fake.dir / "shutdown-scheduled").write_text(f"USEC={usec}\nWARN_WALL=1\nMODE=poweroff\n")


def _failing_export(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    (fake.dir / "builds").write_text("0 \n")  # the database went away under the export


def test_a_shutdown_under_the_export_is_carried_on_not_failed(fake, home, spot_notice) -> None:
    """A reclaim stops Docker before (or instead of) signalling the script: a step fails while
    the box goes down. That is not a failed run: the line, the state and the box are left."""
    _failing_export(fake, home)
    _schedule_own_power_off(fake, 3600)  # the dead-man power-off, not due yet

    done, _ = box(fake, CLOUD_IMDS=spot_notice)

    assert done.returncode != 0
    assert "AWS is taking the box back" in done.stderr
    assert boot_lines(fake), "the @reboot line carries the run on"
    assert "poweroff" not in fake.calls() and not fake.in_bucket("failed").exists()
    state = fake.root / "home" / "cloud-runs" / "cloud-20261011" / "state"
    assert not (state / "failed.done").exists() and not (state / "export.done").exists()
    assert (state / "wait.done").exists(), "it carries on from the export"


def test_the_same_failure_with_the_box_up_is_a_failed_run(fake, home) -> None:
    _failing_export(fake, home)

    done, _ = box(fake)

    assert done.returncode != 0 and boot_lines(fake) == []
    assert "sudo poweroff" in fake.calls() and fake.in_bucket("failed").exists()


def test_the_box_s_own_power_off_coming_due_is_a_failed_run(fake, home, spot_notice) -> None:
    """The dead-man power-off is the run's time being up: the run ends as failed, its line
    goes, and it is not carried on when the box is next started."""
    _failing_export(fake, home)
    _schedule_own_power_off(fake, -5)

    done, _ = box(fake, CLOUD_IMDS=spot_notice)

    assert done.returncode != 0 and "AWS is taking the box back" not in done.stderr
    assert boot_lines(fake) == [] and fake.in_bucket("failed").exists()


def test_a_sigterm_from_the_box_s_own_power_off_is_a_failed_run(fake, home) -> None:
    assert send(fake, home).returncode == 0
    _schedule_own_power_off(fake, -5)
    reclaimed_mid_run(fake)
    assert boot_lines(fake) == []
    assert fake.in_bucket("failed").exists()


def test_a_failed_rebuild_drops_its_reboot_line(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("doing\nfailed\n")
    done, _ = box(fake)
    assert done.returncode == 1
    assert boot_lines(fake) == []


def test_a_reboot_for_another_run_leaves_the_box_and_its_line_to_it(fake, home) -> None:
    assert send(fake, home).returncode == 0
    other = "s3://bucket/rebuild-checkpoints/transfer/cloud-other"
    (fake.dir / "crontab").write_text(f"@reboot bash box-rebuild.sh {other} # rm-box-rebuild\n")
    (fake.dir / "launch-marker").write_text(f"1764000000 {other}\n")
    (fake.dir / "calls.log").unlink(missing_ok=True)
    done, _ = box(fake, "--from-boot")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "leaving it to that run" in done.stdout
    assert "docker" not in fake.calls() and "compose" not in fake.calls()
    assert boot_lines(fake) == [f"@reboot bash box-rebuild.sh {other} # rm-box-rebuild"]


def reclaimed_mid_run(fake, until="FROM procrastinate_jobs WHERE id") -> None:
    """A run fired and waiting on its job, stopped by a shutdown's SIGTERM once `until` is in
    the calls (or is true)."""
    reached = until if callable(until) else lambda: until in fake.calls()
    (fake.dir / "job_status").write_text("doing\n" * 200)
    data = fake.root / "box" / "data"
    proc = subprocess.Popen(
        [
            "bash",
            str(BOX),
            "--build-dir",
            str(fake.root / "box" / "build"),
            "--data-root",
            str(data),
            fake.url,
        ],
        env={**fake.env, "CLOUD_POLL_S": "1"},
        cwd=fake.root,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(200):
            # the job's first poll comes after `mark fire`, so the signal lands in the wait
            if reached() and boot_lines(fake):
                break
            time.sleep(0.1)
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=30)
    finally:
        proc.kill()


def test_the_reboot_line_itself_runs_under_sh_and_carries_the_run_on(fake, home) -> None:
    assert send(fake, home).returncode == 0
    reclaimed_mid_run(fake)
    [line] = boot_lines(fake)
    (fake.dir / "calls.log").unlink()
    (fake.dir / "job_status").write_text("doing\nsucceeded\n")
    built_tiles(fake.root / "box" / "data")
    command = line.removeprefix("@reboot ").removesuffix(" # rm-box-rebuild")
    subprocess.run(["sh", "-c", command], env=fake.env, cwd="/", timeout=60, check=True)
    log = (fake.root / "home" / "cloud-rebuild.log").read_text()
    assert "came back up" in log and "done: build" in log, log
    assert "run_rebuild_now" not in fake.calls()
    assert boot_lines(fake) == []
    # carried on: the disk check was made when the inputs were fetched, and says so
    assert "Test 5 of 9: room on the box's disk for this run" in log
    assert "... SKIPPED (its inputs were fetched before; carrying the run on)" in log


def test_a_launchers_command_waits_for_the_copy_that_carries_the_same_run_on(fake, home) -> None:
    assert send(fake, home).returncode == 0
    runs = fake.root / "home" / "cloud-runs"
    runs.mkdir(parents=True, exist_ok=True)
    (runs / ".box-rebuild.run").write_text(fake.url + "\n")
    holder = subprocess.Popen(["flock", str(runs / ".box-rebuild.lock"), "sleep", "3"])
    try:
        time.sleep(0.5)
        (fake.dir / "job_status").write_text("doing\nsucceeded\n")
        built_tiles(fake.root / "box" / "data")
        done, _ = box(fake)
    finally:
        holder.wait(timeout=30)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "waiting for it to end" in done.stdout


def test_a_waiting_launcher_does_not_put_back_the_line_of_a_run_that_ended(fake, home) -> None:
    assert send(fake, home).returncode == 0
    runs = fake.root / "home" / "cloud-runs"
    state = runs / "cloud-20261011" / "state"
    state.mkdir(parents=True, exist_ok=True)
    (runs / ".box-rebuild.run").write_text(fake.url + "\n")
    # The holder uploads the result and lets go of the lock.
    holder = subprocess.Popen(
        [
            "flock",
            str(runs / ".box-rebuild.lock"),
            "sh",
            "-c",
            f"sleep 2; touch {state}/upload.done",
        ]
    )
    try:
        time.sleep(0.5)
        done, _ = box(fake)
    finally:
        holder.wait(timeout=30)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "finished this run" in done.stdout
    assert boot_lines(fake) == []


def test_a_reboot_copy_that_loses_the_lock_leaves_the_line_alone(fake, home) -> None:
    assert send(fake, home).returncode == 0
    runs = fake.root / "home" / "cloud-runs"
    runs.mkdir(parents=True, exist_ok=True)
    (runs / ".box-rebuild.run").write_text(fake.url + "\n")
    line = f"@reboot bash box-rebuild.sh {fake.url} # rm-box-rebuild"
    (fake.dir / "crontab").write_text(line + "\n")
    holder = subprocess.Popen(["flock", str(runs / ".box-rebuild.lock"), "sleep", "5"])
    try:
        time.sleep(0.5)
        done, _ = box(fake, "--from-boot")
    finally:
        holder.kill()
    assert done.returncode == 2 and "already running" in done.stderr
    assert boot_lines(fake) == [line]
    assert "poweroff" not in fake.calls()


def test_a_reboot_where_docker_never_starts_powers_off_and_keeps_the_line(fake, home) -> None:
    assert send(fake, home).returncode == 0
    line = f"@reboot bash box-rebuild.sh {fake.url} # rm-box-rebuild"
    (fake.dir / "crontab").write_text(line + "\n")
    (fake.dir / "docker_info_fails").write_text("")
    data = fake.root / "box" / "data"
    done = fake.run(
        BOX,
        "--build-dir",
        str(fake.root / "box" / "build"),
        "--data-root",
        str(data),
        "--from-boot",
        fake.url,
        CLOUD_BOOT_WAIT_S="5",
    )
    assert done.returncode == 2
    assert "sudo poweroff" in fake.calls()
    assert boot_lines(fake) == [line]


def test_the_box_refuses_a_folder_whose_upload_did_not_finish(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.in_bucket("in") / "SHA256SUMS").unlink()

    done, _ = box(fake)

    assert done.returncode == 2 and "no SHA256SUMS" in done.stderr
    assert "poweroff" not in fake.calls(), "a failure before the rebuild leaves the box up"


def test_a_resumed_run_refuses_inputs_sent_again_since_it_fetched(fake, home) -> None:
    # Review pipeline-7: once fetched, the bucket's checksums were never read again.
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("doing\nfailed\n")
    box(fake, "--no-stop")
    sums = fake.in_bucket("in") / "SHA256SUMS"
    sums.write_text(sums.read_text() + "0" * 64 + "  another.tar\n")

    done, _ = box(fake)

    assert done.returncode == 2 and "other inputs than this run fetched" in done.stderr


def test_the_box_refuses_a_file_that_does_not_match_its_checksum(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.in_bucket("in") / "reference.tar").write_text("tampered")

    done, _ = box(fake)

    assert done.returncode == 2 and "does not match" in done.stderr


def test_a_swap_that_did_not_finish_on_the_box_is_not_exported(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    (fake.dir / "builds").write_text(f"2 {BUILD}\n")

    done, _ = box(fake)

    assert done.returncode == 2 and "more than one build" in done.stderr
    assert not fake.in_bucket("out").exists()
    assert "sudo poweroff" in fake.calls(), "after the rebuild is fired, any failure powers off"


def test_a_job_that_never_finishes_is_given_up_on_and_the_box_powers_off(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("doing\n")

    done, _ = (
        fake.run(
            BOX,
            "--build-dir",
            str(fake.root / "box" / "build"),
            "--data-root",
            str(fake.root / "box" / "data"),
            fake.url,
            CLOUD_DEADLINE_S="1",
        ),
        None,
    )

    assert done.returncode == 1 and "giving up" in done.stdout
    assert "sudo poweroff" in fake.calls()
    assert not fake.in_bucket("out").exists()


def test_a_finished_run_deletes_older_runs_dumps_and_keeps_its_own(fake, home) -> None:
    """The owner's rule (2026-10-16): the newest run's dump stays on the box and in S3; an
    older run's goes, in both places, once a newer run has succeeded. Its other files stay in
    S3; on the box its inputs' tars, result and beta bundle go too, or the disk fills."""
    transfer = fake.bucket / "bucket" / "rebuild-checkpoints" / "transfer"
    old_s3 = transfer / "cloud-20261001" / "in"
    old_s3.mkdir(parents=True)
    for name in ("db.tar", "routemaker-20261001T070000Z.dump", "reference.tar"):
        (old_s3 / name).write_text("old")
    # An older run (its read_at) that finished: its result is in out/.
    (old_s3 / "MANIFEST.txt").write_text("read_at=20261001T070000Z\n")
    (old_s3.parent / "out").mkdir()
    (old_s3.parent / "out" / "SHA256SUMS").write_text("x\n")
    old_box = fake.root / "home" / "cloud-runs" / "cloud-20261001" / "in"
    old_box.mkdir(parents=True)
    for name in ("routemaker-20261001T070000Z.dump", "reference.tar", "MANIFEST.txt"):
        (old_box / name).write_text("read_at=20261001T070000Z\n")
    for part in ("out", "beta"):
        (old_box.parent / part).mkdir()
        (old_box.parent / part / "tiles-standard.tar").write_text("old")
    assert send(fake, home).returncode == 0

    (fake.dir / "job_status").write_text("failed\n")
    assert box(fake, "--no-stop")[0].returncode == 1
    assert (old_s3 / "db.tar").exists() and (
        old_box / "routemaker-20261001T070000Z.dump"
    ).exists(), "a failed run deletes nothing"

    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")
    done, _ = box(fake, "--refire")

    assert done.returncode == 0, done.stdout + done.stderr
    assert sorted(p.name for p in old_s3.iterdir()) == ["MANIFEST.txt", "reference.tar"]
    assert sorted(p.name for p in old_box.iterdir()) == ["MANIFEST.txt"]
    assert not (old_box.parent / "out").exists() and not (old_box.parent / "beta").exists()
    assert (fake.in_bucket("in") / "db.tar").exists()
    assert (fake.root / "home" / "cloud-runs" / "cloud-20261011" / "in" / "db.tar").exists()


def test_an_older_finished_runs_bulk_goes_before_the_build_and_its_dump_after(fake, home) -> None:
    """Build memory 2026-12-22 (disk): an older finished run's result, beta bundle and inputs'
    tars on the box (all in S3) go before this run's build writes its own, so the disk is not
    fullest with two runs on it; its dump stays until this run has finished, and a run that
    fails keeps it."""
    transfer = fake.bucket / "bucket" / "rebuild-checkpoints" / "transfer"
    old_s3 = transfer / "cloud-20261001" / "in"
    old_s3.mkdir(parents=True)
    (old_s3 / "db.tar").write_text("old")
    (old_s3 / "MANIFEST.txt").write_text("read_at=20261001T070000Z\n")
    (old_s3.parent / "out").mkdir()
    (old_s3.parent / "out" / "SHA256SUMS").write_text("x\n")
    old_box = fake.root / "home" / "cloud-runs" / "cloud-20261001"
    (old_box / "in").mkdir(parents=True)
    for name in ("db.tar", "reference.tar"):
        (old_box / "in" / name).write_text("old")
    (old_box / "in" / "MANIFEST.txt").write_text("read_at=20261001T070000Z\n")
    for part in ("out", "beta", "extras"):
        (old_box / part).mkdir()
        (old_box / part / "tiles-standard.tar").write_text("old")
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("failed\n")

    done, _ = box(fake, "--no-stop")

    assert done.returncode == 1
    assert sorted(p.name for p in (old_box / "in").iterdir()) == ["MANIFEST.txt", "db.tar"]
    assert not any((old_box / part).exists() for part in ("out", "beta", "extras"))
    assert (old_s3 / "db.tar").exists(), "the dumps wait for a finished run"
    out = done.stdout
    assert out.index("deleting an earlier run's files on the box") < out.index("fetching")


def test_the_restore_clears_earlier_runs_graphs_but_a_refire_keeps_this_runs(fake, home) -> None:
    """Build memory 2026-12-22 (disk): the box serves nothing and a new run fires --fresh, so
    the last run's graphs (17.5 GB on 2026-12-18) go with its database at the restore; a
    --refire, which resumes this run's finished graphs, never clears them."""
    data = fake.root / "box" / "data"
    old = data / "tiles" / "standard" / "20261001T070000Z"
    old.mkdir(parents=True)
    (old / "tiles.tar").write_text("old")
    (data / "tiles" / "standard" / "previous").symlink_to(old.name)
    schedule = data / "tiles" / "transit" / "transit-schedule.json"
    packs = data / "tiles" / "offline-packs" / "manifest.json"
    for kept in (schedule, packs):
        kept.parent.mkdir(parents=True)
        kept.write_text("{}")
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("failed\n")
    built_tiles(data)

    assert box(fake, "--no-stop")[0].returncode == 1
    assert not old.exists() and not (data / "tiles" / "standard" / "previous").is_symlink()
    assert schedule.is_file() and packs.is_file(), "the beta step stages these from tiles/"
    mine = data / "tiles" / "standard" / BUILD / "tiles.tar"
    assert mine.is_file(), "the graphs this run's rebuild wrote"

    (fake.dir / "job_status").write_text("succeeded\n")
    (data.parent / "built-tiles").rename(data.parent / "built-tiles-not-again")
    done, _ = box(fake, "--refire")

    assert done.returncode == 0, done.stdout + done.stderr
    assert mine.is_file(), "a refire resumes the graphs this run finished"


def test_a_newer_runs_dump_and_a_waiting_runs_inputs_are_never_pruned(fake, home) -> None:
    """Review round 2, S2: a run newer than this one (its read_at) keeps its dump, finished or
    not, and an older run that has not finished (inputs sent, never built) keeps its inputs."""
    transfer = fake.bucket / "bucket" / "rebuild-checkpoints" / "transfer"
    runs = fake.root / "home" / "cloud-runs"
    kept = {"cloud-20991231": "20991231T000000Z", "cloud-20261002": "20261002T070000Z"}
    for name, read_at in kept.items():
        s3_in = transfer / name / "in"
        s3_in.mkdir(parents=True)
        (s3_in / "db.tar").write_text("dump")
        (s3_in / "MANIFEST.txt").write_text(f"read_at={read_at}\n")
    # The newer one has finished, on the box and in S3; the older one is still waiting.
    (transfer / "cloud-20991231" / "out").mkdir()
    (transfer / "cloud-20991231" / "out" / "SHA256SUMS").write_text("x\n")
    newer_box = runs / "cloud-20991231"
    (newer_box / "in").mkdir(parents=True)
    (newer_box / "state").mkdir()
    (newer_box / "in" / "db.tar").write_text("dump")
    (newer_box / "in" / "MANIFEST.txt").write_text("read_at=20991231T000000Z\n")
    (newer_box / "state" / "upload.done").write_text("x\n")
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")

    done, _ = box(fake)

    assert done.returncode == 0, done.stdout + done.stderr
    for name in kept:
        assert (transfer / name / "in" / "db.tar").exists(), name
    assert (newer_box / "in" / "db.tar").exists()
    assert "keeping run cloud-20991231's dump: it is not older" in done.stdout
    assert "keeping run cloud-20261002's dump: that run has no uploaded result" in done.stdout


def test_an_older_failed_run_keeps_its_dump_and_fetches_its_tars_again(fake, home) -> None:
    """A failed run is built again with --refire from the same inputs: only a run whose result
    was uploaded loses its dump. Its other inputs' tars on the box are a copy of S3's (and this
    run's restore replaces what they built), so they go before this run fetches (2026-12-22:
    room); it fetches them again if it is carried on."""
    transfer = fake.bucket / "bucket" / "rebuild-checkpoints" / "transfer"
    s3_in = transfer / "cloud-20261002" / "in"
    s3_in.mkdir(parents=True)
    (s3_in / "db.tar").write_text("dump")
    (s3_in / "MANIFEST.txt").write_text("read_at=20261002T070000Z\n")
    (transfer / "cloud-20261002" / "failed").mkdir()
    (transfer / "cloud-20261002" / "failed" / "rebuild.log").write_text("x\n")
    old_box = fake.root / "home" / "cloud-runs" / "cloud-20261002"
    (old_box / "in").mkdir(parents=True)
    (old_box / "state").mkdir()
    for name in ("db.tar", "reference.tar"):
        (old_box / "in" / name).write_text("x")
    (old_box / "in" / "MANIFEST.txt").write_text("read_at=20261002T070000Z\n")
    (old_box / "state" / "failed.done").write_text("x\n")
    (old_box / "state" / "fetch.done").write_text("x\n")
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")

    done, _ = box(fake)

    assert done.returncode == 0, done.stdout + done.stderr
    assert (s3_in / "db.tar").exists()
    assert sorted(p.name for p in (old_box / "in").iterdir()) == ["MANIFEST.txt", "db.tar"]
    assert not (old_box / "state" / "fetch.done").exists(), "carried on, it fetches them again"
    assert done.stdout.index(f"{old_box}/in/reference.tar") < done.stdout.index("fetching")


def test_a_box_without_docker_fails_its_own_checks(fake, home) -> None:
    assert send(fake, home).returncode == 0

    done, _ = box(fake, "--preflight-only", CLOUD_DOCKER=str(fake.root / "no-docker"))

    assert done.returncode != 0
    assert "box-rebuild: Docker or its Compose is not installed" in done.stderr


def built_not_uploaded(fake, *steps: str) -> Path:
    """An earlier run on the box whose build finished and whose result is not in S3."""
    old_box = fake.root / "home" / "cloud-runs" / "cloud-20261002"
    for folder in ("in", "state", "out"):
        (old_box / folder).mkdir(parents=True)
    for name in ("in/db.tar", "in/reference.tar", "out/tiles-standard.tar"):
        (old_box / name).write_text("x")
    (old_box / "in" / "MANIFEST.txt").write_text("read_at=20261002T070000Z\n")
    for name in steps:
        (old_box / "state" / f"{name}.done").write_text("x\n")
    return old_box


@pytest.mark.parametrize("steps", [("fetch", "wait"), ("fetch", "wait", "export")])
@pytest.mark.parametrize("args", [(), ("--preflight-only",)])
def test_a_new_run_stops_while_another_is_built_but_not_uploaded(fake, home, steps, args) -> None:
    """Its result is only on this box, and a new run's restore would replace its database."""
    old_box = built_not_uploaded(fake, *steps)
    assert send(fake, home).returncode == 0
    (fake.dir / "calls.log").unlink()

    done, _ = box(fake, *args)

    assert done.returncode != 0
    assert (
        "Test 4 of 9: Docker is there, and the box's database is free for this run ... FAIL"
        in done.stderr
    )
    assert re.search(r"box-rebuild\.sh s3://\S+/cloud-20261002\. To give it up", done.stderr)
    for name in ("in/reference.tar", "out/tiles-standard.tar", "state/fetch.done"):
        assert (old_box / name).exists(), name
    calls = fake.calls()
    assert "--recursive" not in calls and "pg_restore" not in calls, "nothing fetched or restored"


@pytest.mark.parametrize(
    "way", ["uploaded", "map uploaded, not the beta", "in S3", "deleted", "lost"]
)
def test_a_new_run_goes_ahead_with_no_other_build_to_save(fake, home, way) -> None:
    steps = ("fetch", "wait") if way == "lost" else ("fetch", "wait", "export")
    old_box = built_not_uploaded(fake, *steps)
    assert send(fake, home).returncode == 0
    if way == "uploaded":
        (old_box / "state" / "upload.done").write_text("x\n")
    elif way == "map uploaded, not the beta":
        (old_box / "state" / "map-sent.done").write_text("x\n")
    elif way == "in S3":
        sent = fake.in_bucket("in").parent.parent / "cloud-20261002" / "out"
        sent.mkdir(parents=True)
        (sent / "SHA256SUMS").write_text("x\n")
    elif way == "lost":
        # A later run's restore already replaced its database, and it was never exported.
        data = fake.root / "box" / "data"
        data.mkdir(parents=True, exist_ok=True)
        (data / ".cloud-run").write_text("s3://bucket/runs/cloud-20261003\n")
    else:
        shutil.rmtree(old_box)
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")

    done, _ = box(fake)

    assert done.returncode == 0, done.stdout + done.stderr


def test_a_run_that_has_restored_carries_on_beside_an_unsaved_build(fake, home) -> None:
    """The database is this run's already: stopping would strand it and save nothing."""
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("failed\n")
    built_tiles(fake.root / "box" / "data")
    first, _ = box(fake, "--no-stop")
    assert first.returncode != 0
    old_box = built_not_uploaded(fake, "fetch", "wait", "export")
    (fake.dir / "job_status").write_text("succeeded\n")

    done, _ = box(fake, "--refire")

    assert done.returncode == 0, done.stdout + done.stderr
    for name in ("in/reference.tar", "out/tiles-standard.tar", "state/fetch.done"):
        assert (old_box / name).exists(), name


def used_by_a_later_run(fake, home) -> Path:
    """A run that failed, then another that restored on the same box: the later one's folder."""
    failed_once(fake, home)
    later = built_not_uploaded(fake, "fetch", "wait")
    owner = fake.root / "box" / "data" / ".cloud-run"
    assert owner.read_text() == fake.url + "\n"
    owner.write_text(f"{fake.url.rsplit('/', 1)[0]}/{later.name}\n")
    (fake.dir / "calls.log").unlink()
    return later


@pytest.mark.parametrize("args", [("--refire",), ("--refire", "--preflight-only")])
def test_a_refire_never_replaces_a_later_runs_only_copy(fake, home, args) -> None:
    """Run A fails, B restores and builds; A's refire restores again, which would lose B's map."""
    later = used_by_a_later_run(fake, home)

    done, _ = box(fake, *args)

    assert done.returncode != 0
    assert f"run {later.name} is built and its result is not seen in S3" in done.stderr
    calls = fake.calls()
    assert "pg_restore" not in calls and "run_rebuild_now" not in calls


def test_a_refire_reads_the_older_record_of_whose_data_the_box_holds(fake, home) -> None:
    """A box last used before `.cloud-run` named the later run in `.box-rebuild.db`."""
    later = used_by_a_later_run(fake, home)
    (later / "state" / "upload.done").write_text("x\n")
    (fake.root / "box" / "data" / ".cloud-run").unlink()
    older = later.parent / ".box-rebuild.db"
    older.write_text(f"{later.name}\n")

    done, _ = box(fake, "--refire")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "pg_restore" in fake.calls(), "it restores its own database again"
    assert not older.exists(), "read once"


@pytest.mark.parametrize("args", [("--refire",), ("--refire", "--preflight-only")])
def test_a_refire_goes_ahead_once_the_later_runs_result_is_in_s3(fake, home, args) -> None:
    """It unpacks and restores its own inputs again; the pre-flight says the same."""
    later = used_by_a_later_run(fake, home)
    (later / "state" / "upload.done").write_text("x\n")

    done, _ = box(fake, *args)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "the box's database is free for this run ... PASS" in done.stdout + done.stderr


def test_a_box_short_of_disk_refuses_before_fetching(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "calls.log").unlink()

    done, _ = box(fake, CLOUD_FREE_FACTOR="999999999999")

    assert done.returncode == 2
    assert "Test 5 of 9: room on the box's disk for this run" in done.stderr
    assert "... FAIL" in done.stderr and "du -sh" in done.stderr
    assert "--recursive" not in fake.calls(), "nothing fetched"


def test_a_box_run_ends_passed_with_its_log(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")

    done, _ = box(fake)

    assert done.returncode == 0, done.stdout + done.stderr
    for n, test in enumerate(
        (
            "no other box-rebuild.sh is running on this box",
            "the run's inputs in the bucket are whole, and the same as the box's copy",
            "MANIFEST.txt's commit is the one this run started with",
            "Docker is there, and the box's database is free for this run",
            "room on the box's disk for this run",
            "the rebuild's disk gate will pass",
            "the rebuild's memory cap (44G) leaves PostGIS its 4G and the system 2G",
            "the timezone database is fetched (pipeline.tiles fetch-timezones)",
            "the pipeline's own checks of this run's inputs (manage.py rebuild_preflight)",
        ),
        start=1,
    ):
        assert re.search(rf"Test {n} of 9: {re.escape(test)}.* \.\.\. PASS", done.stdout), test
    out = done.stdout
    assert out.index("Test 7 of 9") < out.index("fetching") < out.index("Test 8 of 9")
    assert out.index("building the api") < out.index("Test 8 of 9"), "timezones after the images"
    assert out.index("Test 9 of 9") < out.index("as job 7"), "the pipeline's checks before the fire"
    log = fake.root / "home" / "cloud-rebuild.log"
    assert f"box-rebuild: PASSED. Log: {log}" in done.stdout
    assert "sudo poweroff" in fake.calls()


def test_the_timezone_database_is_fetched_before_the_fire(fake, home) -> None:
    """Where run.py's tile build reads it (tiles.cached_timezone_db: /data/rebuild/cache)."""
    assert send(fake, home).returncode == 0
    (fake.dir / "timezones_fail").touch()

    done, _ = box(fake)

    assert done.returncode == 2
    assert "Test 8 of 9: the timezone database is fetched" in done.stderr
    assert "... FAIL" in done.stderr and "GitHub may be down" in done.stderr
    assert "run_rebuild_now --fresh" not in fake.calls(), "nothing fired"
    reason = (fake.in_bucket("failed") / "REASON.txt").read_text()
    assert "GitHub may be down" in reason

    (fake.dir / "timezones_fail").unlink()
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")
    done, _ = box(fake)
    assert done.returncode == 0, done.stdout + done.stderr
    fetched = (fake.dir / "timezones.log").read_text().split()
    assert fetched[-1] == "/data/rebuild/cache/tz_world.sqlite"
    assert "run --rm --no-deps -T rebuild" in fake.calls()


def test_prune_early_records_the_served_sets_size_for_the_gate(fake, home) -> None:
    assert send(fake, home).returncode == 0
    tiles = fake.root / "box" / "data" / "tiles"
    for variant in VARIANTS:
        (tiles / variant / "20261001T070000Z").mkdir(parents=True)
        (tiles / variant / "20261001T070000Z" / "tiles.tar").write_bytes(b"x" * 1000)
        (tiles / variant / "current").symlink_to("20261001T070000Z")
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")

    done, _ = box(fake)

    assert done.returncode == 0, done.stdout + done.stderr
    assert (tiles / "deleted-set-bytes").read_text().strip() == str(1000 * len(VARIANTS))
    assert not (tiles / "standard" / "20261001T070000Z").exists(), "the old graphs went"


def swap_journal(fake, state: str, job: int) -> None:
    """What pipeline.promotion leaves beside the graphs."""
    path = fake.root / "box" / "data" / "tiles" / "swap-journal.json"
    path.write_text(json.dumps({"state": state, "job_id": job, "build_id": BUILD}))


def test_a_job_that_failed_after_its_swap_still_exports_the_build(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("doing\nfailed\n")
    built_tiles(fake.root / "box" / "data")
    swap_journal(fake, "swapped", 7)

    done, _ = box(fake)

    assert done.returncode == 0, done.stdout + done.stderr
    assert f"WARNING: rebuild job 7 failed after its swap; build {BUILD} is whole" in done.stdout
    assert (fake.in_bucket("out") / "SHA256SUMS").exists()
    assert not fake.in_bucket("failed").exists()
    manifest = (fake.in_bucket("out") / "MANIFEST.txt").read_text()
    assert "job_status=failed-after-swap\n" in manifest
    assert "job_reason=" in manifest


@pytest.mark.parametrize(("state", "job"), [("swapping", 7), ("swapped", 6)])
def test_a_swap_still_open_or_another_jobs_is_not_exported(fake, home, state, job) -> None:
    """A swap that neither finished nor undid itself, and an earlier job's after a refire."""
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("failed\n")
    built_tiles(fake.root / "box" / "data")
    swap_journal(fake, state, job)

    done, _ = box(fake)

    assert done.returncode == 1, done.stdout + done.stderr
    assert "failed after its swap" not in done.stdout
    assert not fake.in_bucket("out").exists()


def test_a_refired_job_that_failed_before_its_swap_is_not_taken_for_the_earlier_build(
    fake, home
) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("failed\n")
    built_tiles(fake.root / "box" / "data")
    first, _ = box(fake)
    assert first.returncode == 1
    swap_journal(fake, "swapped", 6)  # an earlier job's

    done, _ = box(fake, "--refire")

    assert done.returncode == 1, done.stdout + done.stderr
    assert "failed after its swap" not in done.stdout
    assert not fake.in_bucket("out").exists()


def test_a_failed_job_without_its_swap_ends_the_run(fake, home) -> None:
    (fake.dir / "job_status").write_text("failed\n")

    done, reason = _failed_fast(fake, home)

    assert "ended failed" in reason
    assert not fake.in_bucket("out").exists()


def test_an_export_without_room_stops_before_the_tars(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")
    # A build far larger than any test disk (sparse: it takes no room).
    free = shutil.disk_usage(fake.root).free // GIB
    _sparse(fake.root / "box" / "built-tiles" / "standard" / BUILD / "big", free + 10)

    done, _ = box(fake)

    assert done.returncode == 2
    assert "the export needs" in done.stderr and "Grow the volume" in done.stderr
    reason = (fake.in_bucket("failed") / "REASON.txt").read_text()
    assert reason.startswith("step=export\n"), reason
    assert not list((fake.root / "home" / "cloud-runs" / "cloud-20261011" / "out").glob("*.tar"))


# --- the box's pre-flight, and failing fast -------------------------------------------------


def _sparse(path: Path, gib: int) -> None:
    """A file `du -b` counts as GIB GiB that takes no room on the test's disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        f.truncate(gib * GIB)


def _older_finished_run(fake, gib: int) -> Path:
    """An older run whose result is uploaded, with GIB GiB of result still on the box."""
    transfer = fake.bucket / "bucket" / "rebuild-checkpoints" / "transfer" / "cloud-20261001"
    (transfer / "in").mkdir(parents=True)
    (transfer / "in" / "MANIFEST.txt").write_text("read_at=20261001T070000Z\n")
    (transfer / "out").mkdir()
    (transfer / "out" / "SHA256SUMS").write_text("x\n")
    old = fake.root / "home" / "cloud-runs" / "cloud-20261001"
    (old / "in").mkdir(parents=True)
    (old / "in" / "MANIFEST.txt").write_text("read_at=20261001T070000Z\n")
    _sparse(old / "out" / "tiles-standard.tar", gib)
    return old


def test_preflight_only_makes_every_check_and_changes_nothing(fake, home) -> None:
    assert send(fake, home).returncode == 0
    old = _older_finished_run(fake, 1)
    graphs = fake.root / "box" / "data" / "tiles" / "standard" / "20261001T070000Z"
    graphs.mkdir(parents=True)
    (fake.dir / "calls.log").unlink()
    before = sorted(p.relative_to(fake.root) for p in fake.root.rglob("*"))

    done, _ = box(fake, "--preflight-only")

    assert done.returncode == 0, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    assert [line.split(":")[0] for line in lines[:-1]] == [f"Test {n} of 9" for n in range(1, 10)]
    assert all(line.endswith(("PASS", ")")) for line in lines[:-1]), lines
    assert "Test 8 of 9: the timezone database" in lines[7] and "SKIPPED" in lines[7]
    assert "Test 9 of 9: the pipeline's own checks" in lines[8] and "SKIPPED" in lines[8]
    assert lines[-1] == "BOX PREFLIGHT: ALL 9 PASSED"
    after = sorted(p.relative_to(fake.root) for p in fake.root.rglob("*"))
    changed = set(after) ^ set(before)
    assert changed <= {Path("fake/calls.log")}, changed
    assert not (fake.root / "home" / "cloud-runs" / "cloud-20261011" / "state").exists()
    assert (old / "out" / "tiles-standard.tar").exists() and graphs.exists()
    assert "crontab" not in fake.calls() and "shutdown" not in fake.calls()
    assert not (fake.dir / "crontab").exists()


def test_the_room_counts_what_prune_early_frees_and_the_gate_is_the_pipelines(fake, home) -> None:
    """2026-12-22: the rebuild's own gate refused 12 minutes in (96% > 80%). The box's pre-flight
    works it out with pipeline.tiles first, with the disk as prune-early leaves it."""
    assert send(fake, home).returncode == 0
    # 145 GiB, 125 used: (125 + 3 new image layers + the 20 GiB floor) / 145 = 102%.
    (fake.dir / "df").write_text(f"{145 * GIB} {125 * GIB} {20 * GIB}\n")

    refused, _ = box(fake, "--preflight-only")

    assert refused.returncode == 2
    assert "Test 6 of 9: the rebuild's disk gate will pass" in refused.stderr
    assert "... FAIL" in refused.stderr and "over the 80% gate" in refused.stderr
    assert "BOX PREFLIGHT: FAILED" in refused.stderr
    assert "PASSED" not in refused.stdout

    # An older finished run's 40 GiB result on the box: prune-early frees it first, 75% then.
    old = _older_finished_run(fake, 40)
    done, _ = box(fake, "--preflight-only")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "BOX PREFLIGHT: ALL 9 PASSED" in done.stdout
    assert (old / "out").exists(), "the pre-flight deletes nothing"

    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")
    run, _ = box(fake)
    assert run.returncode == 0, run.stdout + run.stderr
    assert not (old / "out").exists()
    assert run.stdout.index(f"{old}/out") < run.stdout.index("fetching")


def test_the_gate_check_is_made_by_the_pipelines_own_function() -> None:
    script = BOX.read_text()
    assert "tiles_py gate --total" in script and "import estimated_bytes" in script
    assert "check_disk_gate" not in script, "the pure function, on the numbers the box works out"


def test_preflight_refuses_a_manifest_of_another_commit_than_the_run_started_with(
    fake, home
) -> None:
    """A run whose inputs were sent again at another commit (2026-12-22: the box would build
    v0.46.0's box-rebuild.sh) is refused in minute one, not carried on."""
    assert send(fake, home).returncode == 0
    state = fake.root / "home" / "cloud-runs" / "cloud-20261011" / "state"
    state.mkdir(parents=True)
    (state / "commit").write_text("b" * 40 + "\n")

    done, _ = box(fake, "--preflight-only")

    assert done.returncode == 2
    assert "Test 3 of 9: MANIFEST.txt's commit is the one this run started with ... FAIL" in (
        done.stderr
    )
    assert f"started at commit {'b' * 40}" in done.stderr and "new run name" in done.stderr


def test_preflight_refuses_while_another_runs_copy_holds_the_box(fake, home) -> None:
    assert send(fake, home).returncode == 0
    runs = fake.root / "home" / "cloud-runs"
    lock = runs / ".box-rebuild.lock"
    lock.touch()
    holder = subprocess.Popen(["flock", str(lock), "sleep", "30"])
    try:
        for _ in range(50):
            if subprocess.run(["flock", "-n", str(lock), "true"]).returncode:
                break
            time.sleep(0.1)
        (runs / ".box-rebuild.run").write_text("s3://bucket/rebuild-checkpoints/transfer/other\n")
        other, _ = box(fake, "--preflight-only")
        (runs / ".box-rebuild.run").write_text(fake.url + "\n")
        same, _ = box(fake, "--preflight-only")
    finally:
        holder.kill()
        holder.wait()

    assert other.returncode == 2
    assert "Test 1 of 9: no other box-rebuild.sh is running on this box ... FAIL" in other.stderr
    assert same.returncode == 0, same.stdout + same.stderr
    assert "SKIPPED (this run is being carried on by the copy already running)" in same.stdout


def test_preflight_refuses_a_census_run_whose_files_cannot_be_reached(
    fake, home, extras_env
) -> None:
    (fake.dir / "curl_down").touch()
    assert send(fake, home).returncode == 0

    done, _ = box(fake, "--census", "--preflight-only", **extras_env)

    assert done.returncode == 2
    assert "Test 9 of 11: the Census files can be fetched (--census) ... FAIL" in done.stderr
    assert "without --census" in done.stderr
    assert "--max-time 30" in fake.calls(), "a census.gov that hangs is not waited on"


def test_a_failing_pipeline_preflight_fires_nothing_and_says_why(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "rebuild_preflight_fails").touch()

    done, _ = box(fake)

    assert done.returncode == 2
    assert "Test 9 of 9: the pipeline's own checks" in done.stderr and "... FAIL" in done.stderr
    assert "reference/volume.json" in done.stderr
    assert "run_rebuild_now --fresh" not in fake.calls(), "nothing fired"
    assert "poweroff" not in fake.calls(), "before the fire the box stays up"
    reason = (fake.in_bucket("failed") / "REASON.txt").read_text()
    assert "step=fire\n" in reason and "rebuild_preflight failed" in reason


def test_a_build_without_the_pipeline_preflight_fires_as_before(fake, home) -> None:
    (fake.dir / "no_rebuild_preflight").touch()
    done, _ = box_run(fake, home)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "Test 9 of 9: the pipeline's own checks" in done.stdout
    assert "SKIPPED (this build has no rebuild_preflight)" in done.stdout


def _failed_fast(fake, home, **env: str):
    assert send(fake, home).returncode == 0
    built_tiles(fake.root / "box" / "data")
    done, _ = box(fake, CLOUD_DEADLINE_S="600", **env)
    assert done.returncode == 1, done.stdout + done.stderr
    assert "sudo poweroff" in fake.calls()
    reason = (fake.in_bucket("failed") / "REASON.txt").read_text()
    assert reason.startswith("step=wait\n"), reason
    assert list(fake.in_bucket("failed").glob("rebuild-*.log.gz")), "the log goes with it"
    return done, reason


def test_an_out_of_memory_kill_ends_the_run_at_the_next_poll(fake, home) -> None:
    (fake.dir / "job_status").write_text("doing\n" * 100)
    # the rebuild's cgroup: none at the start of the wait, one at the next poll
    (fake.dir / "memory_events").write_text("oom_kill 0\n")
    calls = fake.dir / "calls.log"
    trigger = fake.root / "bin" / "oom-later"
    trigger.write_text(
        f"#!/bin/sh\ngrep -q 'SELECT status FROM procrastinate_jobs' {calls} 2>/dev/null &&"
        f" echo 'oom_kill 1' >{fake.dir / 'memory_events'}\nexit 0\n"
    )
    trigger.chmod(0o755)
    real_docker = fake.env["CLOUD_DOCKER"]
    docker = fake.root / "bin" / "docker-oom"
    docker.write_text(f'#!/bin/sh\n{trigger}\nexec {real_docker} "$@"\n')
    docker.chmod(0o755)

    done, reason = _failed_fast(fake, home, CLOUD_DOCKER=str(docker))

    assert "ran out of memory" in done.stdout and "giving up" not in done.stdout
    assert "--rebuild-memory" in reason and "--refire" in reason


def test_a_restarted_rebuild_container_ends_the_run(fake, home) -> None:
    (fake.dir / "job_status").write_text("doing\n" * 100)
    (fake.dir / "inspect").write_text("0 false\n")
    calls = fake.dir / "calls.log"
    docker = fake.root / "bin" / "docker-restart"
    docker.write_text(
        f"#!/bin/sh\ngrep -q 'SELECT status FROM procrastinate_jobs' {calls} 2>/dev/null &&"
        f" echo '1 true' >{fake.dir / 'inspect'}\nexec {fake.env['CLOUD_DOCKER']} \"$@\"\n"
    )
    docker.chmod(0o755)

    done, reason = _failed_fast(fake, home, CLOUD_DOCKER=str(docker))

    assert "OOM-killed" in reason and "--rebuild-memory" in reason


def test_a_job_whose_retries_are_spent_ends_the_run(fake, home) -> None:
    # a build older than REBUILD_MAX_ATTEMPTS keeps retrying; the box stops at two attempts
    (fake.dir / "job_status").write_text("doing\ntodo\n" + "todo\n" * 50)
    (fake.dir / "attempts").write_text("2\n")

    done, reason = _failed_fast(fake, home)

    assert "failed 2 times" in reason


def test_a_first_start_never_requeues_the_job(fake, home) -> None:
    """A worker whose heartbeat stopped can still be building: on 2026-12-25 the job was put
    back on the queue under a running rebuild."""
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("doing\n" * 5 + "succeeded\n")
    built_tiles(fake.root / "box" / "data")

    done, _ = box(fake, CLOUD_UNWEDGE_S="0")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "unwedge_job" not in fake.calls()


def test_docker_restarting_under_the_build_requeues_the_job(fake, home) -> None:
    """The first try is refused, as for a worker whose last heartbeat is still fresh."""
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("doing\n" * 6 + "succeeded\n")
    (fake.dir / "started").write_text("10:00\n10:00\n12:00\n")
    (fake.dir / "unwedge_refuses").touch()
    built_tiles(fake.root / "box" / "data")

    done, _ = box(fake, CLOUD_UNWEDGE_S="0")

    assert done.returncode == 0, done.stdout + done.stderr
    assert fake.calls().count("unwedge_job 7") == 2
    assert "had lost its worker" in done.stdout


def test_the_box_keeps_a_one_line_report_of_its_step_in_the_bucket(fake, home) -> None:
    done, _ = box_run(fake, home)

    assert done.returncode == 0, done.stdout + done.stderr
    status = (fake.in_bucket("") / "status.txt").read_text()
    assert re.fullmatch(r"\S+ run=cloud-20261011 step=finished disk=\d+%\n", status), status
    sent = (fake.dir / "s3-order.log").read_text()
    # one at each of preflight, fetch, restore, fire, wait, export and upload
    assert sent.count("cloud-20261011/status.txt") >= 7, sent
    assert not (fake.in_bucket("failed") / "REASON.txt").exists()


def test_a_dropped_fetch_and_upload_are_tried_again(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")
    (fake.dir / "cp_rec_fail_n").write_text("1")  # the fetch's first try

    done, _ = box(fake)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "that failed (try 1 of 3)" in done.stdout
    assert (fake.in_bucket("out") / "SHA256SUMS").exists()


def test_an_upload_that_fails_keeps_the_build_and_never_says_refire(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")
    # the build is exported; then the network drops for the three tries of the upload
    real_docker = fake.env["CLOUD_DOCKER"]
    docker = fake.root / "bin" / "docker-drop"
    docker.write_text(
        f'#!/bin/sh\ncase "$*" in *pg_dump*) echo 3 >{fake.dir / "cp_rec_fail_n"} ;; esac\n'
        f'exec {real_docker} "$@"\n'
    )
    docker.chmod(0o755)

    done, _ = box(fake, CLOUD_DOCKER=str(docker))

    assert done.returncode == 2
    assert "could not upload the build" in done.stderr
    assert "sudo poweroff" in fake.calls()
    reason = (fake.in_bucket("failed") / "REASON.txt").read_text()
    assert "step=upload\n" in reason and "kept on the box" in reason and "never --refire" in reason
    assert boot_lines(fake), "starting the box carries the upload on by itself"
    state = fake.root / "home" / "cloud-runs" / "cloud-20261011" / "state"
    assert (state / "export.done").exists() and not (state / "upload.done").exists()

    (fake.dir / "powered_off").unlink()  # the box started again
    again, _ = box(fake)
    assert again.returncode == 0, again.stdout + again.stderr
    assert "run_rebuild_now" not in again.stdout and (fake.in_bucket("out") / "SHA256SUMS").exists()


def test_a_failure_before_the_fire_sends_its_reason(fake, home) -> None:
    assert send(fake, home).returncode == 0
    done, _ = box(fake, CLOUD_FREE_FACTOR="999999999999")
    assert done.returncode == 2
    reason = (fake.in_bucket("failed") / "REASON.txt").read_text()
    assert reason.startswith("step=preflight\nreason=the box has ")


def another_run(fake, name: str) -> str:
    """The run's inputs, sent again under another name, its reference files its own."""
    url = fake.url.rsplit("/", 1)[0] + f"/{name}"
    there = fake.in_bucket("in").parent.parent / name / "in"
    shutil.copytree(fake.in_bucket("in"), there)
    made = fake.root / f"ref-{name}" / "reference"
    made.mkdir(parents=True)
    (made / "whose").write_text(name)
    subprocess.run(
        ["tar", "-C", str(made.parent), "-cf", str(there / "reference.tar"), "reference"],
        check=True,
    )
    sums = [
        line
        for line in (there / "SHA256SUMS").read_text().splitlines()
        if not line.endswith("reference.tar")
    ]
    digest = hashlib.sha256((there / "reference.tar").read_bytes()).hexdigest()
    (there / "SHA256SUMS").write_text("\n".join([*sums, f"{digest}  reference.tar"]) + "\n")
    return url


@pytest.mark.parametrize("args", [("--refire",), ()])
def test_a_run_carried_on_after_another_used_the_box_builds_from_its_own_data(
    fake, home, args
) -> None:
    failed_once(fake, home)
    other = another_run(fake, "cloud-20261012")
    (fake.dir / "job_status").write_text("failed\n")
    where = ("--build-dir", str(fake.root / "box" / "build"), "--data-root")
    data = fake.root / "box" / "data"
    first = fake.run(BOX, *where, str(data), "--no-stop", other)
    assert first.returncode == 1, first.stdout + first.stderr
    assert (data / "reference" / "whose").read_text() == "cloud-20261012"
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(data)
    (fake.dir / "calls.log").unlink()

    done, _ = box(fake, *args)

    assert done.returncode == 0, done.stdout + done.stderr
    assert not (data / "reference" / "whose").exists(), "this run's reference files, unpacked again"
    calls = fake.calls()
    assert calls.index("pg_restore --no-owner") < calls.index("run_rebuild_now --fresh")
    assert "hold another run's data" in done.stdout


def test_the_preflight_of_a_run_carried_on_after_another_failed_passes(fake, home) -> None:
    """The run itself starts from its own inputs again, so its pre-flight does not stop it."""
    failed_once(fake, home)
    other = another_run(fake, "cloud-20261012")
    (fake.dir / "job_status").write_text("failed\n")
    where = ("--build-dir", str(fake.root / "box" / "build"), "--data-root")
    first = fake.run(BOX, *where, str(fake.root / "box" / "data"), "--no-stop", other)
    assert first.returncode == 1, first.stdout + first.stderr

    done, _ = box(fake, "--refire", "--preflight-only")

    assert done.returncode == 0, done.stdout + done.stderr


def test_a_run_whose_dump_is_gone_never_builds_from_another_runs_database(fake, home) -> None:
    failed_once(fake, home)
    other = another_run(fake, "cloud-20261012")
    data = fake.root / "box" / "data"
    where = ("--build-dir", str(fake.root / "box" / "build"), "--data-root", str(data))
    first = fake.run(BOX, *where, "--no-stop", other)
    assert first.returncode == 0, first.stdout + first.stderr
    (fake.in_bucket("in") / "db.tar").unlink()
    (fake.root / "home" / "cloud-runs" / "cloud-20261011" / "in" / "db.tar").unlink(missing_ok=True)
    before = len(fired(fake))

    done, _ = box(fake, "--no-stop", "--refire")

    assert done.returncode != 0
    assert len(fired(fake)) == before, "nothing fired"


def test_a_finished_export_is_still_uploaded_after_another_run_used_the_box(fake, home) -> None:
    """What is left of such a run is its upload, which reads nothing of the data."""
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    data = fake.root / "box" / "data"
    built_tiles(data)
    assert box(fake, "--no-stop")[0].returncode == 0
    state = fake.root / "home" / "cloud-runs" / "cloud-20261011" / "state"
    for step in ("upload", "prune"):
        (state / f"{step}.done").unlink()
    (data / ".cloud-run").write_text("s3://bucket/another/run\n")
    (fake.dir / "calls.log").unlink()

    done, _ = box(fake, "--no-stop")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "pg_restore" not in fake.calls() and "run_rebuild_now" not in fake.calls()
    assert (data / ".cloud-run").read_text() == "s3://bucket/another/run\n"


def test_a_build_clone_another_run_moved_is_checked_out_again(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("failed\n")
    assert box(fake, "--no-stop")[0].returncode == 1
    (fake.dir / "head").write_text("c" * 40 + "\n")  # another run's checkout since
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")
    (fake.dir / "calls.log").unlink()

    done, _ = box(fake, "--refire")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "checking it out again" in done.stdout
    calls = fake.calls()
    assert f"checkout --quiet --detach {COMMIT}" in calls and "compose build api rebuild" in calls


def test_a_second_copy_on_the_box_refuses_while_the_first_runs(fake, home) -> None:
    assert send(fake, home).returncode == 0
    runs = fake.root / "home" / "cloud-runs"
    runs.mkdir(parents=True, exist_ok=True)
    (fake.dir / "calls.log").unlink()
    holder = subprocess.Popen(["flock", str(runs / ".box-rebuild.lock"), "sleep", "30"])
    try:
        for _ in range(50):
            if subprocess.run(["flock", "-n", str(runs / ".box-rebuild.lock"), "true"]).returncode:
                break
            time.sleep(0.1)
        done, _ = box(fake)
    finally:
        holder.kill()
        holder.wait()

    assert done.returncode == 2 and "already running on this box" in done.stderr
    assert fake.calls() == "", "nothing fetched, restored or fired"


def test_refire_fires_a_new_job_after_a_failed_one(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("failed\n")
    box(fake, "--no-stop")
    (fake.dir / "calls.log").unlink()
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")

    done, _ = box(fake, "--refire")

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    assert "run_rebuild_now --run-key cloud-20261011" in calls and "pg_restore" not in calls
    assert fired(fake) == [
        "./manage.py run_rebuild_now --fresh --run-key cloud-20261011",
        # The refired job may resume the failed one's checkpoints: no --fresh. Whether
        # it does is the rebuild's own fingerprint check (tests/test_rebuild_checkpoints.py).
        "./manage.py run_rebuild_now --run-key cloud-20261011",
    ]


def fired(fake) -> list[str]:
    """Every run_rebuild_now that queued (or tried to queue) a job, with its options."""
    log = fake.dir / "fired.log"
    return log.read_text().splitlines() if log.exists() else []


def failed_once(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("failed\n")
    box(fake, "--no-stop")
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")


def test_refire_with_fresh_starts_over(fake, home) -> None:
    failed_once(fake, home)

    done, _ = box(fake, "--refire", "--fresh")

    assert done.returncode == 0, done.stdout + done.stderr
    assert fired(fake)[-1] == "./manage.py run_rebuild_now --fresh --run-key cloud-20261011"


def test_fresh_without_refire_is_refused(fake, home) -> None:
    assert send(fake, home).returncode == 0

    done, _ = box(fake, "--fresh")

    assert done.returncode == 2 and "--fresh goes with --refire" in done.stderr
    assert fired(fake) == []


@pytest.mark.parametrize(("extra", "expected"), [((), "--run-key"), (("--fresh",), "--fresh")])
def test_a_refire_cut_short_before_its_fire_is_carried_on_the_same_way(
    fake, home, extra, expected
) -> None:
    """The @reboot copy never has --refire or --fresh: what the refire asked for is in
    the run's state, so a reclaim between the refire and its fire changes nothing."""
    failed_once(fake, home)
    (fake.dir / "rebuild_now_fails").touch()
    assert box(fake, "--refire", "--no-stop", *extra)[0].returncode != 0
    (fake.dir / "rebuild_now_fails").unlink()

    done, _ = box(fake, "--from-boot")

    assert done.returncode == 0, done.stdout + done.stderr
    assert fired(fake)[-1].split()[2] == expected


def test_a_run_fired_before_run_keys_resumes_on_refire(fake, home) -> None:
    """A run whose first fire predates the state file still counts as fired."""
    failed_once(fake, home)
    (fake.root / "home" / "cloud-runs" / "cloud-20261011" / "state" / "fired-before").unlink()

    box(fake, "--refire")

    assert fired(fake)[-1] == "./manage.py run_rebuild_now --run-key cloud-20261011"


def test_a_build_without_run_keys_fires_fresh(fake, home) -> None:
    """A build commit older than `run_rebuild_now --run-key` fires as it always did."""
    failed_once(fake, home)
    (fake.dir / "no_run_key").touch()

    done, _ = box(fake, "--refire")

    assert done.returncode == 0, done.stdout + done.stderr
    assert fired(fake)[-1] == "./manage.py run_rebuild_now --fresh"


def test_a_failed_probe_is_asked_again_and_never_means_fresh(fake, home) -> None:
    """A `run_rebuild_now --help` that fails (the container still starting) is not "this
    build has no run keys": it is asked again, and the refire still resumes."""
    failed_once(fake, home)
    (fake.dir / "help_fails").write_text("2\n")

    done, _ = box(fake, "--refire")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "try 2 of 5" in done.stdout
    assert fired(fake)[-1] == "./manage.py run_rebuild_now --run-key cloud-20261011"


def test_a_probe_that_keeps_failing_stops_the_run_and_fires_nothing(fake, home) -> None:
    failed_once(fake, home)
    before = fired(fake)
    (fake.dir / "help_fails").write_text("99\n")

    done, _ = box(fake, "--refire", "--no-stop")

    assert done.returncode == 2
    assert "run_rebuild_now --help failed 5 times" in done.stderr
    assert "service rebuild is not running" in done.stderr
    assert fired(fake) == before


def test_a_refused_fire_leaves_the_box_up(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "rebuild_now_fails").touch()

    done, _ = box(fake)

    assert done.returncode != 0
    assert "poweroff" not in fake.calls(), "nothing was fired, so somebody is still watching"


# --- import-result.sh -----------------------------------------------------------------


def sent_manifest(fake, text: str) -> None:
    """The run's in/MANIFEST.txt, as send-inputs.sh leaves it."""
    inputs = fake.in_bucket("in")
    inputs.mkdir(parents=True, exist_ok=True)
    (inputs / "MANIFEST.txt").write_text(text)


@pytest.fixture
def result(fake, home):
    """The box's out/ folder in the bucket, as box-rebuild.sh leaves it."""
    out = fake.in_bucket("out")
    out.mkdir(parents=True)
    work = fake.root / "boxtiles"
    for variant in VARIANTS:
        (work / variant / BUILD).mkdir(parents=True)
        (work / variant / BUILD / "tiles.tar").write_text(variant)
        subprocess.run(
            [
                "tar",
                "-C",
                str(work),
                "-cf",
                str(out / f"tiles-{variant}.tar"),
                f"{variant}/{BUILD}",
            ],
            check=True,
        )
    (out / "staging.dump").write_text("dump")
    (out / "MANIFEST.txt").write_text(
        f"run=cloud-20261011\ncommit={COMMIT}\nbuild={BUILD}\nread_at=20261011T070000Z\n"
    )
    subprocess.run(
        "sha256sum -- MANIFEST.txt staging.dump tiles-*.tar > SHA256SUMS",
        shell=True,
        cwd=out,
        check=True,
    )
    sent_manifest(fake, f"commit={COMMIT}\n")
    _, data = home
    (data / "tiles").mkdir()
    return home


def importing(fake, home, *extra: str, **env: str):
    live, _ = home
    return fake.run(IMPORT, "--live-dir", str(live), *extra, fake.url, **env)


def test_the_import_installs_restores_and_dry_runs_without_swapping(fake, result) -> None:
    done = importing(fake, result)

    assert done.returncode == 0, done.stdout + done.stderr
    _, data = result
    for variant in VARIANTS:
        assert (data / "tiles" / variant / BUILD / "tiles.tar").is_file()
    calls = fake.calls()
    assert "pg_dump -U routemaker -d routemaker -Fc" in calls, "the safety dump"
    assert "pg_restore --no-owner" in calls
    assert f"import_cloud_build {BUILD} --overrides-read-at 20261011T070000Z" in calls
    assert "--confirm" not in calls and "restart" not in calls
    # Run as root on the owner's checkout, git refuses it as "dubious ownership" without this.
    assert f"git -c safe.directory={result[0]} -C {result[0]} rev-parse HEAD" in calls
    assert "import-result: installed." in done.stdout, "launch.sh reads this line"


def test_the_import_says_when_the_job_failed_after_its_swap(fake, result) -> None:
    out = fake.in_bucket("out")
    with (out / "MANIFEST.txt").open("a") as f:
        f.write("job_status=failed-after-swap\njob_reason=RebuildAbandoned: the drift report\n")
    subprocess.run(
        "sha256sum -- MANIFEST.txt staging.dump tiles-*.tar > SHA256SUMS",
        shell=True,
        cwd=out,
        check=True,
    )

    done = importing(fake, result)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: build" in done.stdout and "the drift report" in done.stdout


def _box_notes(fake) -> Path:
    """RUN_URL/notes/ as box-rebuild.sh --notes leaves it."""
    notes = fake.in_bucket("notes")
    notes.mkdir(parents=True)
    (notes / "noteless-notes.json").write_text('{"version": 1, "groups": []}\n')
    (notes / "notes-cost.txt").write_text("2026-12-21T10:00:00Z $1.25 spent in 2026-12\n")
    subprocess.run(
        "sha256sum -- noteless-notes.json notes-cost.txt > SHA256SUMS",
        shell=True, cwd=notes, check=True,
    )  # fmt: skip
    (notes / "notes.done").write_text("done\n")
    return notes


def test_the_import_fetches_the_boxs_notes_and_checks_them(fake, result) -> None:
    _box_notes(fake)

    done = importing(fake, result)

    assert done.returncode == 0, done.stdout + done.stderr
    stage = fake.root / "home" / "cloud-runs" / "cloud-20261011" / "out" / "notes"
    assert (stage / "noteless-notes.json").read_text() == '{"version": 1, "groups": []}\n'
    assert not (stage / "notes.done").exists()
    assert f"the box's notes for those ratings: {stage}/noteless-notes.json" in done.stdout


def test_notes_that_fail_their_checksums_are_a_warning_and_not_kept(fake, result) -> None:
    (_box_notes(fake) / "noteless-notes.json").write_text("cut short")

    done = importing(fake, result)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: " in done.stdout and "does not match its SHA256SUMS" in done.stdout
    assert not (fake.root / "home" / "cloud-runs" / "cloud-20261011" / "out" / "notes").exists()
    assert "import-result: installed." in done.stdout, "the map never waits on the notes"


def test_a_run_with_no_notes_imports_as_before(fake, result) -> None:
    done = importing(fake, result)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "the box's notes" not in done.stdout
    assert not (fake.root / "home" / "cloud-runs" / "cloud-20261011" / "out" / "notes").exists()


def test_the_import_checks_everything_before_the_download_and_ends_passed(fake, result) -> None:
    """The owner's format: numbered checks (sudo among them), then PASSED with the log."""
    done = importing(fake, result)

    assert done.returncode == 0, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    tests = [line for line in lines if line.startswith("Test ")]
    assert [t.split(":")[0] for t in tests] == [f"Test {n} of 6" for n in range(1, 7)]
    assert all(t.endswith(" ... PASS") for t in tests)
    logs = fake.root / "home" / "cloud-runs" / "cloud-20261011" / "logs"
    (log,) = logs.iterdir()
    assert lines[-1] == f"import-result: PASSED. Log: {log}"
    calls = fake.calls()
    assert calls.index("sudo -v") < calls.index("s3 sync")


def test_the_room_for_the_download_counts_what_is_in_subfolders(fake, result) -> None:
    """The download takes everything under out/, a subfolder's files included."""
    extra = fake.in_bucket("out") / "reports"
    extra.mkdir()
    (extra / "big.bin").write_text("x")
    (fake.dir / "s3_size_big.bin").write_text(f"{10**15}\n")

    done = importing(fake, result)

    assert done.returncode == 2
    assert "room on disk for the download" in done.stderr and "... FAIL" in done.stderr
    assert "s3 sync" not in fake.calls()


def test_a_failed_check_stops_before_the_download(fake, result) -> None:
    (fake.dir / "head").write_text("b" * 40 + "\n")

    done = importing(fake, result)

    assert done.returncode == 2
    assert "Test 2 of 6: this checkout is on the commit the box built ... FAIL" in done.stderr
    assert "import-result: FAILED. Log: " in done.stderr
    assert "s3 sync" not in fake.calls(), "nothing downloaded"


def test_too_little_room_for_the_download_is_refused_before_it(fake, result) -> None:
    full = fake.root / "full-disk"
    full.mkdir()
    (full / "df").write_text("#!/bin/sh\necho Avail\necho 0\n")
    (full / "df").chmod(0o755)

    done = importing(fake, result, PATH=f"{full}:{os.environ['PATH']}")

    assert done.returncode == 2
    assert "room on disk" in done.stderr and "s3 sync" not in fake.calls()


def test_earlier_runs_safety_dumps_leave_after_six_and_a_half_days(fake, result) -> None:
    runs = fake.root / "home" / "cloud-runs"
    old = runs / "cloud-20261001" / "out" / "before-import-20261001T000000Z.dump"
    recent = runs / "cloud-20261009" / "out" / "before-import-20261009T000000Z.dump"
    for dump in (old, recent):
        dump.parent.mkdir(parents=True)
        dump.write_text("a plain copy of the database")
    week = time.time() - 7 * 86400
    os.utime(old, (week, week))

    done = importing(fake, result, "--no-safety-dump")

    assert done.returncode == 0, done.stdout + done.stderr
    assert not old.exists() and recent.exists()
    assert f"deleted an earlier run's safety dump, over 6.5 days old: {old}" in done.stdout


def test_the_swap_confirms_restarts_the_routers_and_predraws(fake, result) -> None:
    assert importing(fake, result).returncode == 0
    (fake.dir / "calls.log").unlink()

    done = importing(fake, result, "--swap")

    assert done.returncode == 0, done.stderr
    calls = fake.calls()
    assert f"import_cloud_build {BUILD} --overrides-read-at 20261011T070000Z --confirm" in calls
    assert "restart valhalla-standard valhalla-no-trail valhalla-ebike valhalla-weekend" in calls
    assert "--profile offroad restart" not in calls, "no off-road router runs here"
    assert "predraw_stress_tiles" in calls
    assert calls.index("--confirm") < calls.index("restart") < calls.index("predraw")


def test_the_dry_run_reads_the_boxs_reports_and_never_an_older_copy(fake, result) -> None:
    out = fake.in_bucket("out")
    box_reports = fake.root / "boxreports"
    (box_reports / "reports").mkdir(parents=True)
    (box_reports / "reports" / "stress-changes.csv").write_text("osm_way_id\n5\n")
    subprocess.run(
        ["tar", "-C", str(box_reports), "-cf", str(out / "reports.tar"), "reports"], check=True
    )
    subprocess.run(
        "sha256sum -- MANIFEST.txt staging.dump tiles-*.tar reports.tar > SHA256SUMS",
        shell=True,
        cwd=out,
        check=True,
    )
    _, data = result
    unpacked = data / "rebuild" / "cloud-reports" / BUILD / "reports"
    unpacked.mkdir(parents=True)
    (unpacked / "left-from-an-earlier-run.csv").write_text("old")

    done = importing(fake, result)

    assert done.returncode == 0, done.stdout + done.stderr
    assert sorted(p.name for p in unpacked.iterdir()) == ["stress-changes.csv"]
    assert f"--review-reports-dir cloud-reports/{BUILD}/reports" in fake.calls()

    # A run whose box sent no reports: none are read, and the earlier ones are gone.
    (fake.dir / "calls.log").unlink()
    (out / "reports.tar").unlink()
    subprocess.run(
        "sha256sum -- MANIFEST.txt staging.dump tiles-*.tar > SHA256SUMS",
        shell=True,
        cwd=out,
        check=True,
    )
    stage = fake.root / "home" / "cloud-runs" / "cloud-20261011" / "out"
    (stage / "reports.tar").unlink(missing_ok=True)

    done = importing(fake, result)

    assert done.returncode == 0, done.stdout + done.stderr
    assert not (data / "rebuild" / "cloud-reports" / BUILD).exists()
    assert "--review-reports-dir" not in fake.calls()


def assert_nothing_installed(fake, data: Path) -> None:
    calls = fake.calls()
    assert "pg_dump" not in calls and "pg_restore" not in calls and "sudo tar" not in calls
    assert not list((data / "tiles").glob(f"*/{BUILD}"))


def test_the_import_refuses_a_build_from_another_commit(fake, result) -> None:
    (fake.dir / "head").write_text("b" * 40 + "\n")

    done = importing(fake, result)

    assert done.returncode == 2 and "deploy that commit first" in done.stderr
    assert_nothing_installed(fake, result[1])


def test_the_import_refuses_while_a_rebuild_is_in_flight(fake, result) -> None:
    (fake.dir / "in_flight").write_text("12 doing\n")

    done = importing(fake, result)

    assert done.returncode == 2 and "12 doing" in done.stderr
    assert_nothing_installed(fake, result[1])


def test_the_import_refuses_when_a_staging_schema_is_waiting(fake, result) -> None:
    (fake.dir / "staging_absent").write_text("f\n")

    done = importing(fake, result)

    assert done.returncode == 2 and "staging schema already exists" in done.stderr
    assert_nothing_installed(fake, result[1])


@pytest.mark.parametrize("named", [BUILD, f"{BUILD}-1"])  # -1: a spot fixed copy of it
def test_the_import_refuses_a_build_a_link_already_names(fake, result, named) -> None:
    _, data = result
    (data / "tiles" / "ebike" / named).mkdir(parents=True)
    (data / "tiles" / "ebike" / "previous").symlink_to(named)

    done = importing(fake, result)

    assert done.returncode == 2 and "previous link already names" in done.stderr
    assert "pg_restore" not in fake.calls()


def test_an_unpack_that_stopped_is_unpacked_again(fake, result) -> None:
    _, data = result
    leftover = data / "tiles" / "ebike" / BUILD
    leftover.mkdir(parents=True)
    (leftover / "half.tar.part").write_text("stopped here")

    done = importing(fake, result)

    assert done.returncode == 0, done.stdout + done.stderr
    assert sorted(p.name for p in leftover.iterdir()) == ["tiles.tar"]


def test_a_second_run_after_an_install_goes_straight_to_the_dry_run(fake, result) -> None:
    assert importing(fake, result).returncode == 0
    (fake.dir / "calls.log").unlink()
    (fake.dir / "staging_absent").write_text("f\n")

    live, _ = result
    done = fake.run(IMPORT, "--live-dir", str(live), fake.url, "--", "--accept-later-overrides")

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    assert "pg_restore" not in calls and "pg_dump" not in calls and "sudo tar" not in calls
    assert f"import_cloud_build {BUILD} --overrides-read-at 20261011T070000Z " in calls
    assert "--accept-later-overrides" in calls and "--confirm" not in calls


def test_send_accepts_southwest_florida_which_has_no_area_file(fake, home) -> None:
    done = send(fake, home, "--areas", "dc-baltimore,southwest-florida")

    assert done.returncode == 0, done.stderr
    manifest = (fake.in_bucket("in") / "MANIFEST.txt").read_text()
    assert "\nareas=dc-baltimore,southwest-florida\n" in manifest


def test_the_swap_refuses_a_trial_built_for_other_areas(fake, result) -> None:
    """A trial sent with --areas installs (staging, for rating) but is never swapped into a
    deployment serving other areas without --allow-other-areas."""
    sent_manifest(fake, f"commit={COMMIT}\nareas=dc-baltimore,virginia-rest\n")
    assert importing(fake, result).returncode == 0, "the install itself is not refused"
    (fake.dir / "calls.log").unlink()

    refused = importing(fake, result, "--swap")

    assert refused.returncode == 2
    assert "made for the areas dc-baltimore,virginia-rest" in refused.stderr
    assert "--confirm" not in fake.calls()

    done = importing(fake, result, "--swap", "--allow-other-areas")

    assert done.returncode == 0, done.stderr
    assert "WARNING: run cloud-20261011 was made for dc-baltimore,virginia-rest" in done.stdout
    assert "--confirm" in fake.calls()


def test_the_swap_takes_a_trial_once_the_env_serves_its_areas(fake, result) -> None:
    sent_manifest(fake, f"commit={COMMIT}\nareas=dc-baltimore,virginia-rest\n")
    live, _ = result
    with (live / ".env").open("a") as env:
        env.write("RM_COVERAGE_AREAS=dc-baltimore,virginia-rest\n")
    assert importing(fake, result).returncode == 0

    done = importing(fake, result, "--swap")

    assert done.returncode == 0, done.stderr
    assert "--confirm" in fake.calls()


def test_the_swap_takes_the_same_areas_in_another_order(fake, result) -> None:
    sent_manifest(fake, "areas=dc-baltimore,virginia,western-md-pittsburgh\n")
    live, _ = result
    with (live / ".env").open("a") as env:
        env.write("RM_COVERAGE_AREAS=dc-baltimore,western-md-pittsburgh,virginia\n")
    assert importing(fake, result).returncode == 0

    done = importing(fake, result, "--swap")

    assert done.returncode == 0, done.stderr
    assert "WARNING: run" not in done.stdout
    assert "--confirm" in fake.calls()


@pytest.mark.parametrize("areas", ["", "dc-baltimore,virginia"])
def test_the_swap_stops_when_it_cannot_read_the_runs_areas(fake, result, areas) -> None:
    """An expired sign-in or a run past the bucket's 14 days: never taken for the home area alone,
    and never advice to change RM_COVERAGE_AREAS."""
    live, _ = result
    with (live / ".env").open("a") as env:
        env.write(f"RM_COVERAGE_AREAS={areas}\n")
    assert importing(fake, result).returncode == 0
    (fake.in_bucket("in") / "MANIFEST.txt").unlink()

    refused = importing(fake, result, "--swap")

    assert refused.returncode == 2
    assert f"cannot read {fake.url}/in/MANIFEST.txt" in refused.stderr
    assert "RM_COVERAGE_AREAS" not in refused.stderr
    assert "--confirm" not in fake.calls()

    done = importing(fake, result, "--swap", "--allow-other-areas")

    assert done.returncode == 0, done.stderr
    assert f"WARNING: cannot read {fake.url}/in/MANIFEST.txt" in done.stdout
    assert "--confirm" in fake.calls()


def test_the_beta_swap_stops_when_it_cannot_read_the_runs_areas(fake, beta) -> None:
    (fake.in_bucket("in") / "MANIFEST.txt").unlink()
    done = beta.run()
    assert done.returncode == 0 and "the map's areas are not checked" in done.stdout

    refused = beta.run("--swap")

    assert refused.returncode == 2
    assert f"cannot read {fake.url}/in/MANIFEST.txt" in refused.stderr
    assert "db --update-data" not in fake.calls()


def test_the_next_line_printed_carries_the_profile(fake, result, beta) -> None:
    home = importing(fake, result, "--profile", "maps")
    on_beta = beta.run("--profile", "maps")

    assert f"import-result.sh --profile maps --swap {fake.url}" in home.stdout, home.stderr
    assert f"import-result.sh --beta --profile maps --swap {fake.url}" in on_beta.stdout
    assert f"import-result.sh --swap {fake.url}" in importing(fake, result).stdout


def test_allow_other_areas_is_the_swaps_alone(fake, result) -> None:
    done = importing(fake, result, "--allow-other-areas")

    assert done.returncode == 2
    assert "--allow-other-areas is --swap's" in done.stderr


def test_the_swap_refuses_when_nothing_was_installed(fake, result) -> None:
    done = importing(fake, result, "--swap")

    assert done.returncode == 2 and "without --swap first" in done.stderr
    assert "import_cloud_build" not in fake.calls()


def test_the_swap_refuses_an_install_that_did_not_finish(fake, result) -> None:
    (fake.dir / "restore_rc").write_text("1")
    assert importing(fake, result).returncode == 2
    (fake.dir / "calls.log").unlink()

    done = importing(fake, result, "--swap")

    assert done.returncode == 2 and "did not finish" in done.stderr
    assert "import_cloud_build" not in fake.calls()


def test_a_second_run_does_not_download_removed_graph_tars_again(fake, result) -> None:
    assert importing(fake, result, "--remove-tars").returncode == 0
    stage = fake.root / "home" / "cloud-runs" / "cloud-20261011" / "out"
    assert not list(stage.glob("tiles-*.tar"))
    (fake.dir / "staging_absent").write_text("f\n")

    done = importing(fake, result)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "--exclude tiles-*.tar" in fake.calls()
    assert not list(stage.glob("tiles-*.tar"))


def test_the_swap_restarts_the_off_road_router_where_it_runs(fake, result) -> None:
    assert importing(fake, result).returncode == 0
    (fake.dir / "offroad_running").write_text("abc123\n")

    done = importing(fake, result, "--swap")

    assert done.returncode == 0, done.stderr
    assert "compose --profile offroad ps -q valhalla-offroad" in fake.calls()
    assert "compose --profile offroad restart valhalla-offroad" in fake.calls()
    # The Mountain Bike router, behind the same profile, the same way (slice 6).
    assert "compose --profile offroad ps -q valhalla-mtb" in fake.calls()
    assert "compose --profile offroad restart valhalla-mtb" in fake.calls()


def backup_excluded_tables() -> list[str]:
    """config.procrastinate.BACKUP_EXCLUDED_TABLES, read as Python (a regex stopped at the first
    ")" in a comment inside the tuple and saw only half of it)."""
    import ast

    tree = ast.parse((REPO / "src" / "config" / "procrastinate.py").read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "BACKUP_EXCLUDED_TABLES" for t in node.targets
        ):
            return list(ast.literal_eval(node.value))
    raise AssertionError("BACKUP_EXCLUDED_TABLES not found")


def test_the_safety_dump_leaves_out_what_the_nightly_backup_leaves_out(fake, result) -> None:
    import re

    excluded = backup_excluded_tables()
    assert {"django_session", "app_session", "garmin_link", "wahoo_link"} <= set(excluded)

    assert importing(fake, result).returncode == 0

    dump = next(line for line in fake.calls().splitlines() if "pg_dump" in line)
    assert sorted(re.findall(r"--exclude-table-data=\*\.(\w+)", dump)) == sorted(excluded)


def test_the_beta_s_safety_dumps_leave_out_what_the_nightly_backup_leaves_out() -> None:
    """receive-data.sh's snapshot (before a release, a data shipment or a rollback)."""
    import re

    source = (REPO / "scripts" / "beta" / "receive-data.sh").read_text()
    listed = re.search(r"^snapshot_excluded=\(([^)]*)\)", source, re.M)
    assert listed and sorted(listed.group(1).split()) == sorted(backup_excluded_tables())
    body = source[source.index("snapshot() {") :]
    body = body[: body.index("\n}\n")]
    dump = next(line for line in body.splitlines() if "pg_dump" in line)
    assert '"${excluded[@]}"' in dump


def test_the_import_refuses_a_stage_inside_the_checkout(fake, result) -> None:
    live, _ = result

    done = importing(fake, result, "--stage", str(live / "stage"))

    assert done.returncode == 2 and "inside DATA_ROOT or the checkout" in done.stderr
    assert not (live / "stage").exists()


@pytest.mark.parametrize(
    "script",
    [
        SEND,
        BOX,
        IMPORT,
        REPO / "scripts" / "cloud" / "box-extra.sh",
        REPO / "scripts" / "cloud" / "box-report.sh",
        REPO / "scripts" / "cloud" / "box-anthropic-token.sh",
        REPO / "scripts" / "cloud" / "box-idle-stop.sh",
        REPO / "scripts" / "cloud" / "launch.sh",
        REPO / "scripts" / "cloud" / "queue.sh",
        REPO / "scripts" / "cloud" / "box-queue.sh",
        REPO / "scripts" / "cloud" / "queue-state.sh",
    ],
    ids=lambda p: p.name,
)
def test_each_script_parses_and_shellcheck_is_clean_when_available(script: Path) -> None:
    assert subprocess.run(["bash", "-n", str(script)]).returncode == 0
    if shutil.which("shellcheck"):
        done = subprocess.run(
            ["shellcheck", "--severity=warning", str(script)], capture_output=True, text=True
        )
        assert done.returncode == 0, done.stdout


# --- the beta's bundle ---------------------------------------------------------------

FAKE_SHIP_DATA = r"""#!/usr/bin/env bash
printf 'ship-data %s\n' "$*" >>"$FAKE_DIR/calls.log"
stage=""
packed=0
while [ $# -gt 0 ]; do
  [ "$1" = --stage ] && stage=$2
  [ "$1" = --pack-graphs ] && packed=1
  shift
done
rm -rf "$stage"
mkdir -p "$stage/tiles/standard/BUILD" "$stage/db"
echo graph >"$FAKE_DIR/graph.tar"
ln -s "$FAKE_DIR/graph.tar" "$stage/tiles/standard/BUILD/tiles.tar"
echo dump >"$stage/db/routemaker.dump"
(cd "$stage" && sha256sum tiles/standard/BUILD/tiles.tar db/routemaker.dump >SHA256SUMS)
graphs=""
for v in standard no-trail ebike weekend offroad mtb paved paved-weekend; do
  graphs="$graphs $v=${FAKE_SHIPPED:-BUILD}"
done
printf 'bundle_format=1\ntiles=%s\n' "${graphs# }" >"$stage/MANIFEST.txt"
if [ "$packed" = 1 ]; then
  [ ! -e "$FAKE_DIR/pack_fails" ] || exit 2
  printf 'bundle_format=1\ntiles=\npacked_tiles=%s\n' "${graphs# }" >"$stage/MANIFEST.txt"
fi
[ ! -e "$FAKE_DIR/ship_fails" ]
""".replace("BUILD", BUILD)


@pytest.fixture
def ship_data(fake) -> Path:
    path = fake.root / "bin" / "ship-data"
    path.write_text(FAKE_SHIP_DATA)
    path.chmod(0o755)
    return path


def test_the_box_makes_the_betas_bundle_before_the_export_and_sends_it_last(
    fake, home, ship_data
) -> None:
    assert send(fake, home).returncode == 0
    fake.in_bucket("beta").mkdir(parents=True)
    (fake.in_bucket("beta") / "stray-from-an-earlier-run").write_text("old")
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")

    done = fake.run(
        BOX,
        "--build-dir",
        str(fake.root / "box" / "build"),
        "--data-root",
        str(fake.root / "box" / "data"),
        "--beta-bundle",
        fake.url,
        CLOUD_SHIP_DATA=str(ship_data),
    )

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    ship = next(line for line in calls.splitlines() if line.startswith("ship-data"))
    for arg in (
        f"--live-dir {fake.root / 'box' / 'build'}",
        "--no-transfer",
        "--without contours --without photon --without transit --without frontend"
        " --without basemap",
    ):
        assert arg in ship
    assert calls.index("ship-data") < calls.index("ALTER SCHEMA live RENAME TO staging")
    beta = fake.in_bucket("beta")
    graph = beta / "tiles" / "standard" / BUILD / "tiles.tar"
    assert graph.is_file() and not graph.is_symlink() and graph.read_text() == "graph\n"
    order = [
        line for line in (fake.dir / "s3-order.log").read_text().splitlines() if "/beta/" in line
    ]
    names = [line.rsplit("/", 1)[1] for line in order]
    assert names[-2:] == ["SHA256SUMS", "MANIFEST.txt"]
    assert names.count("SHA256SUMS") == 1 and names.count("MANIFEST.txt") == 1, "and only last"
    assert subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=beta).returncode == 0
    assert calls.index("beta/MANIFEST.txt") < calls.index("sudo poweroff")
    every = (fake.dir / "s3-order.log").read_text().splitlines()
    assert every.index(next(x for x in every if x.endswith("out/SHA256SUMS"))) < every.index(
        order[0]
    ), "home's result goes up first"
    assert not (beta / "stray-from-an-earlier-run").exists()


def test_an_earlier_bundles_manifest_goes_before_the_new_result_is_up(
    fake, home, ship_data
) -> None:
    """launch.sh stops the box once beta/MANIFEST.txt is there: never on an earlier bundle's."""
    assert send(fake, home).returncode == 0
    fake.in_bucket("beta").mkdir(parents=True)
    (fake.in_bucket("beta") / "MANIFEST.txt").write_text("an earlier bundle\n")
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")

    done = run_box_with_bundle(fake, ship_data)

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    gone = calls.index(f"s3 rm {fake.url}/beta/MANIFEST.txt")
    assert gone < calls.index(f"{fake.url}/out/SHA256SUMS --only-show-errors")


def test_a_resumed_run_remembers_the_beta_bundle(fake, home, ship_data) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("failed\n")
    box(fake, "--no-stop", "--beta-bundle")
    assert "ship-data" not in fake.calls(), "a failed rebuild makes no bundle"
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")

    done = fake.run(
        BOX,
        "--build-dir",
        str(fake.root / "box" / "build"),
        "--data-root",
        str(fake.root / "box" / "data"),
        "--refire",
        fake.url,
        CLOUD_SHIP_DATA=str(ship_data),
    )

    assert done.returncode == 0, done.stdout + done.stderr
    assert "ship-data" in fake.calls()
    assert (fake.in_bucket("beta") / "MANIFEST.txt").is_file()


def run_box_with_bundle(fake, ship_data, **more: str):
    return fake.run(
        BOX,
        "--build-dir",
        str(fake.root / "box" / "build"),
        "--data-root",
        str(fake.root / "box" / "data"),
        "--beta-bundle",
        fake.url,
        CLOUD_SHIP_DATA=str(ship_data),
        **more,
    )


@pytest.mark.parametrize("trouble", ["ship_fails", "another_build", "empty_stage"])
def test_a_beta_bundle_that_fails_never_holds_up_homes_result(
    fake, home, ship_data, trouble
) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")
    more = {}
    if trouble == "ship_fails":
        (fake.dir / "ship_fails").touch()
    elif trouble == "empty_stage":
        empty = fake.root / "bin" / "ship-nothing"
        empty.write_text("#!/usr/bin/env bash\nexit 0\n")
        empty.chmod(0o755)
        ship_data = empty
    else:
        more["FAKE_SHIPPED"] = "20261004T080000Z"

    done = run_box_with_bundle(fake, ship_data, **more)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "no bundle for the beta" in done.stdout
    assert (fake.in_bucket("out") / "SHA256SUMS").is_file(), "home's result went up"
    assert not fake.in_bucket("beta").exists()


@pytest.mark.parametrize("fails", [False, True])
def test_the_box_packs_the_bundles_graphs_when_asked_or_sends_the_files(
    fake, home, ship_data, fails
) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")
    if fails:
        (fake.dir / "pack_fails").touch()

    done = fake.run(
        BOX,
        "--build-dir",
        str(fake.root / "box" / "build"),
        "--data-root",
        str(fake.root / "box" / "data"),
        "--beta-bundle",
        "--pack-graphs",
        fake.url,
        CLOUD_SHIP_DATA=str(ship_data),
    )

    assert done.returncode == 0, done.stdout + done.stderr
    asked = [line for line in fake.calls().splitlines() if line.startswith("ship-data")]
    # The room the export needs (1 GB and a little), and 10 GB more.
    assert asked[0].endswith("--pack-graphs --pack-keep-free 12"), asked
    assert len(asked) == (2 if fails else 1)
    assert ("WARNING: the bundle with packed graphs was not made" in done.stdout) is fails
    sent = (fake.in_bucket("beta") / "MANIFEST.txt").read_text()
    assert ("packed_tiles=" in sent) is not fails
    assert (fake.in_bucket("out") / "SHA256SUMS").is_file()


def test_the_box_packs_nothing_unasked_and_only_for_the_betas_bundle(fake, home, ship_data) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")
    done = fake.run(BOX, "--pack-graphs", fake.url)
    assert done.returncode != 0 and "--pack-graphs goes with --beta-bundle" in done.stderr
    assert run_box_with_bundle(fake, ship_data).returncode == 0
    assert "--pack-graphs" not in fake.calls()


FAKE_BETA_TOOL = r"""#!/usr/bin/env bash
printf 'NAME %s\n' "$*" >>"$FAKE_DIR/calls.log"
case "NAME $*" in
  *"receive "*" db --update-data --stage-only"*)
    exit "$(cat "$FAKE_DIR/receive_stage_rc" 2>/dev/null || echo 0)" ;;
  *"receive "*" db "*) exit "$(cat "$FAKE_DIR/receive_db_rc" 2>/dev/null || echo 0)" ;;
  "smoke "*)
    left=$(cat "$FAKE_DIR/smoke_fails" 2>/dev/null || echo 0)
    if [ "$left" -gt 0 ]; then echo $((left - 1)) >"$FAKE_DIR/smoke_fails"; exit 1; fi ;;
  # A router `up` started runs, unless the test left it only created (stuck_routers).
  "beta-compose up -d"*)
    for r in "$@"; do case "$r" in valhalla-*) echo "$r" >>"$FAKE_DIR/running" ;; esac; done ;;
  "beta-compose exec -T photon curl"*)
    case "$*" in
      *2322/status*) echo ok ;;
      *) echo '{"features":[{"geometry":{"coordinates":[-77.03,38.96]},'\
'"properties":{"name":"Takoma Park"}}]}' ;;
    esac ;;
  "beta-compose ps -q --status running "*)
    r=${*: -1}
    stuck=$(cat "$FAKE_DIR/stuck_routers" 2>/dev/null)
    if grep -qx "$r" "$FAKE_DIR/running" 2>/dev/null && ! grep -qx "$r" <<<"$stuck"; then
      echo "id-$r"
    fi ;;
esac
exit 0
"""


def bundle_sha256(fake) -> str:
    bundle = fake.in_bucket("beta")
    return hashlib.sha256(
        (bundle / "MANIFEST.txt").read_bytes() + (bundle / "SHA256SUMS").read_bytes()
    ).hexdigest()


def serve(beta, build: str, variant: str = "standard") -> None:
    """The build a graph's `current` link names on the beta."""
    folder = beta.data / "tiles" / variant
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "current").unlink(missing_ok=True)
    (folder / "current").symlink_to(build)


def write_go(fake, **fields: str) -> None:
    """The owner's go (import-result.sh --approve-beta) for the bundle now in the bucket."""
    go = {
        "run": "cloud-20261011",
        "build": BUILD,
        "bundle_sha256": bundle_sha256(fake),
        "late_ratings": "no",
        "approved_at": "20261012T080000Z",
        **fields,
    }
    fake.in_bucket("beta-go.txt").write_text("".join(f"{k}={v}\n" for k, v in go.items()))


@pytest.fixture
def beta(fake):
    """The beta's checkout (its .env and scripts/beta/ stand-ins) and the box's beta/ folder."""
    live = fake.root / "beta"
    data = fake.root / "beta-data"
    data.mkdir()
    (live / "scripts" / "beta").mkdir(parents=True)
    (live / ".env").write_text(f"DATA_ROOT={data}\nCOMPOSE_PROJECT_NAME=routemaker-beta\n")
    tools = {}
    for name in ("receive", "beta-compose", "smoke"):
        path = fake.root / "bin" / name
        path.write_text(FAKE_BETA_TOOL.replace("NAME", name))
        path.chmod(0o755)
        tools[name] = path
    bundle = fake.in_bucket("beta")
    (bundle / "tiles" / "standard" / BUILD).mkdir(parents=True)
    (bundle / "tiles" / "standard" / BUILD / "tiles.tar").write_text("graph")
    (bundle / "db").mkdir()
    (bundle / "db" / "routemaker.dump").write_text("dump")
    (bundle / "SHA256SUMS").write_text("sums")
    (bundle / "MANIFEST.txt").write_text(f"bundle_format=1\ntiles=standard={BUILD}\n")
    write_go(fake)
    sent_manifest(fake, f"commit={COMMIT}\n")

    class Beta:
        incoming = fake.root / "incoming"
        state = fake.root / "beta-state"

        def run(self, *args: str, **env: str):
            return fake.run(
                IMPORT,
                "--beta",
                "--live-dir",
                str(live),
                "--incoming",
                str(self.incoming),
                "--state",
                str(self.state),
                *args,
                fake.url,
                CLOUD_RECEIVE=str(tools["receive"]),
                CLOUD_BETA_COMPOSE=str(tools["beta-compose"]),
                CLOUD_SMOKE=str(tools["smoke"]),
                CLOUD_SMOKE_TRIES="3",
                CLOUD_SMOKE_WAIT_S="0",
                CLOUD_ROUTER_WAIT_S="0",
                CLOUD_API_WAIT_S="0",
                **{"CLOUD_LOCK_WAIT_S": "0", "CLOUD_NOW_HM": "1500", **env},
            )

    Beta.live, Beta.data = live, data
    serve(Beta, OLD_MAP)
    return Beta()


def test_on_the_beta_it_downloads_and_verifies_and_installs_nothing(fake, beta) -> None:
    done = beta.run()

    assert done.returncode == 0, done.stdout + done.stderr
    assert (beta.incoming / "tiles" / "standard" / BUILD / "tiles.tar").read_text() == "graph"
    calls = fake.calls()
    assert f"receive --bundle {beta.incoming} --env-file {beta.live / '.env'} verify" in calls
    assert " files" not in calls and "db --update-data" not in calls and "sudo" not in calls
    # The database is only asked how large its live tables are (the room check).
    asked = [c for c in calls.splitlines() if c.startswith("beta-compose")]
    assert len(asked) == 1 and "pg_total_relation_size" in asked[0]


def packed_bundle(fake) -> None:
    (fake.in_bucket("beta") / "MANIFEST.txt").write_text(
        f"bundle_format=1\ntiles=\npacked_tiles=standard={BUILD}\n"
    )


def test_a_packed_bundle_is_asked_about_before_the_download(fake, beta) -> None:
    packed_bundle(fake)
    sent(fake, f"tiles/shared/{BUILD}/store.bin", 5 * GIB)
    sent(fake, "elevation/N38.hgt", 2 * GIB)
    # The store is linked as the graphs are: downloaded, not counted again.
    done = beta.run(**free_everywhere(fake, GIB))
    assert "download 7 GB, install 2 GB" in done.stderr, done.stdout + done.stderr
    assert " ready" in fake.calls()
    (fake.root / "bin" / "receive").write_text(
        '#!/bin/sh\ncase "$*" in *" ready") echo "receive-data: not set up" >&2; exit 2 ;; esac\n'
    )
    done = beta.run()
    assert done.returncode != 0
    assert "not set up" in done.stderr and "cannot be installed here yet" in done.stderr
    assert " s3 sync " not in fake.calls()


def test_on_the_beta_the_room_is_for_the_new_maps_tables_not_the_served_ones(fake, beta) -> None:
    """The bundle says how large its tables are (ship-data.sh); the served map may be smaller."""
    manifest = fake.in_bucket("beta") / "MANIFEST.txt"
    manifest.write_text(manifest.read_text() + f"live_bytes={10**15}\n")

    done = beta.run()

    assert done.returncode != 0
    assert f"database copy {3 * 10**15 // 2**30} GB" in done.stderr, done.stderr
    assert "Nothing was downloaded or deleted" in done.stderr
    assert " s3 sync " not in fake.calls()


def sent(fake, name: str, size: int) -> None:
    """A file of the run's beta/ that the bucket's listing gives `size` bytes."""
    path = fake.in_bucket("beta") / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("sent")
    (fake.dir / f"s3_size_{path.name}").write_text(str(size))


def free_everywhere(fake, size: int) -> dict[str, str]:
    """The environment in which df says every disk has `size` bytes free."""
    folder = fake.root / "df-bin"
    folder.mkdir(exist_ok=True)
    (folder / "df").write_text(f"#!/bin/sh\necho Avail\necho {size}\n")
    (folder / "df").chmod(0o755)
    return {"PATH": f"{folder}:{os.environ['PATH']}"}


@pytest.mark.parametrize("same_disk", [True, False])
def test_on_the_beta_the_room_leaves_out_linked_graphs_and_the_database(
    fake, beta, same_disk
) -> None:
    """receive-data.sh links the graphs where it can and never installs db/; it copies the rest."""
    sent(fake, f"tiles/standard/{BUILD}/tiles.tar", 5 * GIB)
    sent(fake, "elevation/N38.hgt", 2 * GIB)
    sent(fake, "db/blanked/override.copy", 3 * GIB)
    short = free_everywhere(fake, GIB)
    if same_disk:
        done = beta.run(**short)
        assert "download 10 GB, install 2 GB" in done.stderr, done.stdout
    else:
        shm = Path("/dev/shm")
        if not os.access(shm, os.W_OK) or shm.stat().st_dev == beta.data.stat().st_dev:
            pytest.skip("no second filesystem")
        with tempfile.TemporaryDirectory(dir=shm) as other:
            (beta.live / ".env").write_text(
                f"DATA_ROOT={other}\nCOMPOSE_PROJECT_NAME=routemaker-beta\n"
            )
            done = beta.run(**short)
        assert "install 7 GB" in done.stdout + done.stderr
    assert done.returncode == 2 and "Nothing was downloaded" in done.stderr
    assert not list(beta.incoming.glob("*link*"))


def test_on_the_beta_deleting_a_graph_that_is_installed_too_frees_no_room(fake, beta) -> None:
    sent(fake, f"tiles/standard/{BUILD}/tiles.tar", 5 * GIB)
    short = free_everywhere(fake, 3 * GIB)
    beta.incoming.mkdir()
    (beta.incoming / "MANIFEST.txt").write_text("bundle_format=1\n")
    earlier = beta.incoming / "tiles" / "standard" / "earlier" / "tiles.tar"
    earlier.parent.mkdir(parents=True)
    with earlier.open("wb") as out:
        out.truncate(4 * GIB)
    served = beta.data / "tiles" / "standard" / "earlier" / "tiles.tar"
    served.parent.mkdir(parents=True)
    served.hardlink_to(earlier)

    done = beta.run(**short)
    assert done.returncode == 2 and "has 3 GB free" in done.stderr, done.stderr

    served.unlink()
    short = free_everywhere(fake, 2 * GIB)
    done = beta.run(**short)
    assert "GB free and needs" not in done.stderr, done.stderr


def test_on_the_beta_the_download_keeps_nothing_from_an_earlier_bundle(fake, beta) -> None:
    # 2026-12-19: an earlier bundle's db/row-counts.tsv, the same name and size, was kept by a
    # plain sync, and verify failed. Home's bundle (ship-data.sh) shares the folder too.
    beta.incoming.mkdir()
    (beta.incoming / "MANIFEST.txt").write_text("bundle_format=1\ncreated=2026-12-14T00:00:00Z\n")
    (beta.incoming / "db").mkdir()
    (beta.incoming / "db" / "routemaker.dump").write_text("olddump")
    (beta.incoming / "db" / "row-counts.tsv").write_text("an earlier bundle's")
    (beta.incoming / "frontend").mkdir()
    (beta.incoming / "frontend" / "index.html").write_text("home's")

    done = beta.run()

    assert done.returncode == 0, done.stdout + done.stderr
    sync = next(c for c in fake.calls().splitlines() if " s3 sync " in c)
    assert "--delete" in sync and "--exact-timestamps" in sync
    assert (beta.incoming / "db" / "routemaker.dump").read_text() == "dump"
    assert not (beta.incoming / "db" / "row-counts.tsv").exists()
    assert not (beta.incoming / "frontend" / "index.html").exists()
    assert "created 2026-12-14T00:00:00Z" in done.stdout
    # The folder's mark survives the delete, so a download that stops can be run again.
    assert (beta.incoming / ".routemaker-incoming").exists()
    (beta.incoming / "MANIFEST.txt").unlink()
    (beta.incoming / "SHA256SUMS").unlink()
    (beta.incoming / ".cloud-run").unlink()
    assert beta.run().returncode == 0


def test_on_the_beta_the_download_never_empties_a_folder_that_holds_no_bundle(fake, beta) -> None:
    beta.incoming.mkdir()
    (beta.incoming / "notes.txt").write_text("someone's own file")

    done = beta.run()

    assert done.returncode == 2 and "holds files but no bundle" in done.stderr
    assert (beta.incoming / "notes.txt").read_text() == "someone's own file"
    assert "s3 sync" not in fake.calls()


def test_on_the_beta_an_unfinished_bundle_is_refused(fake, beta) -> None:
    (fake.in_bucket("beta") / "MANIFEST.txt").unlink()

    done = beta.run()

    assert done.returncode == 2 and "no finished bundle" in done.stderr
    assert "receive" not in fake.calls()


def test_on_the_beta_the_swap_is_the_runbooks_new_data_update(fake, beta) -> None:
    assert beta.run().returncode == 0
    (fake.dir / "calls.log").unlink()

    done = beta.run("--swap")

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    receive = str(fake.root / "bin" / "receive")
    order = [
        "receive --bundle",
        "db --update-data --stage-only",
        f"sudo {receive}",
        " files",
        "db --update-data\n",
        "beta-compose restart valhalla-standard\n",
        "beta-compose restart valhalla-no-trail\n",
        "beta-compose restart valhalla-ebike\n",
        "beta-compose restart valhalla-weekend\n",
        "smoke --local",
    ]
    positions = [calls.index(step) for step in order]
    assert positions == sorted(positions), calls
    # the staging swap: the beta keeps serving, so the app is never stopped (the owner, 2026-11-02)
    assert "stop api worker" not in calls and "up -d api worker" not in calls
    # staging needs no sudo; the swap does (its safety dump goes to DATA_ROOT/backups)
    stage = next(line for line in calls.splitlines() if "--stage-only" in line)
    assert not stage.startswith("sudo")
    assert "--replace-db" not in calls
    assert (beta.state / "predraw.log").exists()
    # The settings rows follow the links even with no trail router to start.
    assert "beta-compose exec -T api ./manage.py sync_upstreams" in calls
    assert "valhalla-offroad" not in calls and "valhalla-mtb" not in calls


def test_on_the_beta_the_junction_ratings_switch_only_when_asked_for(fake, beta) -> None:
    assert beta.run().returncode == 0
    assert beta.run("--swap").returncode == 0
    assert "--junction-ratings" not in fake.calls()
    (fake.dir / "calls.log").unlink()

    done = beta.run("--junction-ratings", "--swap")

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    # both halves of the update: the staging and the swap
    assert "db --update-data --junction-ratings --stage-only" in calls
    assert "db --update-data --junction-ratings\n" in calls


def test_the_junction_ratings_flag_is_the_betas(fake, home) -> None:
    done = fake.run(IMPORT, "--live-dir", str(home), "--junction-ratings", fake.url)
    assert done.returncode == 2 and "--junction-ratings is --beta's" in done.stderr


def test_on_the_beta_the_swap_predraws_through_predraw_sh(fake, beta) -> None:
    # scripts/beta/predraw.sh raises the worker's cap for the pre-draw (OOM-killed at 512M,
    # 2026-12-19); it is told which compose wrapper and docker to use.
    stub = fake.root / "bin" / "predraw"
    stub.write_text(
        "#!/usr/bin/env bash\n"
        'echo "predraw.sh $RM_PREDRAW_COMPOSE $DOCKER" >>"$FAKE_DIR/calls.log"\n'
    )
    stub.chmod(0o755)
    assert beta.run().returncode == 0

    done = beta.run("--swap", CLOUD_PREDRAW=str(stub))

    assert done.returncode == 0, done.stdout + done.stderr
    log = beta.state / "predraw.log"
    for _ in range(100):
        if "predraw exit" in (log.read_text() if log.exists() else ""):
            break
        time.sleep(0.05)
    assert "predraw exit 0" in log.read_text()
    assert f"predraw.sh {fake.root / 'bin' / 'beta-compose'} {fake.root / 'bin' / 'docker'}" in (
        fake.calls()
    )
    assert "exec -T worker ./manage.py predraw_stress_tiles" not in fake.calls()


def test_on_the_beta_the_swap_starts_the_trail_routers_whose_tiles_are_there(fake, beta) -> None:
    # A restart never starts a router that is not running: without this the beta planned
    # Mountain Bike on the standard graph after every map swap.
    (beta.data / "tiles" / "mtb" / BUILD).mkdir(parents=True, exist_ok=True)
    (beta.data / "tiles" / "mtb" / "current").symlink_to(BUILD)
    assert beta.run().returncode == 0
    (fake.dir / "calls.log").unlink()

    done = beta.run("--swap")

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    restart = "beta-compose restart valhalla-weekend"
    start = "beta-compose up -d --force-recreate valhalla-mtb"
    sync = "beta-compose exec -T api ./manage.py sync_upstreams"
    positions = [calls.index(step) for step in (restart, start, sync, "smoke --local")]
    assert positions == sorted(positions), calls
    assert "valhalla-offroad" not in calls


@pytest.mark.parametrize("warm_rc", [0, 1])
def test_on_the_beta_the_swap_warms_the_routers_and_a_failed_warming_fails_nothing(
    fake, beta, warm_rc: int
) -> None:
    (beta.data / "tiles" / "mtb" / BUILD).mkdir(parents=True, exist_ok=True)
    (beta.data / "tiles" / "mtb" / "current").symlink_to(BUILD)
    warm = fake.root / "bin" / "warm"
    warm.write_text(f'#!/bin/sh\necho "warm $*" >> "{fake.dir}/calls.log"\nexit {warm_rc}\n')
    warm.chmod(0o755)
    assert beta.run().returncode == 0
    (fake.dir / "calls.log").unlink()

    done = beta.run("--swap", CLOUD_WARM=str(warm))

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    routers = "valhalla-standard valhalla-no-trail valhalla-ebike valhalla-weekend valhalla-mtb"
    start = "beta-compose up -d --force-recreate valhalla-mtb"
    # After sync_upstreams (the api names the new builds), before the smoke test.
    steps = (start, "sync_upstreams", f"warm --data {beta.data} {routers}", "smoke --local")
    positions = [calls.index(s) for s in steps]
    assert positions == sorted(positions), calls


def test_on_the_beta_a_trail_router_left_only_created_stops_before_installed(fake, beta) -> None:
    # cloud-20261120b, 2026-11-21: `up -d --force-recreate` left offroad, paved and
    # paved-weekend created but never started, and the install went on to "installed." and
    # a resume, so Gravel and Road Bike planned on the standard graph for hours.
    (beta.data / "tiles" / "offroad" / BUILD).mkdir(parents=True, exist_ok=True)
    (beta.data / "tiles" / "offroad" / "current").symlink_to(BUILD)
    (fake.dir / "stuck_routers").write_text("valhalla-offroad\n")
    assert beta.run().returncode == 0

    done = beta.run("--swap")

    assert done.returncode == 3, done.stdout + done.stderr
    assert "WARNING: a trail router did not start" in done.stdout
    assert "import-result: installed." not in done.stdout
    assert "--local --trails" in done.stdout


def test_on_the_beta_the_swap_holds_the_deploy_lock_against_the_router_timer(fake, beta) -> None:
    # The router timer (restart-routers.sh) skips its pass while the deploy lock is held; the
    # swap holds it from its checks to its end, so the timer cannot restart a router in the
    # same seconds as the swap's own restarts.
    assert beta.run().returncode == 0
    (beta.state / "cd" / "bin").mkdir(parents=True)
    (beta.state / "cd" / "PAUSED").write_text("cloud data\n")
    lock = beta.state / "cd" / "lock"
    lock.touch()  # the agent's, as on the beta
    probe = fake.root / "bin" / "smoke"
    probe.write_text(
        "#!/usr/bin/env bash\n"
        f"exec 9<{lock}\n"
        f"seen={fake.dir / 'lock-seen'}\n"
        'if flock -n 9; then echo free >>"$seen"; else echo held >>"$seen"; fi\n'
    )

    done = beta.run("--swap")

    assert done.returncode == 0, done.stdout + done.stderr
    assert (fake.dir / "lock-seen").read_text().split() == ["held"]
    # Released at the end: the next deploy pass and the timer go on as before.
    assert subprocess.run(["flock", "-n", str(lock), "true"]).returncode == 0


@pytest.mark.parametrize(("available_mib", "started"), [(11100, True), (6000, False)])
def test_on_the_beta_the_swap_starts_road_bikes_routers_only_with_room(
    fake, beta, available_mib, started
) -> None:
    # The agent's gate (RM_CD_PAVED_MIN_MIB, 10504 MiB of available memory plus what the
    # project's containers hold): the beta has a thin margin and no swap.
    for variant in ("paved", "paved-weekend"):
        (beta.data / "tiles" / variant / BUILD).mkdir(parents=True, exist_ok=True)
        (beta.data / "tiles" / variant / "current").symlink_to(BUILD)
    meminfo = fake.root / "meminfo"
    meminfo.write_text(f"MemTotal: 16000000 kB\nMemAvailable: {available_mib * 1024} kB\n")
    assert beta.run(CLOUD_MEMINFO=str(meminfo)).returncode == 0
    (fake.dir / "calls.log").unlink()

    done = beta.run("--swap", CLOUD_MEMINFO=str(meminfo))

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    start = "beta-compose up -d --force-recreate valhalla-paved valhalla-paved-weekend"
    if started:
        assert start in calls, calls
    else:
        assert "--force-recreate valhalla-paved" not in calls, calls
        assert "valhalla-paved-weekend left stopped: 6000 MiB of the 10504" in done.stdout
    assert "beta-compose exec -T api ./manage.py sync_upstreams" in calls


def test_on_the_beta_the_swap_waits_for_deployment_to_be_paused(fake, beta) -> None:
    assert beta.run().returncode == 0
    (beta.state / "cd" / "bin").mkdir(parents=True)
    (fake.dir / "calls.log").unlink()

    done = beta.run("--swap")

    assert done.returncode == 2 and "pause --wait" in done.stderr
    assert "receive" not in fake.calls()

    (beta.state / "cd" / "PAUSED").write_text("cloud data\n")
    assert beta.run("--swap").returncode == 0


def test_on_the_beta_a_failed_database_swap_leaves_the_app_serving(fake, beta) -> None:
    assert beta.run().returncode == 0
    (fake.dir / "receive_db_rc").write_text("1")

    done = beta.run("--swap")

    assert done.returncode == 2 and "database is as it was" in done.stderr
    calls = fake.calls()
    assert "stop api worker" not in calls  # it never stopped serving
    assert "restart valhalla" not in calls


def test_on_the_beta_a_failed_staging_changes_nothing_served(fake, beta) -> None:
    assert beta.run().returncode == 0
    (fake.dir / "calls.log").unlink()
    (fake.dir / "receive_stage_rc").write_text("1")

    done = beta.run("--swap")

    assert done.returncode == 2 and "nothing served has changed" in done.stderr
    calls = fake.calls()
    assert " files" not in calls and "db --update-data\n" not in calls
    assert "restart valhalla" not in calls


def test_on_the_beta_a_sha_mismatch_is_passed_to_receive_data(fake, beta) -> None:
    done = beta.run("--allow-sha-mismatch")

    assert done.returncode == 0, done.stderr
    assert "--allow-sha-mismatch verify" in fake.calls()


def test_on_the_beta_incoming_may_not_be_inside_data_root(fake, beta) -> None:
    beta.incoming = beta.data / "incoming"

    done = beta.run()

    assert done.returncode == 2 and "inside DATA_ROOT" in done.stderr
    assert not beta.incoming.exists()


def test_on_the_beta_a_run_with_no_bundle_leaves_incoming_alone(fake, beta) -> None:
    shutil.rmtree(fake.in_bucket("beta"))
    beta.incoming.mkdir()
    (beta.incoming / "MANIFEST.txt").write_text("the bundle sent from home\n")

    done = beta.run()

    assert done.returncode == 2 and "no finished bundle" in done.stderr
    assert (beta.incoming / "MANIFEST.txt").read_text() == "the bundle sent from home\n"


def test_on_the_beta_the_swap_installs_only_this_runs_bundle(fake, beta) -> None:
    beta.incoming.mkdir()
    (beta.incoming / "MANIFEST.txt").write_text("the bundle sent from home\n")

    done = beta.run("--swap")

    assert done.returncode == 2 and "does not hold this run's bundle" in done.stderr
    assert "receive" not in fake.calls()


def test_on_the_beta_the_swap_waits_for_a_running_pass(fake, beta) -> None:
    import fcntl

    assert beta.run().returncode == 0
    cd = beta.state / "cd"
    (cd / "bin").mkdir(parents=True)
    (cd / "PAUSED").write_text("cloud data\n")
    (fake.dir / "calls.log").unlink()
    with (cd / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        done = beta.run("--swap")

    assert done.returncode == 2 and "still running" in done.stderr
    assert "receive" not in fake.calls()


def test_on_the_beta_the_smoke_test_is_retried_while_the_app_starts(fake, beta) -> None:
    assert beta.run().returncode == 0
    (fake.dir / "smoke_fails").write_text("2")

    done = beta.run("--swap")

    assert done.returncode == 0, done.stdout + done.stderr
    assert fake.calls().count("smoke --local") == 3


def test_on_the_beta_a_smoke_test_that_keeps_failing_is_reported(fake, beta) -> None:
    assert beta.run().returncode == 0
    (fake.dir / "smoke_fails").write_text("9")

    done = beta.run("--swap")

    assert done.returncode == 1
    assert "still fails" in done.stdout and "--public" in done.stdout


def test_a_refired_run_makes_its_beta_bundle_again(fake, home, ship_data) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")
    assert run_box_with_bundle(fake, ship_data, CLOUD_POWEROFF="true").returncode == 0

    done = fake.run(
        BOX,
        "--build-dir",
        str(fake.root / "box" / "build"),
        "--data-root",
        str(fake.root / "box" / "data"),
        "--refire",
        fake.url,
        CLOUD_SHIP_DATA=str(ship_data),
    )

    assert done.returncode == 0, done.stdout + done.stderr
    assert fake.calls().count("ship-data --live-dir") == 2, "not the earlier build's stage"


def test_a_bundle_asked_for_after_the_export_is_not_made(fake, home, ship_data) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")
    box(fake, "--no-stop")
    (fake.root / "home" / "cloud-runs" / "cloud-20261011" / "state" / "upload.done").unlink()

    done = run_box_with_bundle(fake, ship_data)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "export already renamed" in done.stdout
    assert "ship-data" not in fake.calls() and not fake.in_bucket("beta").exists()


def test_on_the_beta_the_swap_passes_a_sha_mismatch_to_every_step(fake, beta) -> None:
    assert beta.run("--allow-sha-mismatch").returncode == 0
    (fake.dir / "calls.log").unlink()

    done = beta.run("--allow-sha-mismatch", "--swap")

    assert done.returncode == 0, done.stdout + done.stderr
    receive = fake.root / "bin" / "receive"
    tail = f"--bundle {beta.incoming} --env-file {beta.live / '.env'} --allow-sha-mismatch"
    calls = fake.calls()
    assert f"sudo {receive} {tail} files" in calls
    assert f"sudo {receive} {tail} db --update-data" in calls


def test_on_the_beta_the_swap_refuses_a_deploy_left_half_done(fake, beta) -> None:
    assert beta.run().returncode == 0
    cd = beta.state / "cd"
    (cd / "bin").mkdir(parents=True)
    (cd / "PAUSED").write_text("cloud data\n")
    (cd / "in-progress").write_text("step 3\n")
    (fake.dir / "calls.log").unlink()

    done = beta.run("--swap")

    assert done.returncode == 2 and "half done" in done.stderr
    assert "receive" not in fake.calls()


def test_on_the_beta_incoming_may_not_be_inside_the_checkout(fake, beta) -> None:
    beta.incoming = beta.live / "incoming"

    done = beta.run()

    assert done.returncode == 2 and "inside DATA_ROOT or the checkout" in done.stderr
    assert not beta.incoming.exists()


# --- box straight to beta: the owner's go and home's later ratings (2026-12-21) --------------


def test_on_the_beta_the_swap_refuses_without_the_owners_go(fake, beta) -> None:
    assert beta.run().returncode == 0
    fake.in_bucket("beta-go.txt").unlink()

    done = beta.run("--swap")

    assert done.returncode == 2 and "no owner's go for cloud-20261011" in done.stderr
    assert f"import-result.sh --approve-beta {fake.url}" in done.stderr
    assert "db --update-data" not in fake.calls()


def test_on_the_beta_the_swap_refuses_a_go_for_another_run(fake, beta) -> None:
    assert beta.run().returncode == 0
    write_go(fake, run="cloud-20261004")

    done = beta.run("--swap")

    assert done.returncode == 2 and "names run 'cloud-20261004'" in done.stderr
    assert "db --update-data" not in fake.calls()


def test_on_the_beta_the_swap_refuses_a_go_for_another_bundle(fake, beta) -> None:
    write_go(fake, bundle_sha256="0" * 64)
    assert beta.run().returncode == 0

    done = beta.run("--swap")

    assert done.returncode == 2 and "another bundle" in done.stderr
    assert "db --update-data" not in fake.calls()


def test_on_the_beta_the_swap_refuses_a_go_with_no_ratings_record(fake, beta) -> None:
    assert beta.run().returncode == 0
    write_go(fake, late_ratings="")

    done = beta.run("--swap")

    assert done.returncode == 2 and "no ratings record" in done.stderr


def test_on_the_beta_later_ratings_at_home_hold_the_swap_unless_accepted(fake, beta) -> None:
    assert beta.run().returncode == 0
    write_go(fake, late_ratings="yes", ratings_now="override=3:cc newest=20261012T000000Z")

    refused = beta.run("--swap")

    assert refused.returncode == 2
    assert "home's ratings changed after the box read them" in refused.stderr
    assert "db --update-data" not in fake.calls()
    done = beta.run("--accept-later-overrides", "--swap")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "db --update-data" in fake.calls()
    assert "--accept-later-overrides" in done.stdout


def test_on_the_beta_a_clean_go_lets_the_swap_run(fake, beta) -> None:
    assert beta.run().returncode == 0

    done = beta.run("--swap")

    assert done.returncode == 0, done.stdout + done.stderr
    assert f"the owner's go for build {BUILD}" in done.stdout


def test_on_the_beta_check_go_reads_the_go_and_installs_nothing(fake, beta) -> None:
    done = beta.run("--check-go")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "receive" not in fake.calls() and not beta.incoming.exists()
    fake.in_bucket("beta-go.txt").unlink()
    assert beta.run("--check-go").returncode == 2


def test_on_the_beta_the_code_stands_in_for_the_go_file(fake, beta) -> None:
    fake.in_bucket("beta-go.txt").unlink()
    code = ("--go", bundle_sha256(fake)[:12].upper(), "--accept-later-overrides")

    checked = beta.run("--check-go", *code)

    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert "receive" not in fake.calls() and not beta.incoming.exists()
    assert "Ratings changed on the PC after this build started" in checked.stdout
    assert beta.run().returncode == 0
    done = beta.run(*code, "--swap")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "db --update-data" in fake.calls() and "beta-go.txt" not in fake.calls()


def test_on_the_beta_the_code_alone_is_refused_as_it_cannot_see_later_ratings(fake, beta) -> None:
    # A clean go file is there too: with --go it is not read.
    code = ("--go", bundle_sha256(fake)[:12])
    assert beta.run().returncode == 0
    for step in ("--check-go", "--swap"):
        done = beta.run(step, *code)
        assert done.returncode == 2 and "--go also needs --accept-later-overrides" in done.stderr
    assert "db --update-data" not in fake.calls()


@pytest.mark.parametrize("code", ["0" * 12, "", "abc", "g" * 12, "0" * 64])
def test_on_the_beta_a_wrong_code_is_refused(fake, beta, code) -> None:
    assert beta.run().returncode == 0
    for step in ("--check-go", "--swap"):
        done = beta.run(step, "--go", code, "--accept-later-overrides")
        assert done.returncode == 2
        said = "is not for the map in" if code == "0" * 12 else "12-character approval code"
        assert said in done.stderr
    assert "db --update-data" not in fake.calls()


def test_on_the_beta_a_bundle_changed_since_the_code_is_refused(fake, beta) -> None:
    code = ("--go", bundle_sha256(fake)[:12], "--accept-later-overrides")
    assert beta.run("--check-go", *code).returncode == 0
    (fake.in_bucket("beta") / "SHA256SUMS").write_text("other sums")
    assert beta.run("--check-go", *code).returncode == 2
    assert beta.run().returncode == 0

    done = beta.run(*code, "--swap")

    assert done.returncode == 2 and "is not for the map in" in done.stderr
    assert "db --update-data" not in fake.calls()


# --- never an older map than the one served ---


@pytest.mark.parametrize("by_code", [False, True])
@pytest.mark.parametrize(
    ("served", "said"),
    [
        ("20261011T093013Z", "is older than the one the beta serves, 20261011T093013Z"),
        (f"{BUILD}-2", f"is older than the one the beta serves, {BUILD}-2"),
        ("by-hand", "cannot tell which build the beta serves"),
        (None, "cannot tell which build the beta serves"),
    ],
)
def test_on_the_beta_an_older_or_unknown_map_needs_its_own_option(
    fake, beta, served, said, by_code
) -> None:
    go = ("--go", bundle_sha256(fake)[:12], "--accept-later-overrides") if by_code else ()
    assert beta.run().returncode == 0
    if served:
        serve(beta, served, "ebike")  # one graph is enough: the newest one served counts
    else:
        (beta.data / "tiles" / "standard" / "current").unlink()
    for step in ("--check-go", "--swap"):
        done = beta.run(step, *go)
        assert done.returncode == 2 and said in done.stderr and "--allow-older-map" in done.stderr
    assert "db --update-data" not in fake.calls()

    done = beta.run("--swap", *go, "--allow-older-map")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "going ahead (--allow-older-map)" in done.stdout


@pytest.mark.parametrize("served", [BUILD, "20261011T093011Z", "20261011T093011Z-3"])
def test_on_the_beta_the_same_map_again_or_a_newer_one_passes(fake, beta, served) -> None:
    serve(beta, served)
    done = beta.run("--check-go")
    assert done.returncode == 0, done.stdout + done.stderr


def test_on_the_beta_a_bundle_is_as_old_as_its_oldest_graph(fake, beta) -> None:
    tiles = f"tiles=standard=20261011T093013Z ebike={BUILD}\n"
    (fake.in_bucket("beta") / "MANIFEST.txt").write_text(tiles)
    write_go(fake)
    serve(beta, "20261011T093013Z")
    done = beta.run("--check-go")
    assert done.returncode == 2 and f"build {BUILD}, is older" in done.stderr


def test_on_the_beta_a_second_suffix_is_compared_as_a_number(fake, beta) -> None:
    (fake.in_bucket("beta") / "MANIFEST.txt").write_text(f"tiles=standard={BUILD}-10\n")
    write_go(fake)
    serve(beta, f"{BUILD}-2")
    assert beta.run("--check-go").returncode == 0
    serve(beta, f"{BUILD}-11")
    assert beta.run("--check-go").returncode == 2


def test_on_the_beta_a_bundle_that_names_no_build_is_refused(fake, beta) -> None:
    (fake.in_bucket("beta") / "MANIFEST.txt").write_text("bundle_format=1\n")
    write_go(fake)
    done = beta.run("--check-go")
    assert done.returncode == 2 and "cannot tell which build this run's map is" in done.stderr


def test_the_beta_flags_are_refused_at_home(fake, result) -> None:
    for flags in (("--go", "0" * 12), ("--allow-older-map",)):
        done = importing(fake, result, *flags, "--swap")
        assert done.returncode == 2 and "are --beta's" in done.stderr
    for flag in ("--accept-later-overrides", "--check-go"):
        done = importing(fake, result, flag, "--swap")
        assert done.returncode == 2 and "at home: --swap RUN_URL --" in done.stderr
    assert "import_cloud_build" not in fake.calls()


def _approvable(fake, ratings_at_launch: str | None) -> None:
    beta_dir = fake.in_bucket("beta")
    beta_dir.mkdir()
    (beta_dir / "MANIFEST.txt").write_text(f"bundle_format=1\ntiles=standard={BUILD}\n")
    (beta_dir / "SHA256SUMS").write_text("sums\n")
    in_dir = fake.in_bucket("in")
    in_dir.mkdir(exist_ok=True)
    launch = f"ratings={ratings_at_launch}\n" if ratings_at_launch else ""
    (in_dir / "MANIFEST.txt").write_text(f"run=cloud-20261011\nread_at=20261011T070000Z\n{launch}")


def _go(fake) -> dict[str, str]:
    lines = fake.in_bucket("beta-go.txt").read_text().splitlines()
    return dict(line.split("=", 1) for line in lines)


def test_approve_beta_needs_this_build_installed_and_reviewed_at_home(fake, result) -> None:
    _approvable(fake, None)

    done = importing(fake, result, "--approve-beta")

    assert done.returncode == 2 and "review it first" in done.stderr
    assert not fake.in_bucket("beta-go.txt").exists()


def test_approve_beta_refuses_a_bundle_of_another_build(fake, result) -> None:
    _approvable(fake, None)
    (fake.in_bucket("beta") / "MANIFEST.txt").write_text("tiles=standard=20261004T000000Z\n")
    assert importing(fake, result).returncode == 0

    done = importing(fake, result, "--approve-beta")

    assert done.returncode == 2 and f"is not build {BUILD}" in done.stderr
    assert not fake.in_bucket("beta-go.txt").exists()


def test_approve_beta_records_the_go_for_this_bundle(fake, result) -> None:
    _approvable(
        fake, "override=2:aa junction_override=1:bb avoid_junction=0:- newest=20261010T000000Z"
    )
    assert importing(fake, result).returncode == 0

    done = importing(fake, result, "--approve-beta")

    assert done.returncode == 0, done.stdout + done.stderr
    go = _go(fake)
    beta_dir = fake.in_bucket("beta")
    digest = hashlib.sha256(
        (beta_dir / "MANIFEST.txt").read_bytes() + (beta_dir / "SHA256SUMS").read_bytes()
    ).hexdigest()
    assert go["run"] == "cloud-20261011" and go["build"] == BUILD
    assert go["bundle_sha256"] == digest and go["late_ratings"] == "no"
    assert "WARNING" not in done.stdout and "ship-held" in done.stdout
    # It reads; the PC's own map is not swapped.
    assert "--confirm" not in fake.calls()


@pytest.mark.parametrize(
    ("launch", "now"),
    [
        # a rating changed since launch (a withdrawal leaves no newer time)
        (
            "override=2:aa junction_override=1:bb newest=20261010T000000Z",
            "override=2:aa junction_override=0:- newest=20261010T000000Z",
        ),
        # a run launched before the fingerprint: a time after read_at
        (None, "override=3:cc junction_override=1:bb newest=20261011T090000Z"),
    ],
    ids=["fingerprint", "read_at"],
)
def test_approve_beta_marks_ratings_changed_after_the_box_read_them(
    fake, result, launch, now
) -> None:
    _approvable(fake, launch)
    assert importing(fake, result).returncode == 0
    (fake.dir / "ratings").write_text(now + "\n")

    done = importing(fake, result, "--approve-beta")

    assert done.returncode == 0, done.stdout + done.stderr
    assert _go(fake)["late_ratings"] == "yes"
    assert "--accept-later-overrides" in done.stdout


@pytest.mark.parametrize(
    ("newest", "late"), [("20261010T000000Z", "no"), ("20261011T090000Z", "yes")]
)
def test_approve_beta_compares_times_only_with_a_fingerprint_made_another_way(
    fake, result, newest, late
) -> None:
    # A launch fingerprint from before fp=2 (v0.46.0's one-string hash) never equals one
    # made now, so the go falls back to read_at rather than always marking ratings late.
    _approvable(
        fake, "override=2:aa junction_override=1:bb avoid_junction=0:- newest=20261010T000000Z"
    )
    assert importing(fake, result).returncode == 0
    now = f"fp=2 override=2:dd junction_override=1:ee avoid_junction=0:- newest={newest}"
    (fake.dir / "ratings").write_text(now + "\n")

    done = importing(fake, result, "--approve-beta")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "made another way" in done.stdout and "comparing times only" in done.stdout
    assert _go(fake)["late_ratings"] == late and _go(fake)["ratings_launch"] == "none"


def test_the_go_written_at_home_lets_the_beta_swap_run(fake, result, beta) -> None:
    fake.in_bucket("beta-go.txt").unlink()
    in_dir = fake.in_bucket("in")
    in_dir.mkdir(exist_ok=True)
    (in_dir / "MANIFEST.txt").write_text("read_at=20261011T070000Z\n")
    assert importing(fake, result).returncode == 0
    assert importing(fake, result, "--approve-beta").returncode == 0
    assert beta.run().returncode == 0

    done = beta.run("--swap")

    assert done.returncode == 0, done.stdout + done.stderr


def test_the_pc_swap_reads_no_go(fake, result) -> None:
    assert importing(fake, result).returncode == 0

    done = importing(fake, result, "--swap")

    assert done.returncode == 0, done.stderr
    assert "beta-go" not in fake.calls() and "junction_override" not in fake.calls()


def test_the_box_sends_home_the_clipped_extract_the_build_read(fake, home) -> None:
    _, home_data = home
    (home_data / "extracts" / "source.osm.pbf").write_text("clipped")
    (home_data / "extracts" / "source.made-from.json").write_text("{}")
    (home_data / "extracts" / "merged.osm.pbf").write_text("too big to send")
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("todo\ndoing\nsucceeded\n")
    built_tiles(fake.root / "box" / "data")

    done, _ = box(fake)

    assert done.returncode == 0, done.stdout + done.stderr
    out = fake.in_bucket("out")
    listed = subprocess.run(
        ["tar", "-tf", str(out / "extract.tar")], capture_output=True, text=True, check=True
    ).stdout.split()
    assert sorted(listed) == ["source.made-from.json", "source.osm.pbf"]
    assert "extract.tar" in (out / "SHA256SUMS").read_text()


def test_a_box_whose_rebuild_left_no_extract_sends_none(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("todo\ndoing\nsucceeded\n")
    built_tiles(fake.root / "box" / "data")

    done, _ = box(fake)

    assert done.returncode == 0, done.stdout + done.stderr
    assert not (fake.in_bucket("out") / "extract.tar").exists()
    assert "no clipped extract" in done.stdout


def test_the_import_unpacks_the_builds_extract_for_the_after_build_steps(fake, result) -> None:
    out = fake.in_bucket("out")
    box_extract = fake.root / "boxextract"
    box_extract.mkdir()
    (box_extract / "source.osm.pbf").write_text("clipped")
    subprocess.run(
        ["tar", "-C", str(box_extract), "-cf", str(out / "extract.tar"), "source.osm.pbf"],
        check=True,
    )
    subprocess.run(
        "sha256sum -- MANIFEST.txt staging.dump tiles-*.tar extract.tar > SHA256SUMS",
        shell=True,
        cwd=out,
        check=True,
    )
    _, data = result

    done = importing(fake, result)

    assert done.returncode == 0, done.stdout + done.stderr
    unpacked = data / "rebuild" / "cloud-extracts" / BUILD / "source.osm.pbf"
    assert unpacked.read_text() == "clipped"
    assert str(unpacked) in done.stdout


def test_an_extract_without_its_record_is_still_sent(fake, home) -> None:
    _, home_data = home
    (home_data / "extracts" / "source.osm.pbf").write_text("clipped")
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("todo\ndoing\nsucceeded\n")
    built_tiles(fake.root / "box" / "data")

    done, _ = box(fake)

    assert done.returncode == 0, done.stdout + done.stderr
    listed = subprocess.run(
        ["tar", "-tf", str(fake.in_bucket("out") / "extract.tar")],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert listed == ["source.osm.pbf"]


@pytest.mark.parametrize("served", ["20261002T000000Z", "20261002T000000Z-1"])
def test_an_import_keeps_only_its_own_and_the_served_builds_extracts(fake, result, served) -> None:
    """The served one is what spot_fix_routers reads until the swap."""
    _, data = result
    extracts = data / "rebuild" / "cloud-extracts"
    for build in ("20261001T000000Z", "20261002T000000Z", BUILD):
        (extracts / build).mkdir(parents=True)
        (extracts / build / "source.osm.pbf").write_text("old")
    (data / "tiles" / "standard").mkdir()
    (data / "tiles" / "standard" / "current").symlink_to(served)

    done = importing(fake, result)

    assert done.returncode == 0, done.stdout + done.stderr
    # An old run sent no extract, so there is none of its own.
    assert [p.name for p in extracts.iterdir()] == ["20261002T000000Z"]


# --- the after-build files and new elevation tiles ------------------------------------


def tar_names(path: Path) -> list[str]:
    listed = subprocess.run(["tar", "-tf", str(path)], capture_output=True, text=True, check=True)
    return sorted(n.removeprefix("./") for n in listed.stdout.split() if not n.endswith("/"))


def box_run_with_extract(fake, home, *extra: str, **env: str):
    _, home_data = home
    (home_data / "extracts" / "source.osm.pbf").write_text("clipped")
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")
    return box(fake, *extra, **env)


def test_the_box_builds_climbs_intervals_and_places_after_the_wait_before_the_rename(
    fake, home
) -> None:
    done, _ = box_run_with_extract(fake, home)

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    order = [
        "run_rebuild_now --fresh",
        "SELECT status FROM procrastinate_jobs",
        "./manage.py build_climbs --schema live",
        "./manage.py build_intervals --schema live",
        "scripts/refresh_places.py --pbf /data/extracts/source.osm.pbf",
        "ALTER SCHEMA live RENAME TO staging",
    ]
    positions = [calls.index(step) for step in order]
    assert positions == sorted(positions), f"steps out of order:\n{calls}"
    work = fake.root / "home" / "cloud-runs" / "cloud-20261011"
    tree = work / "places-tree"
    assert f"worktree add --quiet --detach {tree} {COMMIT}" in calls, "the manifest's commit"
    assert f"-v {tree}:/work" in calls and "-e HOME=/after" in calls
    assert not tree.exists(), "the worktree is removed"
    assert not (fake.root / "box" / "build" / "frontend").exists(), "~/rm-build is untouched"

    out = fake.in_bucket("out")
    assert tar_names(out / "after-build.tar") == [
        "barrier-census-2026-12-01.md",
        "climbs.json",
        "intervals.json",
        "places-report.txt",
        "places/frontend/src/amenity-data/food.json",
        "places/src/core/geodata/barriers.json",
    ], "only the changed files, with the report and the census"
    assert (
        "extras=noteless-ratings.jsonl.gz noteless-ratings-summary.json unshown-notes.jsonl.gz "
        "rated-junctions.jsonl.gz rated-roads.jsonl.gz change-report.html after-build.tar\n"
        in (out / "MANIFEST.txt").read_text()
    )
    assert not (out / "elevation-new.tar").exists(), "no new tiles, no tar"
    assert "after-build.tar" in (out / "SHA256SUMS").read_text()
    assert subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=out).returncode == 0


REFRESH = re.compile(r"--entrypoint python3 (\w+) scripts/refresh_places\.py")


def places_beside(fake, home, status: str, fetched_by: int = 7) -> Path:
    """A run whose rebuild (job 7) has fetched its extract, as its stage timings say; returns
    the places step's folder."""
    _, home_data = home
    (home_data / "extracts" / "source.osm.pbf").write_text("clipped")
    assert send(fake, home).returncode == 0
    data = fake.root / "box" / "data"
    built_tiles(data)
    reports = data / "rebuild" / "reports"
    reports.mkdir(parents=True)
    stages = [{"stage": "fetch_extract", "outcome": "completed"}]
    (reports / "stage-timings.json").write_text(
        json.dumps({"runs": [{"job_id": fetched_by, "stages": stages}]})
    )
    (fake.dir / "job_status").write_text(status)
    return fake.root / "home" / "cloud-runs" / "cloud-20261011" / "places"


def refreshed(fake) -> bool:
    names = tar_names(fake.in_bucket("out") / "after-build.tar")
    return "places/frontend/src/amenity-data/food.json" in names and "made" not in names


def test_the_places_are_made_beside_the_build_and_taken_after_it(fake, home) -> None:
    places_beside(fake, home, "doing\n" * 3 + "succeeded\n")

    done, _ = box(fake, CLOUD_POLL_S="1")

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    assert REFRESH.findall(calls) == ["places"], "once, in a service no sampler takes for the build"
    assert calls.index("refresh_places.py") < calls.index("build_climbs")
    assert "places refreshed: 2 files changed" in done.stdout
    assert refreshed(fake)
    override = (fake.root / "box" / "build" / "compose.override.yaml").read_text()
    assert "extends: { file: compose.yaml, service: rebuild }" in override


def test_the_places_wait_for_this_jobs_fetch(fake, home) -> None:
    """An extract from an earlier run lies there until the fetch: nothing starts from it."""
    places_beside(fake, home, "doing\n" * 3 + "succeeded\n", fetched_by=6)

    done, _ = box(fake, CLOUD_POLL_S="1")

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    assert REFRESH.findall(calls) == ["rebuild"], "made after the build, as before"
    assert calls.index("build_climbs") < calls.index("refresh_places.py")
    assert refreshed(fake)


def test_a_replaced_extract_has_the_places_made_again_from_it(fake, home) -> None:
    folder = places_beside(fake, home, "doing\n" * 6 + "succeeded\n")
    (fake.dir / "places_replace").touch()

    done, data = box(fake, CLOUD_POLL_S="1")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "a retry replaced the extract" in done.stdout
    assert REFRESH.findall(fake.calls()) == ["places", "places"]
    assert "docker rm -f rm-box-places" in fake.calls()
    inode = (data / "extracts" / "source.osm.pbf").stat().st_ino
    assert (folder / "made").read_text().startswith(f"{inode} ")
    assert refreshed(fake)


def test_places_that_read_a_replaced_extract_are_never_sent(fake, home) -> None:
    """Replaced after the last poll of the wait: step after sees it and makes them again."""
    places_beside(fake, home, "doing\nsucceeded\n")
    (fake.dir / "places_replace").touch()

    done, _ = box(fake, CLOUD_POLL_S="3")

    assert done.returncode == 0, done.stdout + done.stderr
    assert REFRESH.findall(fake.calls()) == ["places", "rebuild"]
    assert refreshed(fake)


def test_places_that_fail_beside_the_build_are_made_after_it(fake, home) -> None:
    places_beside(fake, home, "doing\n" * 4 + "succeeded\n")
    (fake.dir / "places_fails_once").touch()

    done, _ = box(fake, CLOUD_POLL_S="1")

    assert done.returncode == 0, done.stdout + done.stderr
    assert REFRESH.findall(fake.calls()) == ["places", "rebuild"], "one try beside the build"
    assert "WARNING: no places" not in done.stdout and refreshed(fake)


def test_places_that_hang_never_hold_the_map(fake, home) -> None:
    places_beside(fake, home, "doing\ndoing\nsucceeded\n")
    (fake.dir / "places_hang").touch()

    done, _ = box(fake, CLOUD_POLL_S="1", CLOUD_PLACES_LIMIT_S="4")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: no places from this run" in done.stdout
    assert REFRESH.findall(fake.calls()) == ["places"], "not started again after the limit"
    assert tar_names(fake.in_bucket("out") / "after-build.tar") == [
        "climbs.json",
        "intervals.json",
        "places-report.txt",
    ]


def went_home_without_places(fake, done, limit: int = 6) -> None:
    assert done.returncode == 0, done.stdout + done.stderr
    said = f"stopped at the {limit} s limit, and the map goes on without them"
    assert f"WARNING: no places from this run: {said}" in done.stdout
    out = fake.in_bucket("out")
    assert tar_names(out / "after-build.tar") == [
        "climbs.json",
        "intervals.json",
        "places-report.txt",
    ]
    report = fake.root / "home" / "cloud-runs" / "cloud-20261011" / "after" / "places-report.txt"
    assert report.read_text().startswith(f"NO PLACES FILES FROM THIS RUN: {said}\n")
    assert {f"tiles-{v}.tar" for v in VARIANTS} <= {p.name for p in out.iterdir()}
    assert not places_running(fake)


def held(done, since: str = "") -> int:
    """Seconds from the wait for the places (or from `since`, HH:MM:SS) to the warning that there
    are none."""
    at = [
        re.search(rf"(\d\d):(\d\d):(\d\d)Z?\]? .*{line}", done.stdout)
        for line in ("waiting for the places files", "WARNING: no places")
    ]
    assert all(at), done.stdout
    if since:
        at[0] = re.fullmatch(r"(\d\d):(\d\d):(\d\d)", since)
    began, ended = (int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) for m in at)
    return (ended - began) % 86400


def test_a_docker_that_hangs_on_the_places_container_never_holds_the_map(fake, home) -> None:
    places_beside(fake, home, "doing\nsucceeded\n")
    (fake.dir / "rm_hang").touch()

    done, _ = box(fake, CLOUD_POLL_S="1", CLOUD_PLACES_LIMIT_S="6")

    went_home_without_places(fake, done)
    assert held(done) < 50, "the limit, and at most 35 s for stopping it"


def test_both_tries_at_the_places_share_one_limit(fake, home) -> None:
    """The first fails half way to the limit and the second hangs: not a second limit's wait,
    which would end a whole limit or more after the first failed. Half the limit is the slack a
    slow box has, both for starting the second and for stopping it."""
    places_beside(fake, home, "doing\nsucceeded\n")
    (fake.dir / "places_fails_late").write_text("10")

    done, _ = box(fake, CLOUD_POLL_S="1", CLOUD_PLACES_LIMIT_S="20")

    went_home_without_places(fake, done, limit=20)
    assert REFRESH.findall(fake.calls()) == ["places", "rebuild"]
    failed_at = (fake.dir / "places_failed_at").read_text().strip()
    assert held(done, since=failed_at) < 20


def places_running(fake) -> bool:
    found = subprocess.run(["pgrep", "-f", f"box-places.sh {fake.root}/"], capture_output=True)
    return found.returncode == 0


def test_a_failed_build_stops_the_places(fake, home) -> None:
    places_beside(fake, home, "doing\ndoing\nfailed\n")
    (fake.dir / "places_hang").touch()

    done, _ = box(fake, CLOUD_POLL_S="1")

    assert done.returncode == 1
    assert REFRESH.findall(fake.calls()) == ["places"]
    assert "docker rm -f rm-box-places" in fake.calls().split("refresh_places.py")[1]
    assert not places_running(fake)


def test_after_a_reclaim_the_places_are_started_again_and_finished_ones_kept(fake, home) -> None:
    folder = places_beside(fake, home, "")
    (fake.dir / "places_hang").touch()
    reclaimed_mid_run(fake, until="refresh_places.py")
    assert not places_running(fake) and not (folder / "made").exists()

    (fake.dir / "places_hang").unlink()
    reclaimed_mid_run(fake, until=lambda: (folder / "made").exists())
    assert REFRESH.findall(fake.calls()) == ["places", "places"], "started again"

    (fake.dir / "job_status").write_text("doing\ndoing\nsucceeded\n")
    built_tiles(fake.root / "box" / "data")
    done, _ = box(fake, "--from-boot", CLOUD_POLL_S="1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert REFRESH.findall(fake.calls()) == ["places", "places"], "the finished files are kept"
    assert refreshed(fake)


def test_the_graphs_go_home_without_the_loose_tiles_they_were_packed_from(fake, home) -> None:
    done, _ = box_run_with_extract(fake, home)

    assert done.returncode == 0, done.stdout + done.stderr
    for variant in VARIANTS:
        assert tar_names(fake.in_bucket("out") / f"tiles-{variant}.tar") == [
            f"{variant}/{BUILD}/tiles.tar"
        ]


def test_shipping_loose_tiles_a_cloud_build_lacks_is_refused_by_name(fake, home) -> None:
    live, data = home
    (live / "compose.yaml").write_text("")
    build = data / "tiles" / "standard" / BUILD
    build.mkdir(parents=True)
    (build.parent / "current").symlink_to(BUILD)
    for name in ("tiles.tar", "admin.sqlite", "tz_world.sqlite", "build-config.json"):
        (build / name).write_text(name)

    without = ("elevation", "basemap", "photon", "transit", "packs", "frontend", "db")
    done = fake.run(
        REPO / "scripts" / "beta" / "ship-data.sh",
        "--live-dir", str(live), "--stage", str(fake.root / "stage"), "--no-transfer",
        "--with-tile-dirs", *(arg for part in without for arg in ("--without", part)),
    )  # fmt: skip

    assert done.returncode == 2
    assert f"--with-tile-dirs: standard/{BUILD} has no unpacked tiles/" in done.stderr


def test_a_failing_after_step_is_a_warning_and_the_run_still_uploads(fake, home) -> None:
    (fake.dir / "climbs_fails").touch()
    (fake.dir / "places_fails").touch()

    done, _ = box_run_with_extract(fake, home)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: no climbs.json from this run" in done.stdout
    assert "WARNING: no places from this run" in done.stdout
    out = fake.in_bucket("out")
    assert tar_names(out / "after-build.tar") == ["intervals.json", "places-report.txt"]
    assert (
        "Traceback: no osmium"
        in (
            fake.root / "home" / "cloud-runs" / "cloud-20261011" / "after" / "places-report.txt"
        ).read_text()
    )
    assert {f"tiles-{v}.tar" for v in VARIANTS} <= {p.name for p in out.iterdir()}
    assert (out / "SHA256SUMS").is_file() and "sudo poweroff" in fake.calls()


def test_the_box_lists_the_noteless_ratings_and_sends_them_home(fake, home) -> None:
    done, data = box_run_with_extract(fake, home)

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    line = next(c for c in calls.splitlines() if "noteless_ratings" in c)
    assert "--schema live --out /data/rebuild/noteless --pbf /data/extracts/source.osm.pbf" in line
    assert calls.index("SELECT status FROM procrastinate_jobs") < calls.index("noteless_ratings")
    assert calls.index("noteless_ratings") < calls.index("ALTER SCHEMA live RENAME TO staging")
    out = fake.in_bucket("out")
    assert (out / "noteless-ratings-summary.json").read_text() == '{"stretches": 1}\n'
    assert (out / "noteless-ratings.jsonl.gz").is_file()
    sums = (out / "SHA256SUMS").read_text()
    assert " noteless-ratings.jsonl.gz\n" in sums and " noteless-ratings-summary.json\n" in sums
    assert " unshown-notes.jsonl.gz\n" in sums
    assert re.search(
        r"^extras=.*noteless-ratings\.jsonl\.gz", (out / "MANIFEST.txt").read_text(), re.M
    )
    assert "noteless" not in tar_names(out / "after-build.tar")
    assert not (data / "rebuild" / "noteless").exists(), "the box's copy is cleared"


def test_a_failing_noteless_list_is_a_warning(fake, home) -> None:
    (fake.dir / "noteless_fails").touch()

    done, _ = box_run_with_extract(fake, home)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: no noteless ratings list from this run" in done.stdout
    out = fake.in_bucket("out")
    assert not (out / "noteless-ratings.jsonl.gz").exists()
    assert "noteless" not in (out / "MANIFEST.txt").read_text()
    assert (out / "SHA256SUMS").is_file() and "climbs.json" in tar_names(out / "after-build.tar")


def test_a_resumed_run_skips_the_after_step_it_finished(fake, home) -> None:
    assert box_run_with_extract(fake, home)[0].returncode == 0
    state = fake.root / "home" / "cloud-runs" / "cloud-20261011" / "state"
    (state / "export.done").unlink()
    (state / "upload.done").unlink()
    (fake.dir / "calls.log").unlink()
    (fake.dir / "powered_off").unlink()

    done, _ = box(fake)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "build_climbs" not in fake.calls() and "refresh_places" not in fake.calls()
    assert "climbs.json" in tar_names(fake.in_bucket("out") / "after-build.tar")


def test_only_elevation_tiles_the_inputs_lack_are_sent_home(fake, home) -> None:
    new = fake.dir / "new_tiles" / "N38"
    new.mkdir(parents=True)
    (new / "N38W077.hgt").write_text("a new area's tile")

    done, _ = box_run_with_extract(fake, home)

    assert done.returncode == 0, done.stdout + done.stderr
    out = fake.in_bucket("out")
    assert tar_names(out / "elevation-new.tar") == ["elevation/N38/N38W077.hgt"]
    assert (
        "extras=elevation-new.tar noteless-ratings.jsonl.gz noteless-ratings-summary.json "
        "unshown-notes.jsonl.gz rated-junctions.jsonl.gz rated-roads.jsonl.gz "
        "change-report.html after-build.tar\n" in (out / "MANIFEST.txt").read_text()
    )
    assert "elevation-new.tar" in (out / "SHA256SUMS").read_text()


def with_extras(fake, *, tiles: dict[str, str] | None = None, after: bool = False) -> Path:
    """Adds the box's extras to the result fixture's out/, as box-rebuild.sh leaves them."""
    out = fake.in_bucket("out")
    names = []
    if tiles:
        src = fake.root / "boxelev"
        for rel, body in tiles.items():
            (src / "elevation" / rel).parent.mkdir(parents=True, exist_ok=True)
            (src / "elevation" / rel).write_text(body)
        members = [f"elevation/{rel}" for rel in tiles]
        subprocess.run(
            ["tar", "-C", str(src), "-cf", str(out / "elevation-new.tar"), *members], check=True
        )
        names.append("elevation-new.tar")
    if after:
        src = fake.root / "boxafter"
        (src / "places" / "src" / "core" / "geodata").mkdir(parents=True)
        (src / "places" / "src" / "core" / "geodata" / "barriers.json").write_text("{}")
        (src / "climbs.json").write_text("{}")
        (src / "places-report.txt").write_text("- barriers: 1 -> 2\n")
        subprocess.run(
            ["tar", "-C", str(src), "-cf", str(out / "after-build.tar"), "."], check=True
        )
        names.append("after-build.tar")
    with (out / "MANIFEST.txt").open("a") as manifest:
        manifest.write(f"extras={' '.join(names)}\n")
    subprocess.run(
        "sha256sum -- MANIFEST.txt staging.dump tiles-*.tar " + " ".join(names) + " > SHA256SUMS",
        shell=True,
        cwd=out,
        check=True,
    )
    return out


def test_the_import_adds_new_elevation_tiles_and_never_overwrites_one(fake, result) -> None:
    _, data = result
    mine = data / "elevation" / "N38" / "N38W077.hgt"
    mine.parent.mkdir(parents=True)
    mine.write_text("the tile here")
    with_extras(fake, tiles={"N38/N38W077.hgt": "the box's", "N39/N39W077.hgt": "new"})

    done = importing(fake, result)

    assert done.returncode == 0, done.stdout + done.stderr
    assert mine.read_text() == "the tile here"
    assert (data / "elevation" / "N39" / "N39W077.hgt").read_text() == "new"
    assert "--skip-old-files" in fake.calls()
    # A folder the tar adds takes elevation/'s owner (uid 10001 at home), never root's.
    assert f"chown --reference={data}/elevation {data}/elevation/N39\n" in fake.calls()

    (fake.dir / "staging_absent").write_text("f\n")
    again = importing(fake, result)
    assert again.returncode == 0, again.stdout + again.stderr
    assert mine.read_text() == "the tile here"
    assert sorted(p.name for p in (data / "elevation").rglob("*.hgt")) == [
        "N38W077.hgt",
        "N39W077.hgt",
    ]


def test_the_import_refuses_an_extra_that_does_not_match_its_checksum(fake, result) -> None:
    out = with_extras(fake, tiles={"N39/N39W077.hgt": "new"})
    with (out / "elevation-new.tar").open("ab") as tar:
        tar.write(b"\0")

    done = importing(fake, result)

    assert done.returncode == 2 and "does not match SHA256SUMS" in done.stderr
    assert not (result[1] / "elevation" / "N39").exists()
    assert_nothing_installed(fake, result[1])


def test_the_import_refuses_a_named_extra_that_did_not_arrive(fake, result) -> None:
    out = fake.in_bucket("out")
    with (out / "MANIFEST.txt").open("a") as manifest:
        manifest.write("extras=after-build.tar\n")
    subprocess.run(
        "sha256sum -- MANIFEST.txt staging.dump tiles-*.tar > SHA256SUMS",
        shell=True,
        cwd=out,
        check=True,
    )

    done = importing(fake, result)

    assert done.returncode == 2 and "names after-build.tar" in done.stderr
    assert "import_cloud_build" not in fake.calls()


def test_the_import_unpacks_the_after_build_files_and_lists_their_copies(fake, result) -> None:
    with_extras(fake, after=True)

    done = importing(fake, result)

    assert done.returncode == 0, done.stdout + done.stderr
    stage = fake.root / "home" / "cloud-runs" / "cloud-20261011" / "out"
    unpacked = stage / "after-build"
    assert (unpacked / "climbs.json").is_file()
    assert f"cp {unpacked}/climbs.json frontend/src/climb-data/climbs.json" in done.stdout
    assert "intervals.json" not in done.stdout, "only what the box sent"
    assert (
        f"cp {unpacked}/places/src/core/geodata/barriers.json src/core/geodata/barriers.json"
        in done.stdout
    )
    assert f"{unpacked}/places-report.txt" in done.stdout


# --- the extras: topo lines (--contours) and place search (--photon) -------------------

PHOTON_IMAGE = re.search(
    r"^ *image: *(\S*photon-docker\S*)$", (REPO / "compose.yaml").read_text(), re.M
).group(1)

FAKE_CURL = r"""#!/usr/bin/env bash
printf 'curl %s\n' "$*" >>"$FAKE_DIR/calls.log"
# FAKE_DIR/curl_down: nothing answers (census.gov down).
[ -e "$FAKE_DIR/curl_down" ] && exit 7
while [ $# -gt 0 ]; do [ "$1" = -o ] && out=$2; shift; done
echo "downloaded" >"$out"
"""

# scripts/import_photon.sh on the box: its two print modes, and an import that writes an
# index (FAKE_DIR/photon_fails: the md5 check fails, and nothing is written).
FAKE_IMPORT_PHOTON = r"""#!/usr/bin/env bash
case "$1" in
  --print-image) echo "IMAGE"; exit 0 ;;
  --print-boxes) echo "-78.05,38.2,-76.02,39.72"; echo "-78.76,37.1,-76.02,38.2"; exit 0 ;;
esac
printf 'import_photon %s areas=%s\n' "$*" "$RM_COVERAGE_AREAS" >>"$FAKE_DIR/calls.log"
[ -e "$FAKE_DIR/photon_fails" ] && { echo "md5sum: WARNING: 1 checksum did NOT match" >&2; exit 1; }
mkdir -p "$2/photon_data/node_1"
echo index >"$2/photon_data/node_1/segments"
""".replace("IMAGE", PHOTON_IMAGE)


@pytest.fixture
def extras_env(fake):
    """The environment for a box run with --contours or --photon: fake curl and import_photon.sh."""
    env = {}
    for name, body in (("curl", FAKE_CURL), ("import_photon", FAKE_IMPORT_PHOTON)):
        path = fake.root / "bin" / name
        path.write_text(body)
        path.chmod(0o755)
    env["CLOUD_CURL"] = str(fake.root / "bin" / "curl")
    env["CLOUD_IMPORT_PHOTON"] = str(fake.root / "bin" / "import_photon")
    return env


def box_run(fake, home, *extra: str, **env: str):
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")
    return box(fake, *extra, **env)


def test_the_extras_are_off_by_default(fake, home) -> None:
    done, _ = box_run(fake, home)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "Test 9 of 9: the pipeline's own checks" in done.stdout and "Test 10" not in done.stdout
    assert not (fake.root / "home" / "cloud-runs" / "cloud-20261011" / "extras").exists()
    calls = fake.calls()
    assert "build_contours.py" not in calls and "curl" not in calls, "nothing downloaded"
    names = {p.name for p in fake.in_bucket("out").iterdir()}
    assert "contours.pmtiles" not in names and "photon.tar" not in names


def test_contours_and_photon_are_built_beside_the_rebuild_and_come_home_checksummed(
    fake, home, extras_env
) -> None:
    done, _ = box_run(fake, home, "--contours", "--photon", **extras_env)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "Test 6 of 11: room for the topo lines (--contours), about 16 GB more ... PASS" in (
        done.stdout
    )
    assert "Test 7 of 11: room for the place search index (--photon)" in done.stdout
    calls = fake.calls()
    # Started after the images, beside the rebuild; the export after both.
    assert calls.index("compose build api rebuild") < calls.index("build_contours.py")
    assert calls.index("compose build api rebuild") < calls.index("import_photon")
    assert calls.index("import_photon") < calls.index("ALTER SCHEMA live RENAME TO staging")
    contours = next(line for line in calls.splitlines() if "build_contours.py" in line)
    work = fake.root / "home" / "cloud-runs" / "cloud-20261011"
    # Auto: 64 GiB less the 44G rebuild, PostGIS's 4G, the system's 2G and Photon's 3G.
    assert "--memory 11264m --memory-swap 11264m" in contours, contours
    assert f"{work}/extras/contours/work:/work" in contours
    assert "basemap" not in contours, "never the served basemap"
    assert "photon-dump-usa-1.0-latest.jsonl.zst.md5" in calls
    assert "--speed-time 120" in calls, "a stalled download gives up and resumes"
    assert "areas=dc-baltimore" in calls, "the run's coverage areas"

    out = fake.in_bucket("out")
    assert (out / "contours.pmtiles").read_text() == "topo\n"
    listed = subprocess.run(["tar", "-tf", str(out / "photon.tar")], capture_output=True, text=True)
    assert "./photon_data/node_1/segments" in listed.stdout
    manifest = (out / "MANIFEST.txt").read_text()
    assert re.search(r"^extras=.*contours\.pmtiles.*photon\.tar", manifest, re.M), manifest
    assert f"photon_image={PHOTON_IMAGE}\n" in manifest
    assert "photon_boxes=-78.05,38.2,-76.02,39.72 -78.76,37.1,-76.02,38.2\n" in manifest
    sums = (out / "SHA256SUMS").read_text()
    assert " contours.pmtiles\n" in sums and " photon.tar\n" in sums
    assert subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=out).returncode == 0
    # The dump and the unpacked index are gone once the tar is made.
    assert not (work / "extras" / "photon" / "photon-dump-usa-1.0-latest.jsonl.zst").exists()
    assert not (work / "extras" / "photon" / "index").exists()


def test_with_the_extras_on_postgis_gives_up_their_caps(fake, home, extras_env) -> None:
    # Auto: the topo lines take what is left, so PostGIS keeps its 4G.
    override, _ = _box_settings(
        fake, home, 64 * 1024 * 1024, 8, "--contours", "--photon", **extras_env
    )
    assert override["services"]["postgis"]["deploy"]["resources"]["limits"]["memory"] == "4096M"


@pytest.mark.parametrize(("slow", "reserve"), [(True, 28), (False, 12)])
def test_packing_leaves_the_room_an_extra_still_at_work_may_take(
    fake, home, ship_data, extras_env, slow, reserve
) -> None:
    """The export's 1 GB and a little, 10 GB more, and the topo lines' 16 GB until built."""
    if slow:
        (fake.dir / "contours_slow").touch()
    done, _ = box_run(
        fake,
        home,
        "--contours",
        "--beta-bundle",
        "--pack-graphs",
        CLOUD_SHIP_DATA=str(ship_data),
        **extras_env,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    asked = next(line for line in fake.calls().splitlines() if line.startswith("ship-data"))
    assert asked.endswith(f"--pack-keep-free {reserve}"), asked


def test_contours_memory_sets_the_topo_lines_cap_and_postgis_keeps_the_rest(
    fake, home, extras_env
) -> None:
    # 64 GiB less the 44G rebuild, 2 GiB for the system, 4 GB contours and 3 GB Photon.
    override, _ = _box_settings(
        fake,
        home,
        64 * 1024 * 1024,
        8,
        "--contours",
        "--photon",
        "--contours-memory",
        "4G",
        **extras_env,
    )
    assert override["services"]["postgis"]["deploy"]["resources"]["limits"]["memory"] == "11264M"
    contours = next(line for line in fake.calls().splitlines() if "build_contours.py" in line)
    assert "--memory 4096m --memory-swap 4096m" in contours, contours


def test_auto_contours_memory_stops_at_16g_on_a_large_box(fake, home, extras_env) -> None:
    # 128 GiB: 128 - 44 - 2 is 82 GiB beside the rebuild; the topo lines take 16, PostGIS 66.
    override, _ = _box_settings(fake, home, 128 * 1024 * 1024, 8, "--contours", **extras_env)
    contours = next(line for line in fake.calls().splitlines() if "build_contours.py" in line)
    assert "--memory 16384m" in contours, contours
    assert override["services"]["postgis"]["deploy"]["resources"]["limits"]["memory"] == "67584M"


def test_auto_contours_memory_under_12g_is_a_preflight_warning(fake, home, extras_env) -> None:
    # 64 GiB with Photon: auto leaves the topo lines 11264 MiB.
    done, _ = box_run(fake, home, "--contours", "--photon", **extras_env)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: the topo lines get 11264 MiB" in done.stdout
    assert "pass --rebuild-memory 40G or a larger box" in done.stdout


def test_auto_contours_memory_of_12g_or_more_has_no_warning(fake, home, extras_env) -> None:
    done, _ = box_run(fake, home, "--contours", **extras_env)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: the topo lines get" not in done.stdout


@pytest.mark.parametrize("cap", ["1G", "2047M"])
def test_a_contours_memory_under_2g_is_refused(fake, home, extras_env, cap) -> None:
    done, _ = box_run(fake, home, "--contours", "--contours-memory", cap, **extras_env)

    assert done.returncode == 2
    assert "--contours-memory must be at least 2G" in done.stderr
    assert "build_contours.py" not in fake.calls()


def test_contours_memory_without_contours_is_refused(fake, home, extras_env) -> None:
    done, _ = box_run(fake, home, "--contours-memory", "8G", **extras_env)

    assert done.returncode == 2
    assert "--contours-memory goes with --contours" in done.stderr


def test_a_resume_of_a_contours_run_takes_contours_memory_alone(fake, home, extras_env) -> None:
    (fake.dir / "rebuild_now_fails").touch()
    first, _ = box_run(fake, home, "--contours", **extras_env)
    assert first.returncode != 0
    (fake.dir / "rebuild_now_fails").unlink()

    again, _ = box(fake, "--contours-memory", "8G", **extras_env)

    assert again.returncode == 0, again.stdout + again.stderr
    assert "goes with --contours" not in again.stderr


def test_a_contours_memory_that_does_not_fit_is_refused(fake, home, extras_env) -> None:
    done, _ = box_run(fake, home, "--contours", "--contours-memory", "20G", **extras_env)

    assert done.returncode != 0
    assert "the extras' 20480 MiB do not fit" in done.stdout + done.stderr
    assert "build_contours.py" not in fake.calls()


def test_box_extra_by_hand_caps_the_topo_lines_from_the_box_memory(fake, tmp_path) -> None:
    def contours(**env: str) -> str:
        (fake.dir / "calls.log").write_text("")
        extra = REPO / "scripts" / "cloud" / "box-extra.sh"
        done = fake.run(extra, "contours", str(REPO), "dc-baltimore", str(tmp_path / "x"), **env)
        assert done.returncode == 0, done.stdout + done.stderr
        (tmp_path / "x" / "contours.pmtiles").unlink()
        return next(line for line in fake.calls().splitlines() if "build_contours.py" in line)

    # The box's memory less 8 GiB, 2 GiB at least and 16 GiB at most; CLOUD_CONTOURS_MIB over all.
    assert "--memory 16384m" in contours(CLOUD_MEMINFO=str(_meminfo(fake, 64 * 1024 * 1024)))
    assert "--memory 12288m" in contours(CLOUD_MEMINFO=str(_meminfo(fake, 20 * 1024 * 1024)))
    assert "--memory 2048m" in contours(CLOUD_MEMINFO=str(_meminfo(fake, 8 * 1024 * 1024)))
    assert "--memory 3000m" in contours(CLOUD_CONTOURS_MIB="3000")


def test_a_failed_extra_is_a_warning_and_the_map_still_comes_home(fake, home, extras_env) -> None:
    (fake.dir / "contours_fails").touch()
    (fake.dir / "photon_fails").touch()

    done, _ = box_run(fake, home, "--contours", "--photon", **extras_env)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: no the topo lines (--contours) from this run" in done.stdout
    assert "WARNING: no the place search index (--photon) from this run" in done.stdout
    assert "md5sum: WARNING" in done.stdout, "the end of the job's log"
    out = fake.in_bucket("out")
    names = {p.name for p in out.iterdir()}
    assert {f"tiles-{v}.tar" for v in VARIANTS} <= names
    assert "contours.pmtiles" not in names and "photon.tar" not in names
    assert "photon_image" not in (out / "MANIFEST.txt").read_text()


def test_a_short_disk_skips_the_extras_and_still_builds(fake, home, extras_env) -> None:
    (fake.dir / "df").write_text(f"{1000 * GIB} {100 * GIB} {5 * GIB}\n")

    done, _ = box_run(
        fake,
        home,
        "--contours",
        "--photon",
        CLOUD_MEMINFO=str(_meminfo(fake, 64 * 1024 * 1024)),
        **extras_env,
    )

    assert done.returncode == 0, done.stdout + done.stderr
    assert "Test 5 of 11: room on the box's disk for this run" in done.stdout
    assert re.search(
        r"Test 6 of 11: room for the topo lines .* SKIPPED \(WARNING: 5 GB free", done.stdout
    )
    assert re.search(
        r"Test 7 of 11: room for the place search .* 25 GB more ... SKIPPED \(WARNING", done.stdout
    )
    calls = fake.calls()
    assert "build_contours.py" not in calls and "curl" not in calls
    assert "run_rebuild_now --fresh" in calls and (fake.in_bucket("out") / "SHA256SUMS").exists()
    import yaml

    override = yaml.safe_load((fake.root / "box" / "build" / "compose.override.yaml").read_text())
    assert override["services"]["postgis"]["deploy"]["resources"]["limits"]["memory"] == "18432M"


# --- the Census setting file (--census) ----------------------------------------------------

CENSUS_FILES = [
    "tl_2020_11_tabblock20.zip",
    "dc_wac_S000_JT00_2023.csv.gz",
    "tl_2020_24_tabblock20.zip",
    "md_wac_S000_JT00_2023.csv.gz",
    "tl_2020_51_tabblock20.zip",
    "va_wac_S000_JT00_2023.csv.gz",
    "tl_2020_54_tabblock20.zip",
    "wv_wac_S000_JT00_2023.csv.gz",
]


def census_run(fake, home, extras_env, **env: str):
    _, home_data = home
    (home_data / "extracts" / "source.osm.pbf").write_text("clipped")
    return box_run(fake, home, "--census", **extras_env, **env)


def test_census_fetches_every_states_files_for_the_rebuild_to_count_its_own_roads(
    fake, home, extras_env
) -> None:
    import yaml

    done, data = census_run(fake, home, extras_env)

    assert done.returncode == 0, done.stdout + done.stderr
    assert (
        "Test 6 of 11: room for the Census setting file (--census), about 3 GB more ... PASS"
        in done.stdout
    )
    assert "Test 9 of 11: the Census files can be fetched (--census) ... PASS" in done.stdout
    calls = fake.calls()
    # Each state of the run's areas (dc-baltimore: DC, MD, VA, WV), blocks and jobs.
    for name in CENSUS_FILES:
        assert f"/{name}" in calls, name
    # Counted by the rebuild from its own ways (pipeline.census_setting), never against the
    # extract the PC sent, which held the home box alone.
    assert "install_reference_data.py" not in calls
    kept = fake.root / "home" / "cloud-runs" / ".census"
    override = yaml.safe_load((fake.root / "box" / "build" / "compose.override.yaml").read_text())
    rebuild = override["services"]["rebuild"]
    assert rebuild["environment"] == {"REBUILD_MAX_ATTEMPTS": "2", "REBUILD_CENSUS_DIR": "/census"}
    assert rebuild["volumes"] == [f"{kept}:/census:ro"], "read-only"
    assert sorted((fake.dir / "census_seen").read_text().split()) == sorted(
        [*CENSUS_FILES, "SHA256SUMS"]
    ), "every file there when the rebuild was fired"
    assert not (data / "reference" / "setting.json").exists(), "the reference folder untouched"
    # The rebuild's own file goes home.
    out = fake.in_bucket("out")
    assert (out / "setting.json").read_text() == '{"1": [10, 4, 3, 0.8]}\n'
    checks = (fake.dir / "rebuild_preflight.log").read_text().splitlines()
    assert checks[-1].endswith("rebuild_preflight"), "the Census files checked before the fire"
    assert re.search(r"^extras=.*setting\.json", (out / "MANIFEST.txt").read_text(), re.M)
    assert " setting.json\n" in (out / "SHA256SUMS").read_text()
    # The downloads are kept with their checksums, for the next run.
    assert subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=kept).returncode == 0
    assert len((kept / "SHA256SUMS").read_text().splitlines()) == len(CENSUS_FILES)


def test_census_never_sends_home_an_earlier_runs_setting_file(fake, home, extras_env) -> None:
    # Left in the box's work folder by an earlier run; this run's rebuild writes none.
    stale = fake.root / "box" / "data" / "rebuild" / "setting.json"
    stale.parent.mkdir(parents=True, exist_ok=True)
    stale.write_text('{"9": [1, 1, 1, 1]}')
    (fake.dir / "census_fails").touch()

    done, _ = census_run(fake, home, extras_env)

    assert done.returncode == 0, done.stdout + done.stderr
    assert not stale.exists()
    assert not (fake.in_bucket("out") / "setting.json").exists()


def test_census_reuses_kept_downloads_whose_checksums_match(fake, home, extras_env) -> None:
    kept = fake.root / "home" / "cloud-runs" / ".census"
    kept.mkdir(parents=True)
    (kept / "tl_2020_11_tabblock20.zip").write_text("kept")
    (kept / "dc_wac_S000_JT00_2023.csv.gz").write_text("cut short")
    sums = subprocess.run(
        ["sha256sum", "tl_2020_11_tabblock20.zip"], cwd=kept, capture_output=True, text=True
    ).stdout
    (kept / "SHA256SUMS").write_text(sums + "0" * 64 + "  dc_wac_S000_JT00_2023.csv.gz\n")

    done, _ = census_run(fake, home, extras_env)

    assert done.returncode == 0, done.stdout + done.stderr
    fetched = "\n".join(line for line in fake.calls().splitlines() if line.startswith("curl"))
    assert "/tl_2020_11_tabblock20.zip" not in fetched
    assert "/dc_wac_S000_JT00_2023.csv.gz" in fetched, "a file that fails its checksum is fetched"
    assert (kept / "tl_2020_11_tabblock20.zip").read_text() == "kept"


def test_census_downloads_again_a_kept_file_that_changed_since_its_checksum(
    fake, home, extras_env
) -> None:
    kept = fake.root / "home" / "cloud-runs" / ".census"
    kept.mkdir(parents=True)
    (kept / "tl_2020_11_tabblock20.zip").write_text("whole")
    (kept / "SHA256SUMS").write_text(
        subprocess.run(
            ["sha256sum", "tl_2020_11_tabblock20.zip"], cwd=kept, capture_output=True, text=True
        ).stdout
    )
    (kept / "tl_2020_11_tabblock20.zip").write_text("damaged on the disk")

    done, _ = census_run(fake, home, extras_env)

    assert done.returncode == 0, done.stdout + done.stderr
    fetched = "\n".join(line for line in fake.calls().splitlines() if line.startswith("curl"))
    assert "/tl_2020_11_tabblock20.zip" in fetched
    assert (kept / "tl_2020_11_tabblock20.zip").read_text() == "downloaded\n"
    assert subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=kept).returncode == 0


def test_census_matches_a_files_name_exactly_never_as_a_pattern(fake, home, extras_env) -> None:
    # A line for a name that only matches as a pattern ("." for any letter) is not this file's.
    kept = fake.root / "home" / "cloud-runs" / ".census"
    kept.mkdir(parents=True)
    (kept / "tl_2020_11_tabblock20.zip").write_text("kept")
    (kept / "tl_2020_11_tabblock20xzip").write_text("kept")
    sums = subprocess.run(
        ["sha256sum", "tl_2020_11_tabblock20xzip"], cwd=kept, capture_output=True, text=True
    ).stdout
    (kept / "SHA256SUMS").write_text(sums)  # a line for ...20xzip, none for ...20.zip

    done, _ = census_run(fake, home, extras_env)

    assert done.returncode == 0, done.stdout + done.stderr
    fetched = "\n".join(line for line in fake.calls().splitlines() if line.startswith("curl"))
    assert "/tl_2020_11_tabblock20.zip" in fetched
    assert "tl_2020_11_tabblock20.zip kept from an earlier run" not in done.stdout


def test_a_rebuild_that_made_no_setting_file_is_a_warning_and_the_map_is_built(
    fake, home, extras_env
) -> None:
    (fake.dir / "census_fails").touch()

    done, data = census_run(fake, home, extras_env)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: no setting.json from this run: the rebuild wrote no" in done.stdout
    assert "census setting' lines say why" in done.stdout
    assert "FAIL: no Census setting file from this run (--census): missing tl_2020_24" in (
        done.stdout
    ), "pipeline.census_setting's reason, as a FAIL line at the end"
    assert "run_rebuild_now --fresh" in fake.calls()
    out = fake.in_bucket("out")
    assert not (out / "setting.json").exists()
    assert (out / "SHA256SUMS").exists()


def test_a_census_download_that_fails_is_a_warning_and_the_map_is_built(
    fake, home, extras_env
) -> None:
    done, _ = census_run(fake, home, {**extras_env, "CLOUD_CURL": "false"})

    assert done.returncode == 0, done.stdout + done.stderr
    assert "Test 9 of 11: the Census files can be fetched (--census) ... SKIPPED (WARNING" in (
        done.stdout
    ), "the owner's choice: the map is built without it"
    assert "WARNING: no setting.json from this run: could not download" in done.stdout
    assert "run_rebuild_now --fresh" in fake.calls()
    checks = (fake.dir / "rebuild_preflight.log").read_text().splitlines()
    assert checks[-1].endswith("rebuild_preflight --no-census"), "no files to check, no FAIL"


def _census_cache(fake) -> Path:
    return fake.bucket / "bucket" / "rebuild-checkpoints" / "cache" / "census"


def test_census_keeps_its_downloads_in_the_bucket_checksums_last(fake, home, extras_env) -> None:
    done, _ = census_run(fake, home, extras_env)

    assert done.returncode == 0, done.stdout + done.stderr
    cache = _census_cache(fake)
    assert subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=cache).returncode == 0
    assert sorted(p.name for p in cache.iterdir()) == sorted([*CENSUS_FILES, "SHA256SUMS"])
    order = [
        line
        for line in (fake.dir / "s3-order.log").read_text().splitlines()
        if "cache/census/" in line
    ]
    assert order[-1].endswith("cache/census/SHA256SUMS"), order
    assert "8 file(s) kept in s3://bucket/rebuild-checkpoints/cache/census" in done.stdout
    # Outside the run's folder, so prune and a new run's clearing never reach it.
    assert "transfer" not in str(cache.relative_to(fake.bucket))


def test_census_on_a_new_disk_takes_the_bucket_copy_and_downloads_nothing(
    fake, home, extras_env
) -> None:
    cache = _census_cache(fake)
    cache.mkdir(parents=True)
    for name in CENSUS_FILES:
        (cache / name).write_text(f"kept {name}")
    sums = subprocess.run(
        ["sha256sum", *CENSUS_FILES], cwd=cache, capture_output=True, text=True, check=True
    ).stdout
    # A line for a state this run does not build stays in the bucket's list.
    other = "1" * 64 + "  fl_wac_S000_JT00_2023.csv.gz\n"
    (cache / "SHA256SUMS").write_text(sums + other)

    done, data = census_run(fake, home, extras_env)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "curl" not in fake.calls(), "nothing downloaded from the Census Bureau"
    assert "tl_2020_51_tabblock20.zip fetched from s3://bucket" in done.stdout
    kept = fake.root / "home" / "cloud-runs" / ".census"
    assert (kept / "tl_2020_51_tabblock20.zip").read_text() == "kept tl_2020_51_tabblock20.zip"
    assert subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=kept).returncode == 0
    assert (fake.in_bucket("out") / "setting.json").exists()
    assert (cache / "SHA256SUMS").read_text() == sums + other, "nothing new to send"


def test_census_downloads_again_a_bucket_copy_that_fails_its_checksum(
    fake, home, extras_env
) -> None:
    cache = _census_cache(fake)
    cache.mkdir(parents=True)
    (cache / "tl_2020_11_tabblock20.zip").write_text("cut short")
    (cache / "SHA256SUMS").write_text("0" * 64 + "  tl_2020_11_tabblock20.zip\n")

    done, _ = census_run(fake, home, extras_env)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "the bucket's tl_2020_11_tabblock20.zip fails its checksum" in done.stdout
    assert "/tl_2020_11_tabblock20.zip" in fake.calls().split("curl", 1)[1]
    assert (cache / "tl_2020_11_tabblock20.zip").read_text() == "downloaded\n", "replaced"
    assert subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=cache).returncode == 0
    assert "0" * 64 not in (cache / "SHA256SUMS").read_text()


def test_a_bucket_the_census_cannot_reach_is_a_warning(fake, home, extras_env) -> None:
    # A file where the folder would be: every copy to or from it fails.
    (fake.bucket / "elsewhere").mkdir()
    (fake.bucket / "elsewhere" / "blocked").write_text("in the way")

    done, data = census_run(fake, home, extras_env, CLOUD_CENSUS_S3="s3://elsewhere/blocked/census")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: census: could not keep tl_2020_11_tabblock20.zip in the bucket" in done.stdout
    assert (fake.in_bucket("out") / "setting.json").exists(), "the local copy is used"


def test_census_is_off_by_default(fake, home, extras_env) -> None:
    import yaml

    done, data = box_run(fake, home, **extras_env)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "install_reference_data.py" not in fake.calls() and "curl" not in fake.calls()
    assert not (fake.in_bucket("out") / "setting.json").exists()
    override = yaml.safe_load((fake.root / "box" / "build" / "compose.override.yaml").read_text())
    assert override["services"]["rebuild"]["environment"] == {"REBUILD_MAX_ATTEMPTS": "2"}
    assert "volumes" not in override["services"]["rebuild"]


# --- the notes for the noteless ratings (--notes), signed in as the box ----------------------

TOKEN_SCRIPT = REPO / "scripts" / "cloud" / "box-anthropic-token.sh"
NOTES_IDS = ("--notes-rule", "fdrl_box", "--notes-org", "org-1", "--notes-workspace", "wrkspc_1")


def notes_run(fake, home, *extra: str, **env: str):
    env.setdefault("CLOUD_TOKEN_DIR", str(fake.root / "shm" / "anthropic"))
    return box_run_with_extract(fake, home, "--notes", *NOTES_IDS, *extra, **env)


def _notes_cache(fake) -> Path:
    return fake.bucket / "bucket" / "rebuild-checkpoints" / "cache" / "notes"


def _no_refresher(tokens: Path) -> bool:
    """No box-anthropic-token.sh loop left running on the token folder."""
    found = subprocess.run(
        ["pgrep", "-f", f"box-anthropic-token.sh loop {tokens}"], capture_output=True, text=True
    )
    return found.stdout.strip() == ""


def test_notes_are_written_on_the_box_after_the_upload_and_sent_to_notes(fake, home) -> None:
    done, _ = notes_run(fake, home)

    assert done.returncode == 0, done.stdout + done.stderr
    calls = fake.calls()
    sts = next(line for line in calls.splitlines() if " sts " in f" {line} ")
    assert "sts get-web-identity-token --region " in sts
    assert "--audience https://api.anthropic.com --signing-algorithm RS256" in sts
    writer = next(line for line in calls.splitlines() if "note_batch run" in line)
    tokens = fake.root / "shm" / "anthropic"
    for part in (
        "compose run --rm --no-deps -T --user",
        "-e ANTHROPIC_FEDERATION_RULE_ID=fdrl_box -e ANTHROPIC_ORGANIZATION_ID=org-1",
        "-e ANTHROPIC_IDENTITY_TOKEN_FILE=/run/anthropic/token",
        "-e ANTHROPIC_WORKSPACE_ID=wrkspc_1",
        f"-v {tokens}:/run/anthropic:ro",
        "worker ./manage.py note_batch run --dir /notes --state-file /notes/state.json "
        "--own-signin --wait-s 10800",
    ):
        assert part in writer, part
    assert "SERVICE_ACCOUNT" not in writer, "only the ids given"
    # After the map's upload: the map and the beta's bundle never wait on the notes.
    order = (fake.dir / "s3-order.log").read_text().splitlines()
    run_dir = "bucket/rebuild-checkpoints/transfer/cloud-20261011/"
    assert order.index(run_dir + "out/SHA256SUMS") < order.index(run_dir + "notes/SHA256SUMS")
    assert calls.index("ALTER SCHEMA live RENAME TO staging") < calls.index("note_batch run")
    # notes.done last of all, whatever the step made: launch.sh waits for it.
    notes_files = [line for line in order if "/notes/" in line and "cache/" not in line]
    assert notes_files[-2:] == [run_dir + "notes/SHA256SUMS", run_dir + "notes/notes.done"]
    # The writer had a fresh token; none is left behind, nor its refresher.
    assert (fake.dir / "token_seen").read_text().startswith("eyJhbGciOiJSUzI1NiJ9.")
    assert not (tokens / "token").exists() and _no_refresher(tokens)
    sent = fake.in_bucket("notes")
    for name in ("noteless-notes.json", "notes-flagged.jsonl", "notes-cost.txt", "notes-work.tar"):
        assert (sent / name).is_file(), name
        assert f" {name}\n" in (sent / "SHA256SUMS").read_text(), name
    assert subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=sent).returncode == 0
    assert (sent / "noteless-notes.json").read_text() == '{"version": 1, "groups": []}\n'
    work = tar_names(sent / "notes-work.tar")
    assert "state.json" in work and "requests/msgbatch_1.json" in work
    assert "noteless-ratings.jsonl.gz" not in work, "the list is in out/ already"
    out = fake.in_bucket("out")
    assert not (out / "noteless-notes.json").exists() and "notes" not in (
        out / "MANIFEST.txt"
    ).read_text().replace("unshown-notes", "")
    # The month's spend, kept for the next run's cap.
    spend = json.loads((_notes_cache(fake) / "spend.json").read_text())
    assert spend == {"month": "2026-12", "spent_usd": 1.25}
    assert "sudo poweroff" in calls and calls.index("note_batch run") < calls.index("sudo poweroff")


def _this_month() -> str:
    return time.strftime("%Y-%m", time.gmtime())


@pytest.mark.parametrize(
    ("bucket", "home_usd", "seen"),
    [(7.5, None, 7.5), (7.5, "9.25", 9.25), (12.0, "9.25", 12.0), (None, "3", 3.0)],
)
def test_notes_start_from_the_larger_spend_of_the_bucket_and_home(
    fake, home, bucket, home_usd, seen
) -> None:
    if bucket is not None:
        _notes_cache(fake).mkdir(parents=True)
        (_notes_cache(fake) / "spend.json").write_text(
            json.dumps({"month": _this_month(), "spent_usd": bucket})
        )
    extra = ("--notes-spent-usd", home_usd) if home_usd else ()

    done, _ = notes_run(fake, home, *extra)

    assert done.returncode == 0, done.stdout + done.stderr
    assert json.loads((fake.dir / "state_seen").read_text()) == {
        "month": _this_month(),
        "spent_usd": seen,
    }


def test_an_old_months_spend_is_not_this_months(fake, home) -> None:
    _notes_cache(fake).mkdir(parents=True)
    (_notes_cache(fake) / "spend.json").write_text('{"month": "2001-01", "spent_usd": 19.0}')

    done, _ = notes_run(fake, home)

    assert done.returncode == 0, done.stdout + done.stderr
    assert json.loads((fake.dir / "state_seen").read_text())["spent_usd"] == 0.0


def test_a_runs_own_notes_state_wins_when_carried_on(fake, home) -> None:
    done, _ = notes_run(fake, home)
    assert done.returncode == 0, done.stdout + done.stderr

    # Carried on after a reclaim: the run's own state (its batches out) is what it reads.
    work = fake.root / "home" / "cloud-runs" / "cloud-20261011"
    (work / "notes" / "state.json").write_text('{"month": "2026-12", "batches": {"b1": {}}}')
    for step in ("notes", "notes-sent"):
        (work / "state" / f"{step}.done").unlink()
    (fake.dir / "powered_off").unlink()
    again, _ = box(fake, CLOUD_TOKEN_DIR=str(fake.root / "shm" / "anthropic"))

    assert again.returncode == 0, again.stdout + again.stderr
    assert json.loads((fake.dir / "state_seen").read_text())["batches"] == {"b1": {}}
    # Only the notes step ran again, nothing before it.
    assert again.stdout.count("uploading to") == 0


def test_notes_spent_takes_dollars_only(fake, home) -> None:
    assert send(fake, home).returncode == 0
    done, _ = box(fake, "--notes", *NOTES_IDS, "--notes-spent-usd", "1e3")
    assert done.returncode == 2 and "takes an amount in dollars" in done.stderr


def test_a_failing_note_writer_is_a_warning_and_the_token_and_refresher_go(fake, home) -> None:
    (fake.dir / "notes_fails").touch()

    done, _ = notes_run(fake, home)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: no notes from this run: note_batch run failed" in done.stdout
    tokens = fake.root / "shm" / "anthropic"
    assert not (tokens / "token").exists() and _no_refresher(tokens)
    assert (fake.in_bucket("out") / "SHA256SUMS").is_file() and "sudo poweroff" in fake.calls()
    # Still the work folder and notes.done, so launch.sh stops waiting.
    sent = fake.in_bucket("notes")
    assert not (sent / "noteless-notes.json").exists()
    assert (sent / "notes.done").is_file() and (sent / "notes-work.tar").is_file()


def test_a_script_ended_inside_the_notes_step_leaves_no_token_or_refresher(fake, home) -> None:
    (fake.dir / "notes_term").touch()

    done, _ = notes_run(fake, home)

    assert done.returncode == 143, done.stdout + done.stderr
    tokens = fake.root / "shm" / "anthropic"
    assert (fake.dir / "token_seen").read_text(), "the token was there while the step ran"
    assert not (tokens / "token").exists() and _no_refresher(tokens)
    work = fake.root / "home" / "cloud-runs" / "cloud-20261011"
    assert not (work / "state" / "notes.done").exists(), "carried on at the next start"


def test_no_token_from_sts_is_a_warning_and_nothing_is_asked(fake, home) -> None:
    (fake.dir / "sts_fails").touch()

    done, _ = notes_run(fake, home)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: no notes from this run: the box could not mint its Claude sign-in" in (
        done.stdout
    )
    assert "OutboundWebIdentityFederationDisabledException" in done.stdout
    assert "note_batch" not in fake.calls()
    assert (fake.in_bucket("out") / "SHA256SUMS").is_file()
    assert (fake.in_bucket("notes") / "notes.done").is_file()


def test_notes_need_the_rule_and_organization_ids(fake, home) -> None:
    assert send(fake, home).returncode == 0
    done, _ = box(fake, "--notes", "--notes-rule", "fdrl_box")
    assert done.returncode == 2 and "--notes needs --notes-rule and --notes-org" in done.stderr
    done, _ = box(fake, "--notes", "--notes-rule", "fdrl box", "--notes-org", "o")
    assert done.returncode == 2 and "takes an id of letters" in done.stderr


def test_notes_are_off_by_default(fake, home) -> None:
    done, _ = box_run_with_extract(fake, home)

    assert done.returncode == 0, done.stdout + done.stderr
    assert " sts " not in fake.calls() and "note_batch" not in fake.calls()
    assert not (fake.in_bucket("out") / "notes-cost.txt").exists()
    assert not fake.in_bucket("notes").exists()


# --- box-anthropic-token.sh: the box's identity token, against a stand-in aws -------------

STUB_AWS = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >>"$STUB_DIR/calls.log"
n=$(( $(cat "$STUB_DIR/n" 2>/dev/null || echo 0) + 1 )); echo "$n" >"$STUB_DIR/n"
case "$(cat "$STUB_DIR/answer" 2>/dev/null || echo token)" in
  token) echo "aGVhZA.Ym9keS$n.c2ln" ;;
  none) echo None ;;
  fail) echo "Unknown options: get-web-identity-token" >&2; exit 252 ;;
esac
"""


@pytest.fixture
def stub_aws(tmp_path):
    path = tmp_path / "aws"
    path.write_text(STUB_AWS)
    path.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k not in ("AWS_REGION", "AWS_DEFAULT_REGION")}
    env.update(CLOUD_AWS=str(path), STUB_DIR=str(tmp_path))
    return tmp_path, env


def token_script(env, *args):
    return subprocess.run(
        ["bash", str(TOKEN_SCRIPT), *args], env=env, capture_output=True, text=True, timeout=60
    )


def test_the_token_request_is_sts_for_anthropic_in_the_boxs_region(stub_aws) -> None:
    root, env = stub_aws
    folder = root / "tokens"

    done = token_script({**env, "AWS_DEFAULT_REGION": "us-west-2"}, "once", str(folder))

    assert done.returncode == 0, done.stderr
    assert (root / "calls.log").read_text() == (
        "sts get-web-identity-token --region us-west-2 --audience https://api.anthropic.com "
        "--signing-algorithm RS256 --duration-seconds 1800 --query WebIdentityToken "
        "--output text\n"
    )
    assert (folder / "token").read_text() == "aGVhZA.Ym9keS1.c2ln", "no newline: the token alone"
    assert (folder / "token").stat().st_mode & 0o777 == 0o600
    assert folder.stat().st_mode & 0o777 == 0o700
    token_script({**env, "CLOUD_STS_REGION": "eu-west-1"}, "once", str(folder))
    token_script(env, "once", str(folder))
    regions = [line.split()[3] for line in (root / "calls.log").read_text().splitlines()]
    assert regions == ["us-west-2", "eu-west-1", "us-east-1"]


@pytest.mark.parametrize("answer", ["fail", "none"])
def test_no_token_keeps_the_old_one_and_says_why(stub_aws, answer) -> None:
    root, env = stub_aws
    folder = root / "tokens"
    assert token_script(env, "once", str(folder)).returncode == 0
    (root / "answer").write_text(answer)

    done = token_script(env, "once", str(folder))

    assert done.returncode == 1
    assert (folder / "token").read_text() == "aGVhZA.Ym9keS1.c2ln"
    why = "Unknown options" if answer == "fail" else "not a token"
    assert why in done.stdout


def test_the_loop_rewrites_the_token_until_its_parent_ends(stub_aws) -> None:
    root, env = stub_aws
    folder = root / "tokens"
    parent = subprocess.Popen(["sleep", "4"])
    loop = subprocess.Popen(
        ["bash", str(TOKEN_SCRIPT), "loop", str(folder), "--every", "1"]
        + ["--while-pid", str(parent.pid)],
        env=env, stdout=subprocess.PIPE, text=True,
    )  # fmt: skip
    parent.wait()  # reaped, so the loop sees it gone
    stdout, _ = loop.communicate(timeout=60)

    assert loop.returncode == 0
    assert "has ended; stopping" in stdout
    minted = int((root / "n").read_text())
    assert 2 <= minted <= 5, minted
    assert (folder / "token").read_text() == f"aGVhZA.Ym9keS{minted}.c2ln"


def _meminfo(fake, kib: int) -> Path:
    path = fake.root / "meminfo"
    path.write_text(f"MemTotal:       {kib} kB\n")
    return path


# A job that a reboot stops: on its first start it kills the shell that would write its exit
# code (as a power-off would), on its second it finishes. It sleeps first, so the export waits.
FAKE_EXTRA = r"""#!/usr/bin/env bash
job=$1 dir=$4
n=$(cat "$FAKE_DIR/extra_starts_$job" 2>/dev/null || echo 0)
echo $((n + 1)) >"$FAKE_DIR/extra_starts_$job"
if [ "$n" = 0 ]; then kill -9 "$PPID"; exit 1; fi
sleep 1
mkdir -p "$dir" && echo topo >"$dir/contours.pmtiles"
"""


def test_a_job_lost_to_a_reboot_is_started_again_and_the_export_waits_for_it(
    fake, home, extras_env
) -> None:
    extra = fake.root / "bin" / "extra"
    extra.write_text(FAKE_EXTRA)
    extra.chmod(0o755)
    (fake.dir / "rebuild_now_fails").touch()

    first, _ = box_run(fake, home, "--contours", CLOUD_BOX_EXTRA=str(extra), **extras_env)

    assert first.returncode != 0, "the fire was refused: the run stops before the rebuild"
    for _ in range(50):
        if (fake.dir / "extra_starts_contours").exists():
            break
        time.sleep(0.1)
    time.sleep(0.3)
    (fake.dir / "rebuild_now_fails").unlink()

    # Run again as the @reboot line does: the flag is remembered, the job is started again.
    again, _ = box(fake, CLOUD_BOX_EXTRA=str(extra), **extras_env)

    assert again.returncode == 0, again.stdout + again.stderr
    assert (fake.dir / "extra_starts_contours").read_text() == "2\n"
    assert "SKIPPED (started before; carrying it on)" in again.stdout
    assert (fake.in_bucket("out") / "contours.pmtiles").read_text() == "topo\n"


def test_import_photon_checks_the_md5_before_any_trim(fake) -> None:
    """scripts/import_photon.sh, the real one: a dump that does not match its .md5 stops it
    before the container that trims and imports is started."""
    dumps = fake.root / "dumps"
    dumps.mkdir()
    dump = dumps / "photon-dump-usa-1.0-latest.jsonl.zst"
    dump.write_text("not the dump")
    (dumps / (dump.name + ".md5")).write_text(f"{'0' * 32}  {dump.name}\n")
    bin_dir = fake.root / "md5bin"
    bin_dir.mkdir()
    (bin_dir / "docker").write_text('#!/bin/sh\necho "docker $*" >>"$FAKE_DIR/calls.log"\n')
    (bin_dir / "docker").chmod(0o755)

    done = fake.run(
        REPO / "scripts" / "import_photon.sh",
        str(dump),
        str(fake.root / "index"),
        PATH=f"{bin_dir}:{os.environ['PATH']}",
    )

    assert done.returncode != 0
    assert "docker" not in fake.calls(), "no trim, no import"


@pytest.mark.parametrize(
    ("areas", "printed"),
    [
        ("", ["-78.05,38.2,-76.02,39.72"]),
        ("dc-baltimore,virginia", ["-78.05,38.2,-76.02,39.72", "-78.76,37.1,-76.02,38.2"]),
    ],
)
def test_import_photon_prints_the_boxes_it_trims_to(fake, areas, printed) -> None:
    done = fake.run(REPO / "scripts" / "import_photon.sh", "--print-boxes", RM_COVERAGE_AREAS=areas)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[: len(printed)] == printed
    image = fake.run(REPO / "scripts" / "import_photon.sh", "--print-image")
    assert image.stdout.strip() == PHOTON_IMAGE, "the image home serves Photon from"


# --- photon_check.py: coordinates compared as numbers ---


def _photon_check(*args: str, stdin: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(
        ["python3", str(REPO / "scripts" / "cloud" / "photon_check.py"), *args],
        input=stdin,
        capture_output=True,
        text=True,
    )


def test_boxes_are_compared_as_numbers_not_text() -> None:
    """A real run's check broke on "-78.60" against "-78.6" (2026-12-19)."""
    box_side = "-78.60,38.20,-76.02,39.72 -82.75,25.65,-80.70,27.45"
    home_side = "-82.75,25.65,-80.7,27.45\n-78.6,38.2,-76.02,39.72"
    assert _photon_check("same-boxes", box_side, home_side).returncode == 0
    assert _photon_check("same-boxes", box_side, "-78.6,38.2,-76.02,39.72").returncode == 1
    other = _photon_check("same-boxes", "-78.61,38.2,-76.02,39.72", "-78.6,38.2,-76.02,39.72")
    assert other.returncode == 1


def test_a_hit_counts_only_inside_a_box() -> None:
    boxes = "-78.60,38.20,-76.02,39.72"

    def answer(lon: float, lat: float) -> str:
        place = {"geometry": {"coordinates": [lon, lat]}, "properties": {"name": "Laurel"}}
        return json.dumps({"features": [place]})

    inside = _photon_check("hit", boxes, stdin=answer(-78.6, 38.2))
    assert inside.returncode == 0 and inside.stdout == "-78.6 38.2 Laurel\n", "edges count"
    assert _photon_check("hit", boxes, stdin=answer(-78.61, 39)).returncode == 1
    assert _photon_check("hit", boxes, stdin='{"features":[]}').returncode == 1
    assert _photon_check("hit", boxes, stdin="not json").returncode == 1
    assert _photon_check("centers", boxes).stdout == "-77.31000 38.96000\n"


# --- import-result.sh with the extras ---


def with_box_extras(
    fake, home, *, boxes: str = "-78.050,38.20,-76.020,39.720", image: str = ""
) -> Path:
    """The box's contours.pmtiles and photon.tar in out/, as box-rebuild.sh leaves them, and the
    live checkout's compose.yaml and import_photon.sh, which the import compares them with."""
    live, _ = home
    (live / "scripts").mkdir(exist_ok=True)
    shutil.copy(REPO / "scripts" / "import_photon.sh", live / "scripts" / "import_photon.sh")
    shutil.copy(REPO / "compose.yaml", live / "compose.yaml")
    out = fake.in_bucket("out")
    (out / "contours.pmtiles").write_text("new topo")
    index = fake.root / "boxindex"
    (index / "photon_data" / "node_1").mkdir(parents=True)
    (index / "photon_data" / "node_1" / "segments").write_text("new index")
    subprocess.run(["tar", "-C", str(index), "-cf", str(out / "photon.tar"), "."], check=True)
    with (out / "MANIFEST.txt").open("a") as manifest:
        manifest.write("extras=contours.pmtiles photon.tar\n")
        manifest.write(f"photon_image={image or PHOTON_IMAGE}\nphoton_boxes={boxes}\n")
    subprocess.run(
        "sha256sum -- MANIFEST.txt staging.dump tiles-*.tar contours.pmtiles photon.tar"
        " > SHA256SUMS",
        shell=True,
        cwd=out,
        check=True,
    )
    return out


def test_the_import_unpacks_the_boxs_index_beside_the_served_one(fake, result) -> None:
    _, data = result
    (data / "photon" / "photon_data" / "node_1").mkdir(parents=True)
    (data / "photon" / "photon_data" / "node_1" / "segments").write_text("old index")
    # The box wrote its edges with trailing zeros; this host's import_photon.sh does not.
    with_box_extras(fake, result)

    done = importing(fake, result)

    assert done.returncode == 0, done.stdout + done.stderr
    nxt = data / "photon.next"
    assert (nxt / "photon_data" / "node_1" / "segments").read_text() == "new index"
    assert (nxt / ".cloud-run").read_text().strip() == fake.url
    assert (data / "photon" / "photon_data" / "node_1" / "segments").read_text() == "old index"
    assert "stop photon" not in fake.calls(), "nothing served changes before --swap"
    assert not (data / "basemap" / "contours.pmtiles").exists()
    assert "--swap serves them" in done.stdout


@pytest.mark.parametrize(
    ("boxes", "image", "said"),
    [
        ("-78.05,38.2,-76.02,39.72 -78.76,37.1,-76.02,38.2", "", "this deployment's areas"),
        ("-78.05,38.2,-76.02,39.72", "docker.io/rtuszik/photon-docker:1.0", "compose.yaml serves"),
    ],
)
def test_an_index_for_other_areas_or_another_photon_is_not_unpacked(
    fake, result, boxes, image, said
) -> None:
    _, data = result
    with_box_extras(fake, result, boxes=boxes, image=image)

    done = importing(fake, result)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: the box's place search index" in done.stdout and said in done.stdout
    assert not (data / "photon.next").exists()


def test_an_extra_that_does_not_match_its_checksum_is_refused(fake, result) -> None:
    out = with_box_extras(fake, result)
    (out / "photon.tar").write_bytes((out / "photon.tar").read_bytes() + b"x")

    done = importing(fake, result)

    assert done.returncode == 2 and "does not match SHA256SUMS" in done.stderr
    assert not (result[1] / "photon.next").exists()


def test_the_swap_installs_the_topo_lines_and_the_index_and_searches_it(fake, result) -> None:
    _, data = result
    (data / "basemap").mkdir()
    (data / "basemap" / "contours.pmtiles").write_text("old topo")
    (data / "photon" / "photon_data" / "node_1").mkdir(parents=True)
    (data / "photon" / "photon_data" / "node_1" / "segments").write_text("old index")
    with_box_extras(fake, result)
    assert importing(fake, result).returncode == 0
    (fake.dir / "calls.log").unlink()

    done = importing(fake, result, "--swap")

    assert done.returncode == 0, done.stdout + done.stderr
    assert (data / "basemap" / "contours.pmtiles").read_text() == "new topo"
    assert (data / "contours.pmtiles.previous").read_text() == "old topo"
    assert not (data / "basemap" / ".contours.pmtiles.part").exists()
    assert (data / "photon" / "photon_data" / "node_1" / "segments").read_text() == "new index"
    assert (data / "photon.prev" / "photon_data" / "node_1" / "segments").read_text() == "old index"
    assert not (data / "photon.next").exists()
    assert (data / "photon" / ".cloud-run").read_text().strip() == fake.url
    calls = fake.calls()
    # Stop, the two renames, then a recreate: a plain `up -d` keeps the old folder mounted.
    stop = calls.index("compose stop photon")
    assert stop < calls.index("up -d --force-recreate photon") < calls.index("2322/status")
    assert "compose up -d photon" not in calls
    queries = (fake.dir / "photon-queries.log").read_text()
    assert "/reverse?lon=-77.03500&lat=38.96000" in queries and "/api?q=Takoma%20Park" in queries
    assert "place search: 1 of 1 test searches found a place inside the map" in done.stdout
    assert "WARNING" not in done.stdout


def test_a_search_that_lands_outside_the_map_is_a_warning_with_the_way_back(fake, result) -> None:
    _, data = result
    (data / "photon").mkdir()
    with_box_extras(fake, result)
    assert importing(fake, result).returncode == 0
    (fake.dir / "photon_answer").write_text(
        '{"features":[{"geometry":{"coordinates":[-80.0,40.4]},"properties":{"name":"Elsewhere"}}]}'
    )

    done = importing(fake, result, "--swap")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "0 of 1 test searches" in done.stdout
    assert "WARNING: the new place search index failed its test searches" in done.stdout
    assert f"sudo mv {data}/photon.prev {data}/photon" in done.stdout
    assert not (data / "photon.prev").exists(), "the empty folder was removed, not kept"


def test_without_extras_the_swap_touches_neither_topo_lines_nor_search(fake, result) -> None:
    _, data = result
    (data / "basemap").mkdir()
    (data / "basemap" / "contours.pmtiles").write_text("old topo")
    (data / "photon").mkdir()
    assert importing(fake, result).returncode == 0

    done = importing(fake, result, "--swap")

    assert done.returncode == 0, done.stdout + done.stderr
    assert (data / "basemap" / "contours.pmtiles").read_text() == "old topo"
    assert not (data / "contours.pmtiles.previous").exists()
    assert "stop photon" not in fake.calls() and "2322" not in fake.calls()


def test_on_the_beta_the_box_s_extras_are_fetched_checked_and_installed(fake, beta, result) -> None:
    (beta.data / "basemap").mkdir()
    (beta.data / "basemap" / "contours.pmtiles").write_text("old topo")
    (beta.data / "photon" / "photon_data" / "node_1").mkdir(parents=True)
    shutil.copy(REPO / "scripts" / "import_photon.sh", beta.live / "scripts" / "import_photon.sh")
    shutil.copy(REPO / "compose.yaml", beta.live / "compose.yaml")
    with_box_extras(fake, result)

    done = beta.run()

    assert done.returncode == 0, done.stdout + done.stderr
    # The download needs no sudo and leaves DATA_ROOT alone: the index is unpacked by the swap.
    assert not (beta.data / "photon.next").exists()
    assert "stop photon" not in fake.calls() and "sudo" not in fake.calls()

    done = beta.run("--swap")

    assert done.returncode == 0, done.stdout + done.stderr
    assert (beta.data / "basemap" / "contours.pmtiles").read_text() == "new topo"
    assert (beta.data / "photon" / "photon_data" / "node_1" / "segments").read_text() == "new index"
    calls = fake.calls()
    assert (
        calls.index("db --update-data\n")
        < calls.index("restart valhalla-weekend")
        < calls.index("beta-compose stop photon")
        < calls.index("beta-compose up -d --force-recreate photon")
        < calls.index("smoke --local")
    )
    assert "1 of 1 test searches" in done.stdout


def test_on_the_beta_a_tampered_extra_is_not_installed(fake, beta, result) -> None:
    shutil.copy(REPO / "scripts" / "import_photon.sh", beta.live / "scripts" / "import_photon.sh")
    shutil.copy(REPO / "compose.yaml", beta.live / "compose.yaml")
    out = with_box_extras(fake, result)
    (out / "contours.pmtiles").write_text("changed on the way")

    done = beta.run()

    assert done.returncode == 0, done.stdout + done.stderr
    assert "do not match out/SHA256SUMS" in done.stdout
    assert not (beta.data / "photon.next").exists()


def base_map_ready(fake) -> Path:
    """The box's basemap folder, and the script its build commit has."""
    script = fake.root / "box" / "build" / "scripts" / "fetch_basemap.sh"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("# stand-in: fake docker writes the files\n")
    basemap = fake.root / "box" / "data" / "basemap"
    basemap.mkdir(parents=True)
    return basemap


def test_the_base_map_is_fetched_on_the_box_and_goes_in_the_betas_bundle(
    fake, home, ship_data
) -> None:
    basemap = base_map_ready(fake)

    done, _ = box_run(fake, home, "--basemap", "--beta-bundle", CLOUD_SHIP_DATA=str(ship_data))

    assert done.returncode == 0, done.stdout + done.stderr
    assert "room for the base map (--basemap), about 6 GB more ... PASS" in done.stdout
    calls = fake.calls()
    fetch = next(line for line in calls.splitlines() if "fetch_basemap.sh" in line)
    assert "-u 10001:10001" in fetch and f"-e DATA_ROOT={basemap.parent}" in fetch
    assert "-e RM_COVERAGE_AREAS=dc-baltimore" in fetch
    ship = next(line for line in calls.splitlines() if line.startswith("ship-data"))
    assert "--without basemap" not in ship and "--without elevation" not in ship
    assert "--without contours" in ship, "the topo lines go by out/"
    assert not (fake.in_bucket("out") / "region.pmtiles").exists()


def test_a_base_map_that_fails_leaves_it_out_of_the_bundle_with_a_warning(
    fake, home, ship_data
) -> None:
    base_map_ready(fake)
    (fake.dir / "basemap_fails").touch()

    done, _ = box_run(fake, home, "--basemap", "--beta-bundle", CLOUD_SHIP_DATA=str(ship_data))

    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: the base map (--basemap) is not ready" in done.stdout
    ship = next(line for line in fake.calls().splitlines() if line.startswith("ship-data"))
    assert "--without basemap" in ship
    assert (fake.in_bucket("beta") / "MANIFEST.txt").exists()


def test_the_base_map_is_remembered_when_the_run_carries_on(fake, home, ship_data) -> None:
    base_map_ready(fake)
    (fake.dir / "rebuild_now_fails").touch()
    ship = {"CLOUD_SHIP_DATA": str(ship_data)}
    first, _ = box_run(fake, home, "--basemap", "--beta-bundle", **ship)
    assert first.returncode != 0
    (fake.dir / "rebuild_now_fails").unlink()

    again, _ = box(fake, **ship)

    assert again.returncode == 0, again.stdout + again.stderr
    sent = next(line for line in fake.calls().splitlines() if line.startswith("ship-data"))
    assert "--without basemap" not in sent


GROWN = "dc-baltimore,pennsylvania-south-jersey"


@pytest.fixture
def grown(fake, beta):
    """The run's map has a new area, and its bundle the elevation tiles and base map of it."""
    sent_manifest(fake, f"commit={COMMIT}\nareas={GROWN}\n")
    bundle = fake.in_bucket("beta")
    manifest = f"bundle_format=1\ntiles=standard={BUILD}\nparts=tiles elevation basemap db \n"
    (bundle / "MANIFEST.txt").write_text(manifest)
    stamps = subprocess.run(
        ["sh", str(REPO / "scripts" / "fetch_basemap.sh"), "--print-stamps"],
        env={"PATH": os.environ["PATH"], "RM_COVERAGE_AREAS": GROWN},
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    (bundle / "basemap").mkdir()
    (bundle / "basemap" / ".region.source").write_text(stamps.splitlines()[0])
    write_go(fake)
    return beta


def test_a_new_area_is_said_first_and_served_once_the_map_is_in(fake, grown) -> None:
    said = "This map adds pennsylvania-south-jersey. The swap turns it on."
    down = grown.run()
    assert down.returncode == 0 and "will refuse this map" not in down.stdout
    checked = grown.run("--check-go")
    assert checked.returncode == 0 and said in checked.stdout
    assert GROWN not in (grown.live / ".env").read_text()

    done = grown.run("--swap")

    assert done.stdout.index(said) < done.stdout.index("staging the new database tables")

    # The stand-in's api never says it is healthy: the areas go back, and the swap says so.
    assert done.returncode == 1
    assert f"RM_COVERAGE_AREAS={GROWN}" in done.stdout
    assert "RM_COVERAGE_AREAS=dc-baltimore\n" in (grown.live / ".env").read_text()

    tool = fake.root / "bin" / "beta-compose"
    tool.write_text(
        tool.read_text().replace(
            '  "smoke "*)', '  "beta-compose ps api "*) echo healthy ;;\n  "smoke "*)'
        )
    )
    (fake.dir / "calls.log").unlink()
    done = grown.run("--swap")
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"RM_COVERAGE_AREAS={GROWN}\n" in (grown.live / ".env").read_text()
    calls = fake.calls()
    order = ["db --update-data\n", "restart valhalla-weekend", "up -d api worker"]
    order += ["mark_all_way_stops --again", "smoke --local"]
    at = [calls.index(step) for step in order]
    assert at == sorted(at), calls
    kept = (grown.state / "map-areas").read_text().splitlines()
    assert kept[-1] == f"{BUILD} {GROWN}"
    assert f"{OLD_MAP} dc-baltimore" in kept
    again = grown.run("--swap")
    assert again.returncode == 0 and said not in again.stdout, "served already"


@pytest.mark.parametrize("part", ["elevation", "basemap"])
def test_a_new_area_without_its_elevation_or_base_map_is_refused(fake, grown, part) -> None:
    manifest = fake.in_bucket("beta") / "MANIFEST.txt"
    manifest.write_text(manifest.read_text().replace(f" {part}", ""))
    write_go(fake)
    refused = grown.run("--check-go")
    assert refused.returncode == 2 and "nothing was changed" in refused.stderr
    assert ("no elevation tiles" if part == "elevation" else "Launch with --basemap") in (
        refused.stderr
    )


def test_a_slow_extra_never_holds_the_map_back(fake, home, extras_env) -> None:
    extra = fake.root / "bin" / "slow-extra"
    extra.write_text("#!/usr/bin/env bash\nsleep 30\n")
    extra.chmod(0o755)

    done, _ = box_run(
        fake, home, "--contours", CLOUD_BOX_EXTRA=str(extra), CLOUD_EXTRAS_WAIT_S="1", **extras_env
    )

    assert done.returncode == 0, done.stdout + done.stderr
    assert "is still running after the export's wait; this run goes without it" in done.stdout
    assert (fake.in_bucket("out") / "SHA256SUMS").exists()
    assert not (fake.in_bucket("out") / "contours.pmtiles").exists()


def test_an_extra_asked_for_after_the_run_started_is_skipped(fake, home, extras_env) -> None:
    (fake.dir / "rebuild_now_fails").touch()
    first, _ = box_run(fake, home, **extras_env)
    assert first.returncode != 0
    (fake.dir / "rebuild_now_fails").unlink()

    again, _ = box(fake, "--photon", **extras_env)

    assert again.returncode == 0, again.stdout + again.stderr
    assert "SKIPPED (WARNING: asked for after this run started" in again.stdout
    assert "curl" not in fake.calls()


def test_a_failed_extra_is_tried_again_when_the_run_carries_on(fake, home, extras_env) -> None:
    """A shutdown can stop Docker under a job, which then ends `failed`, not gone."""
    (fake.dir / "contours_fails").touch()
    (fake.dir / "rebuild_now_fails").touch()
    first, _ = box_run(fake, home, "--contours", **extras_env)
    assert first.returncode != 0
    rc = fake.root / "home" / "cloud-runs" / "cloud-20261011" / "state" / "contours.rc"
    for _ in range(50):
        if rc.exists():
            break
        time.sleep(0.1)
    assert rc.read_text().strip() != "0"
    for name in ("contours_fails", "rebuild_now_fails"):
        (fake.dir / name).unlink()

    again, _ = box(fake, **extras_env)

    assert again.returncode == 0, again.stdout + again.stderr
    assert (fake.in_bucket("out") / "contours.pmtiles").read_text() == "topo\n"


def test_a_photon_next_built_here_by_hand_is_never_replaced(fake, result) -> None:
    _, data = result
    (data / "photon.next" / "photon_data").mkdir(parents=True)
    (data / "photon.next" / "photon_data" / "mine").write_text("built by hand")
    with_box_extras(fake, result)

    done = importing(fake, result)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "is not from this run (built by hand?)" in done.stdout
    assert (data / "photon.next" / "photon_data" / "mine").read_text() == "built by hand"


def test_a_second_swap_keeps_the_first_swaps_old_files(fake, beta, result) -> None:
    (beta.data / "basemap").mkdir()
    (beta.data / "basemap" / "contours.pmtiles").write_text("old topo")
    (beta.data / "photon" / "photon_data" / "node_1").mkdir(parents=True)
    (beta.data / "photon" / "photon_data" / "node_1" / "segments").write_text("old index")
    shutil.copy(REPO / "scripts" / "import_photon.sh", beta.live / "scripts" / "import_photon.sh")
    shutil.copy(REPO / "compose.yaml", beta.live / "compose.yaml")
    with_box_extras(fake, result)
    assert beta.run().returncode == 0
    assert beta.run("--swap").returncode == 0

    # Both steps again, as after a smoke test that failed.
    assert beta.run().returncode == 0
    done = beta.run("--swap")

    assert done.returncode == 0, done.stdout + done.stderr
    assert (beta.data / "contours.pmtiles.previous").read_text() == "old topo"
    old = beta.data / "photon.prev" / "photon_data" / "node_1" / "segments"
    assert old.read_text() == "old index"
    assert "the box's topo lines are served already" in done.stdout
    assert not (fake.root / "incoming.box-extras").exists(), "the beta's copy goes after the swap"


def test_census_files_names_each_state_of_the_areas_once() -> None:
    listed = subprocess.run(
        [
            sys.executable,
            "-I",
            str(REPO / "scripts/cloud/census_files.py"),
            "southwest-florida,western-md-pittsburgh,dc-baltimore",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    names = [line.rsplit("/", 1)[1] for line in listed]
    assert names[:2] == ["tl_2020_12_tabblock20.zip", "fl_wac_S000_JT00_2023.csv.gz"]
    assert "tl_2020_42_tabblock20.zip" in names and "tl_2020_11_tabblock20.zip" in names
    assert len(names) == len(set(names)) == 12, "FL, MD, PA, WV, DC, VA: each once"
    assert all(line.split()[0] in ("blocks", "wac") for line in listed)


# --- box-idle-stop.sh -------------------------------------------------------------------

IDLE = REPO / "scripts" / "cloud" / "box-idle-stop.sh"
NOW = 1_800_000_000

# pgrep -f PATTERN: a match among the "box's" processes, FAKE_DIR/procs, one command line
# a line; FAKE_DIR/pgrep_broken: it cannot tell (exit 3).
FAKE_PGREP = r"""#!/usr/bin/env bash
[ ! -e "$FAKE_DIR/pgrep_broken" ] || exit 3
[ "$1" = -f ] && shift; [ "$1" = -- ] && shift
[ -e "$FAKE_DIR/procs" ] || exit 1
grep -Eq -- "$1" "$FAKE_DIR/procs"
"""
FAKE_WHO = r"""#!/usr/bin/env bash
cat "$FAKE_DIR/who" 2>/dev/null; true
"""
# aws s3 ls --recursive WATCH/: FAKE_DIR/listing, or exit FAKE_DIR/aws_rc
FAKE_IDLE_AWS = r"""#!/usr/bin/env bash
echo "aws $*" >>"$FAKE_DIR/calls.log"
[ ! -e "$FAKE_DIR/aws_rc" ] || exit "$(cat "$FAKE_DIR/aws_rc")"
cat "$FAKE_DIR/listing" 2>/dev/null || exit 1
"""


@pytest.fixture
def idle(tmp_path):
    bin_dir = tmp_path / "idle-bin"
    bin_dir.mkdir()
    for name, body in (
        ("pgrep", FAKE_PGREP),
        ("who", FAKE_WHO),
        ("aws", FAKE_IDLE_AWS),
        ("poweroff", '#!/usr/bin/env bash\necho poweroff >>"$FAKE_DIR/calls.log"\n'),
        ("systemctl", '#!/usr/bin/env bash\necho "systemctl $*" >>"$FAKE_DIR/calls.log"\n'),
    ):
        (bin_dir / name).write_text(body)
        (bin_dir / name).chmod(0o755)
    state = tmp_path / "idle-fake"
    state.mkdir()
    (state / "locks").write_text("1: POSIX  ADVISORY  WRITE 99 fe:00:1 0 EOF\n")
    runs = tmp_path / "cloud-runs"
    (runs / "cloud-x" / "state").mkdir(parents=True)
    watch = tmp_path / "idle-stop.watch"
    watch.write_text("WATCH=s3://bucket/rebuild-checkpoints/transfer\nREGION=us-west-2\n")
    conf = tmp_path / "idle-stop.conf"
    env = {
        **os.environ,
        "TZ": "UTC",
        "FAKE_DIR": str(state),
        "CLOUD_IDLE_CONF": str(conf),
        "CLOUD_IDLE_WATCH_FILE": str(watch),
        "CLOUD_IDLE_STATE": str(tmp_path / "run-state"),
        "CLOUD_IDLE_RUNS": str(runs),
        "CLOUD_IDLE_LOG": str(tmp_path / "idle-stop.log"),
        "CLOUD_AWS": str(bin_dir / "aws"),
        "CLOUD_PGREP": str(bin_dir / "pgrep"),
        "CLOUD_WHO": str(bin_dir / "who"),
        # the kernel's list of held locks (/proc/locks)
        "CLOUD_LOCKS": str(state / "locks"),
        "CLOUD_POWEROFF": str(bin_dir / "poweroff"),
        "CLOUD_SYSTEMCTL": str(bin_dir / "systemctl"),
    }

    class Idle:
        dir = state
        root = tmp_path

        def check(self, minutes: int, **more: str):
            """One timer check, `minutes` after the first."""
            return subprocess.run(
                ["bash", str(IDLE)],
                env={**env, "CLOUD_IDLE_NOW": str(NOW + minutes * 60), **more},
                capture_output=True,
                text=True,
                timeout=30,
            )

        def stopped(self) -> bool:
            log = state / "calls.log"
            return log.exists() and "poweroff" in log.read_text().split("\n")

        def reason(self) -> str:
            return (tmp_path / "run-state" / "reason").read_text()

    return Idle()


def test_idle_stop_stops_a_box_that_never_got_its_job(idle) -> None:
    """The 2026-12-22 box: started, no command ever came, idle for two hours."""
    assert idle.check(0).returncode == 0
    assert not idle.check(40).returncode and not idle.stopped()

    done = idle.check(45)

    assert done.returncode == 0 and idle.stopped()
    (line,) = (idle.root / "idle-stop.log").read_text().splitlines()
    assert "stopping the box: idle 45 of 45 min" in line
    assert "no job since the boot" in line


@pytest.mark.parametrize(
    "procs",
    [
        "/bin/bash scripts/cloud/box-rebuild.sh s3://bucket/x",
        "bash /home/ubuntu/RouteMaker/scripts/cloud/box-extra.sh photon b a d",
        "/usr/bin/ssm-document-worker 1111-2222",
        "/usr/bin/ssm-session-worker owner-abc",
        "/snap/aws-cli/current/bin/aws s3 cp /home/ubuntu/cloud-runs/x/out/a s3://b/out/a",
    ],
)
def test_idle_stop_never_stops_while_something_runs(idle, procs) -> None:
    (idle.dir / "procs").write_text(procs + "\n")
    idle.check(0)
    for minutes in (30, 60, 120, 600):
        assert idle.check(minutes).returncode == 0
    assert not idle.stopped(), idle.reason()


def test_idle_stop_never_stops_while_a_lock_is_held_or_someone_is_logged_in(idle) -> None:
    for lock in (
        idle.root / "cloud-runs" / ".box-rebuild.lock",
        idle.root / "cloud-runs" / ".box-test.lock",
        idle.root / "cloud-runs" / ".box-test.sim.lock",
        idle.root / "cloud-runs" / "cloud-x" / "state" / "contours.lock",
    ):
        lock.touch()
        inode = lock.stat().st_ino
        (idle.dir / "locks").write_text(f"2: FLOCK  ADVISORY  WRITE 4242 fe:00:{inode} 0 EOF\n")
        idle.check(0)
        assert idle.check(120).returncode == 0 and not idle.stopped()
        assert f"{lock.name} is held" in idle.reason()

    (idle.dir / "locks").write_text("")
    (idle.dir / "who").write_text("ubuntu   pts/0  2026-12-22 12:00\n")
    assert idle.check(600).returncode == 0 and not idle.stopped()
    assert "logged in" in idle.reason()


@pytest.mark.parametrize("unknown", ["pgrep_broken", "aws_rc", "no_watch", "no_locks"])
def test_idle_stop_never_stops_when_it_cannot_tell(idle, unknown) -> None:
    if unknown == "aws_rc":
        (idle.dir / "aws_rc").write_text("255")
    elif unknown == "no_watch":
        (idle.root / "idle-stop.watch").unlink()
    elif unknown == "no_locks":
        (idle.dir / "locks").unlink()
    else:
        (idle.dir / unknown).touch()
    idle.check(0)
    assert idle.check(600).returncode == 0 and idle.check(700).returncode == 0
    assert not idle.stopped()
    assert "cannot" in idle.reason() or "no WATCH" in idle.reason()
    (warning,) = (idle.root / "idle-stop.log").read_text().splitlines()
    assert "WARNING" in warning and "does not stop itself" in warning, "said once a boot"


def test_idle_stop_waits_for_inputs_arriving_in_s3(idle) -> None:
    idle.check(0)
    # extracts.tar arrived 40 minutes in: the idle time counts from then
    arrived = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(NOW + 40 * 60))
    (idle.dir / "listing").write_text(
        f"2026-12-01 10:00:00 9 rebuild-checkpoints/transfer/cloud-old/out/SHA256SUMS\n"
        f"{arrived} 9 rebuild-checkpoints/transfer/cloud-20261222/in/extracts.tar\n"
    )
    assert idle.check(60).returncode == 0 and not idle.stopped()
    assert idle.check(84).returncode == 0 and not idle.stopped()
    assert idle.check(85).returncode == 0 and idle.stopped()
    assert (
        "--recursive s3://bucket/rebuild-checkpoints/transfer/"
        in (idle.dir / "calls.log").read_text()
    )


def test_idle_stop_after_a_finished_job_and_its_overrides(idle) -> None:
    (idle.dir / "procs").write_text("/usr/bin/ssm-document-worker 1111\n")
    idle.check(0)
    idle.check(100)  # the job's last check
    (idle.dir / "procs").write_text("")
    assert not idle.check(129).returncode and not idle.stopped()
    assert idle.check(130).returncode == 0 and idle.stopped()
    assert "of 30 min (its job has ended)" in (idle.root / "idle-stop.log").read_text()

    # The owner's overrides: other limits, or never.
    (idle.dir / "calls.log").unlink()
    (idle.root / "idle-stop.conf").write_text("IDLE_AFTER_JOB_MIN=90\n")
    assert idle.check(189).returncode == 0 and not idle.stopped()
    assert idle.check(190).returncode == 0 and idle.stopped()
    (idle.dir / "calls.log").unlink()
    (idle.root / "idle-stop.conf").write_text("IDLE_STOP_OFF=1\n")
    assert idle.check(900).returncode == 0 and not idle.stopped()


def test_idle_stop_is_a_power_off_never_a_terminate(idle) -> None:
    script = IDLE.read_text()
    assert "POWEROFF=${CLOUD_POWEROFF:-poweroff}" in script
    assert "terminate-instances" not in script and "ec2 " not in script
    launch = (REPO / "scripts" / "cloud" / "launch.sh").read_text()
    assert "terminate-instances" not in launch


def test_idle_stop_installs_a_timer_that_survives_a_reboot(idle) -> None:
    root = idle.root / "box-root"
    done = subprocess.run(
        ["bash", str(IDLE), "install", "s3://bucket/rebuild-checkpoints/transfer", "us-west-2"],
        env={
            **os.environ,
            "FAKE_DIR": str(idle.dir),
            "CLOUD_IDLE_ROOT": str(root),
            "CLOUD_SYSTEMCTL": str(idle.root / "idle-bin" / "systemctl"),
        },
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    assert (root / "usr/local/sbin/routemaker-idle-stop").read_text() == IDLE.read_text()
    timer = (root / "etc/systemd/system/routemaker-idle-stop.timer").read_text()
    assert "OnBootSec=5min" in timer and "WantedBy=timers.target" in timer
    assert (
        "WATCH=s3://bucket/rebuild-checkpoints/transfer"
        in (root / "etc/routemaker/idle-stop.watch").read_text()
    )
    calls = (idle.dir / "calls.log").read_text()
    assert "systemctl enable --now routemaker-idle-stop.timer" in calls


# --- the change report ---------------------------------------------------------------


def report_run(fake, home) -> Path:
    """A sent run ready to build; the run's folder on the box."""
    assert send(fake, home).returncode == 0
    (fake.dir / "job_status").write_text("succeeded\n")
    built_tiles(fake.root / "box" / "data")
    return fake.root / "home" / "cloud-runs" / "cloud-20261011"


ROUTES_CACHE = "bucket/rebuild-checkpoints/cache/test-routes"


def test_the_box_makes_the_change_report_and_lists_it_with_its_checksum(fake, home) -> None:
    report_run(fake, home)
    kept = fake.bucket / ROUTES_CACHE / f"{OLD_MAP}.json"
    kept.parent.mkdir(parents=True)
    row = {"trip": "mall", "preset": "default", "variant": "base", "status": 200}
    kept.write_text(json.dumps({"rows": {"mall|default|base": {**row, "miles": 2, "minutes": 15}}}))

    done, _ = box(fake)

    assert done.returncode == 0, done.stdout + done.stderr
    out = fake.in_bucket("out")
    page = (out / "change-report.html").read_text()
    assert "Union Station to Constitution Gardens, 18th St NW" in page
    assert "5 min slower" in page, "the old map's kept routes are beside the new"
    assert "earlier try" not in page
    assert " change-report.html\n" in (out / "SHA256SUMS").read_text()
    assert subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=out).returncode == 0
    extras = re.search(r"^extras=(.*)$", (out / "MANIFEST.txt").read_text(), re.M).group(1)
    assert "change-report.html" in extras.split()
    assert (fake.bucket / ROUTES_CACHE / f"{BUILD}.json").exists(), "kept for the next build"

    calls = fake.calls()
    rename = calls.index("ALTER SCHEMA live RENAME TO staging")
    routers = "valhalla-standard valhalla-paved valhalla-offroad api"
    assert calls.index(f"compose up -d --no-deps {routers}") < rename
    assert calls.index(f"compose rm -sf {routers}") < rename, "gone before the table is renamed"
    # Neither the page nor the calls that made it name the bucket or the site.
    assert "bucket" not in page and "example.org" not in page and "http://" not in page


def test_the_change_report_says_when_the_old_side_is_an_earlier_try(fake, home) -> None:
    report_run(fake, home)
    (fake.dir / "old_oid").write_text("17000\n")
    done, _ = box(fake)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "earlier try" in (fake.in_bucket("out") / "change-report.html").read_text()


def test_without_a_finished_comparison_there_is_still_a_page(fake, home) -> None:
    report_run(fake, home)
    (fake.dir / "facts_fails").touch()
    done, _ = box(fake)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: the maps were not compared" in done.stdout
    page = (fake.in_bucket("out") / "change-report.html").read_text()
    assert "Not fully checked" in page and "Nothing abnormal" not in page
    assert "The two maps were not compared." in page
    assert "Union Station to Constitution Gardens" in page, "the test routes are there"


def test_test_routes_not_all_reached_are_not_kept_for_the_next_build(fake, home) -> None:
    report_run(fake, home)
    (fake.dir / "route_status").write_text("503\n")
    fuller = fake.bucket / ROUTES_CACHE / f"{BUILD}.json"
    fuller.parent.mkdir(parents=True)
    fuller.write_text("an earlier, fuller run")
    done, _ = box(fake)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (fake.in_bucket("out") / "change-report.html").exists()
    assert fuller.read_text() == "an earlier, fuller run"


def test_a_change_report_that_fails_is_a_warning(fake, home) -> None:
    report_run(fake, home)
    (fake.dir / "page_fails").touch()
    done, _ = box(fake)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: no change report from this run" in done.stdout
    out = fake.in_bucket("out")
    assert (out / "SHA256SUMS").exists() and not (out / "change-report.html").exists()
    assert "change-report" not in (out / "MANIFEST.txt").read_text()
    assert "compose rm -sf valhalla-standard" in fake.calls()


def test_the_report_carries_the_code_of_the_bundle_that_was_sent(
    fake, home, ship_data, beta
) -> None:
    shutil.rmtree(fake.in_bucket("beta"))  # the fixture's: the box makes its own
    fake.in_bucket("beta-go.txt").unlink()
    run = report_run(fake, home)

    done = run_box_with_bundle(fake, ship_data)

    assert done.returncode == 0, done.stdout + done.stderr
    out = fake.in_bucket("out")
    page = (out / "change-report.html").read_text()
    code = bundle_sha256(fake)[:12]
    assert f'<div class="card">Approval code: <b>{code}</b><br><b>Not fully checked. ' in page
    assert "<!--code" not in page and "code-->" not in page and "APPROVAL-CODE" not in page
    assert subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=out).returncode == 0
    # The page made beside the beta step has none: it is added once the bundle is final.
    assert code not in (run / "report" / "change-report.html").read_text()
    (fake.dir / "powered_off").unlink()  # the beta is another machine
    checked = beta.run("--check-go", "--go", code, "--accept-later-overrides")
    assert checked.returncode == 0, checked.stdout + checked.stderr


def test_an_export_run_again_puts_in_the_code_of_the_bundle_it_kept(fake, home, ship_data) -> None:
    run = report_run(fake, home)
    (fake.dir / "staging_absent").write_text("f\n")  # the export stops after the beta step
    assert run_box_with_bundle(fake, ship_data).returncode != 0
    assert (run / "state" / "beta.done").exists()
    (fake.dir / "staging_absent").unlink()
    (fake.dir / "powered_off").unlink(missing_ok=True)

    done = run_box_with_bundle(fake, ship_data)

    assert done.returncode == 0, done.stdout + done.stderr
    page = (fake.in_bucket("out") / "change-report.html").read_text()
    assert f"Approval code: <b>{bundle_sha256(fake)[:12]}</b>" in page


@pytest.mark.parametrize("starts", [True, False])
def test_after_a_refire_the_code_is_never_on_the_first_builds_report(
    fake, home, ship_data, starts
) -> None:
    run = report_run(fake, home)
    (fake.dir / "staging_absent").write_text("f\n")  # the export stops after the beta step
    assert run_box_with_bundle(fake, ship_data).returncode != 0
    (fake.dir / "staging_absent").unlink()
    (fake.dir / "powered_off").unlink(missing_ok=True)
    first = run / "report" / "change-report.html"
    first.write_text(first.read_text().replace("<h1>", "<h1>First build: "))
    if not starts:
        (fake.dir / "oid_fails").touch()  # the new report cannot start

    box_dir = fake.root / "box"
    dirs = ("--build-dir", str(box_dir / "build"), "--data-root", str(box_dir / "data"))
    done = fake.run(BOX, *dirs, "--refire", fake.url, CLOUD_SHIP_DATA=str(ship_data))

    assert done.returncode == 0, done.stdout + done.stderr
    page = (fake.in_bucket("out") / "change-report.html").read_text()
    assert bundle_sha256(fake)[:12] in page and "First build" not in page
    assert ("The change report failed" in page) is not starts


@pytest.mark.parametrize("bundle", ["not asked for", "failed"])
def test_with_no_beta_bundle_the_report_shows_no_code(fake, home, ship_data, bundle) -> None:
    report_run(fake, home)
    (fake.dir / "ship_fails").touch()
    done = run_box_with_bundle(fake, ship_data) if bundle == "failed" else box(fake)[0]
    assert done.returncode == 0, done.stdout + done.stderr
    page = (fake.in_bucket("out") / "change-report.html").read_text()
    assert "Approval code" not in re.sub(r"<!--.*?-->", "", page, flags=re.S)


def test_a_failed_report_says_so_beside_the_code(fake, home, ship_data) -> None:
    report_run(fake, home)
    (fake.dir / "page_fails").touch()
    done = run_box_with_bundle(fake, ship_data)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: no change report from this run" in done.stdout
    page = (fake.in_bucket("out") / "change-report.html").read_text()
    assert "The change report failed: nothing in this map was checked." in page
    assert f"Approval code: <b>{bundle_sha256(fake)[:12]}</b>" in page
    assert "change-report.html" in (fake.in_bucket("out") / "MANIFEST.txt").read_text()


def test_a_change_report_script_that_cannot_run_is_a_warning(fake, home) -> None:
    report_run(fake, home)
    done, _ = box(fake, CLOUD_BOX_REPORT="/nonexistent")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "WARNING: no change report from this run" in done.stdout


def test_a_change_report_without_its_test_routes_is_still_made(fake, home) -> None:
    report_run(fake, home)
    (fake.dir / "routes_fails").touch()
    done, _ = box(fake)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "None were planned" in (fake.in_bucket("out") / "change-report.html").read_text()


def report_stub(fake, body: str) -> str:
    """A box-report.sh of the test's own: its DIR is $3, and --clean is only recorded."""
    path = fake.root / "stub-report.sh"
    path.write_text(
        '#!/usr/bin/env bash\n[ "$1" = --clean ] && { echo "report clean" >>"$FAKE_DIR/calls.log"; '
        f"exit 0; }}\n{body}\n"
    )
    return str(path)


def test_as_shipped_the_export_waits_for_the_report_and_no_longer(fake, home) -> None:
    report_run(fake, home)
    stub = report_stub(fake, 'sleep 8; echo late >"$3/change-report.html"')
    began = time.monotonic()
    done, _ = box(fake, CLOUD_BOX_REPORT=stub)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "waiting for the change report, 1800 s at most" in done.stdout
    assert (fake.in_bucket("out") / "change-report.html").read_text() == "late\n"
    assert time.monotonic() - began < 50


def test_a_report_that_will_not_stop_is_killed_whole_and_cleared_after(fake, home) -> None:
    report_run(fake, home)
    stub = report_stub(
        fake,
        "trap '' TERM\nset -m\nsleep 300 & echo $! >\"$FAKE_DIR/child\"\n"
        'echo half >"$3/change-report.html"\nwhile :; do sleep 1; done',
    )
    done, _ = box(fake, CLOUD_BOX_REPORT=stub, CLOUD_REPORT_WAIT_S="1", CLOUD_REPORT_GRACE_S="1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert gone(int((fake.dir / "child").read_text())), "its child in another process group too"
    calls = fake.calls()
    assert calls.index("report clean") < calls.index("ALTER SCHEMA live RENAME TO staging")
    assert (fake.in_bucket("out") / "change-report.html").read_text() == "half\n"


@pytest.mark.parametrize("same_build", [True, False])
def test_a_rerun_leaves_the_lock_of_a_report_still_running(fake, home, same_build) -> None:
    """The same build's report is kept and waited for; another build's is stopped first."""
    run = report_run(fake, home)
    folder = run / "report"
    folder.mkdir(parents=True)
    lock = folder / ".lock"
    made_for = BUILD if same_build else OLD_MAP
    earlier = subprocess.Popen(
        [
            "bash",
            "-c",
            f'exec 8>>"$1/.lock"; flock 8; echo "$$ {made_for}" >"$1/.lock"; '
            'for i in $(seq 100); do sleep 0.1; done 8>&-; echo earlier >"$1/change-report.html"',
            "earlier",
            str(folder),
        ],
        start_new_session=True,
    )
    # Collected as it ends, as init does for one whose parent is gone.
    threading.Thread(target=earlier.wait, daemon=True).start()
    try:
        until = time.monotonic() + 10
        while not (lock.exists() and lock.read_text()) and time.monotonic() < until:
            time.sleep(0.05)
        inode = lock.stat().st_ino
        done, _ = box(fake)
        assert done.returncode == 0, done.stdout + done.stderr
        assert lock.stat().st_ino == inode, "the lock file is the one that was held"
        page = (fake.in_bucket("out") / "change-report.html").read_text()
        assert (page == "earlier\n") is same_build
        assert ("manage.py change_report" in fake.calls()) is not same_build
        assert earlier.wait(timeout=10) == (0 if same_build else -signal.SIGTERM)
    finally:
        if earlier.poll() is None:
            os.killpg(earlier.pid, signal.SIGKILL)
            earlier.wait()


def gone(pid: int) -> bool:
    """Whether a process has ended (a zombie nobody has collected yet counts)."""
    until = time.monotonic() + 5
    while time.monotonic() < until:
        try:
            if Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z":
                return True
        except FileNotFoundError:
            return True
        time.sleep(0.05)
    return False


# A rebuild container for box-report.sh alone. As with the real one, a command run by `exec` is
# not docker's child: killing the client leaves it running.
CONTAINER_DOCKER = r"""#!/usr/bin/env bash
shift
case "$1" in
  up) touch "$FAKE_DIR/routers"; echo up >>"$FAKE_DIR/calls.log" ;;
  rm) rm -f "$FAKE_DIR/routers"; echo rm >>"$FAKE_DIR/calls.log" ;;
  exec)
    shift
    while :; do case "$1" in -T) shift ;; -e) export "$2"; shift 2 ;; *) break ;; esac; done
    shift
    cd "$FAKE_DIR/app"
    PATH="$FAKE_DIR/app:$PATH" setsid "${@//\/data\//$FAKE_DIR/data/}" <&0 & wait $! ;;
esac
"""
# In place of its programs: the comparison and the test routes note their pid and go on for
# five minutes; the real page.
CONTAINER_PYTHON = r"""#!/usr/bin/env bash
case "$*" in
  *route_scorecard.py*) echo $$ >"$FAKE_DIR/routes.at"; exec sleep 300 ;;
  *routemaker.change_report*) PYTHONPATH="$REPO/src" exec "$REAL_PYTHON" "$@" ;;
esac
"""
CONTAINER_MANAGE = r"""#!/usr/bin/env bash
echo $$ >"$FAKE_DIR/facts.at"; exec sleep 300
"""


@pytest.mark.parametrize("killed", [False, True])
def test_stopping_the_report_stops_what_it_started_in_the_container(fake, killed) -> None:
    """On a TERM by itself; after a KILL, by --clean."""
    app = fake.dir / "app"
    (fake.dir / "data" / "rebuild").mkdir(parents=True)
    app.mkdir()
    docker = fake.root / "container-docker"
    for path, body in (
        (docker, CONTAINER_DOCKER),
        (app / "python3", CONTAINER_PYTHON),
        (app / "manage.py", CONTAINER_MANAGE),
    ):
        path.write_text(body)
        path.chmod(0o755)
    script = str(REPO / "scripts" / "cloud" / "box-report.sh")
    folder = fake.root / "report"
    env = {**fake.env, "CLOUD_DOCKER": str(docker), "REAL_PYTHON": sys.executable}
    report = subprocess.Popen(
        ["bash", script, str(fake.root), str(fake.dir / "data"), str(folder), "s3://bucket/kept"]
        + [BUILD, OLD_MAP, "1"],
        env=env,
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    marks = [fake.dir / "facts.at", fake.dir / "routes.at"]
    inside: list[int] = []
    try:
        until = time.monotonic() + 20
        while not all(m.exists() and m.read_text() for m in marks) and time.monotonic() < until:
            time.sleep(0.05)
        inside = [int(m.read_text()) for m in marks]
        assert (fake.dir / "routers").exists()
        if killed:
            subprocess.run(["pkill", "-KILL", "-s", str(report.pid)], check=True)
            report.wait(timeout=10)
            clean = subprocess.run(["bash", script, "--clean", str(fake.root)], env=env, timeout=40)
            assert clean.returncode == 0
        else:
            report.terminate()
            report.wait(timeout=40)
            page = (folder / "change-report.html").read_text()
            assert "Not fully checked" in page and "The two maps were not compared." in page
        assert all(gone(pid) for pid in inside)
        assert not (fake.dir / "routers").exists()
        assert not (fake.bucket / "bucket" / "kept" / f"{BUILD}.json").exists()
    finally:
        for pid in (report.pid, *inside):
            try:
                os.killpg(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        report.wait()


def test_past_the_wait_the_page_is_made_from_the_routes_planned(fake, home) -> None:
    """The routes would go on for a minute."""
    report_run(fake, home)
    (fake.dir / "routes_hang").touch()
    began = time.monotonic()
    done, _ = box(fake, CLOUD_REPORT_WAIT_S="3")
    assert done.returncode == 0, done.stdout + done.stderr
    assert time.monotonic() - began < 30
    page = (fake.in_bucket("out") / "change-report.html").read_text()
    assert "Union Station to Constitution Gardens" in page
    assert (
        "out of time"
        in (fake.root / "home/cloud-runs/cloud-20261011/report/report.log").read_text()
    )


def test_a_resumed_run_keeps_a_finished_change_report(fake, home) -> None:
    run = report_run(fake, home)
    (fake.dir / "staging_absent").write_text("f\n")  # the export stops after the report
    done, _ = box(fake)
    assert done.returncode != 0
    assert (run / "state" / "report.done").exists()
    made = (run / "report" / "change-report.html").read_text()
    asked = fake.calls().count("manage.py change_report")
    assert asked == 1
    (fake.dir / "staging_absent").unlink()
    (fake.dir / "powered_off").unlink(missing_ok=True)

    done, _ = box(fake)

    assert done.returncode == 0, done.stdout + done.stderr
    assert fake.calls().count("manage.py change_report") == asked, "not made again"
    assert (fake.in_bucket("out") / "change-report.html").read_text() == made


def test_a_runs_own_limits_are_its_options(fake, home) -> None:
    places_beside(fake, home, "doing\nsucceeded\n")
    (fake.dir / "places_hang").write_text("4")  # still going when the build is done

    done, _ = box(
        fake, "--places-limit-min", "240", "--report-wait-min", "90", CLOUD_POLL_S="1",
        CLOUD_PLACES_LIMIT_S="1",
    )  # fmt: skip

    assert done.returncode == 0, done.stdout + done.stderr
    assert "waiting for the places files started beside the build, 14400 s at most" in done.stdout
    assert "WARNING: no places" not in done.stdout


def test_a_box_without_the_disk_the_launch_names_refuses_before_fetching(fake, home) -> None:
    assert send(fake, home).returncode == 0
    (fake.dir / "df").write_text(f"{300 * GIB} {60 * GIB} {240 * GIB}\n")

    done, _ = box(fake, "--disk-gb", "260", "--preflight-only")

    assert done.returncode == 2
    assert "240 GB free" in done.stderr and "with 260 GB (--disk-gb)" in done.stderr
    (fake.dir / "df").write_text(f"{400 * GIB} {20 * GIB} {380 * GIB}\n")
    done, _ = box(fake, "--disk-gb", "260", "--preflight-only")
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize("option", ["--places-limit-min", "--report-wait-min", "--disk-gb"])
def test_the_box_takes_a_limit_as_a_whole_number_only(fake, home, option) -> None:
    done, _ = box(fake, option, "0")
    assert done.returncode == 2 and f"{option} must be a whole number" in done.stderr


TO_RATE = {
    "ways-to-rate.jsonl.gz",
    "other-roads.jsonl.gz",
    "groups-to-rate.jsonl.gz",
    "to-rate-summary.json",
    "junctions-to-rate.jsonl.gz",
    "junction-nodes.tsv",
}


def to_rate_sent(fake) -> set[str]:
    """The files to rate in out/, each on MANIFEST.txt's extras= line and in SHA256SUMS."""
    out = fake.in_bucket("out")
    found = {p.name for p in out.iterdir()} & TO_RATE
    extras = re.search(r"^extras=(.*)$", (out / "MANIFEST.txt").read_text(), re.M).group(1)
    assert found == set(extras.split()) & TO_RATE
    assert all(f" {name}\n" in (out / "SHA256SUMS").read_text() for name in found)
    return found


def test_the_box_writes_what_there_is_to_rate_in_the_areas_named(fake, home) -> None:
    done, _ = box_run_with_extract(fake, home, "--rate-areas", "dc-baltimore")

    assert done.returncode == 0, done.stdout + done.stderr
    assert to_rate_sent(fake) == TO_RATE
    calls = fake.calls()
    assert (
        "rating_export --schema live --areas dc-baltimore --pbf /data/extracts/source.osm.pbf"
        in calls
    )
    assert "junction_export --unrated --area dc-baltimore" in calls
    assert calls.index("rating_export --schema") < calls.index(
        "ALTER SCHEMA live RENAME TO staging"
    )


def test_nothing_is_written_to_rate_unless_asked(fake, home) -> None:
    done, _ = box_run_with_extract(fake, home)

    assert done.returncode == 0, done.stdout + done.stderr
    assert to_rate_sent(fake) == set()
    assert "rating_export --schema" not in fake.calls()
    assert "junction_export --unrated" not in fake.calls()


RATED = ("rated-roads.jsonl.gz", "rated-junctions.jsonl.gz")


def test_every_run_sends_the_rated_streets_and_junctions_for_the_model(fake, home) -> None:
    done, _ = box_run_with_extract(fake, home)

    assert done.returncode == 0, done.stdout + done.stderr
    out = fake.in_bucket("out")
    for name in RATED:
        assert (out / name).is_file()
        assert f" {name}\n" in (out / "SHA256SUMS").read_text()
        assert name in (out / "MANIFEST.txt").read_text()


@pytest.mark.parametrize(
    "flag, what, lost",
    [("rated_fails", "streets", RATED[0]), ("rated_junctions_fail", "junctions", RATED[1])],
)
def test_a_rated_list_that_fails_does_not_stop_the_map_or_the_other(
    fake, home, flag, what, lost
) -> None:
    (fake.dir / flag).touch()

    done, _ = box_run_with_extract(fake, home)

    assert done.returncode == 0, done.stdout + done.stderr
    assert f"WARNING: no rated {what}" in done.stdout
    assert {n for n in RATED if (fake.in_bucket("out") / n).exists()} == set(RATED) - {lost}


@pytest.mark.parametrize(
    "failing, left",
    [("rating_export", {n for n in TO_RATE if "junction" in n}),
     ("junction_export", {n for n in TO_RATE if "junction" not in n})],
)  # fmt: skip
def test_a_list_to_rate_that_fails_is_said_and_the_map_still_goes_home(
    fake, home, failing, left
) -> None:
    (fake.dir / f"{failing}_fails").touch()

    done, _ = box_run_with_extract(fake, home, "--rate-areas", "dc-baltimore")

    assert done.returncode == 0, done.stdout + done.stderr
    what = "roads" if failing == "rating_export" else "junctions"
    assert f"WARNING: no {what} to rate from this run" in done.stdout
    assert to_rate_sent(fake) == left


def test_a_reclaim_during_the_after_step_has_it_done_again_on_return(
    fake, home, spot_notice
) -> None:
    """AWS takes the box back: Docker stops first, so the lists to rate fail as warnings."""
    failing = [fake.dir / "rating_export_fails", fake.dir / "junction_export_fails"]
    for flag in failing:
        flag.touch()
    rate = ("--rate-areas", "dc-baltimore")

    cut, _ = box_run_with_extract(fake, home, *rate, CLOUD_IMDS=spot_notice)

    assert cut.returncode != 0 and "AWS is taking the box back" in cut.stderr
    state = fake.root / "home" / "cloud-runs" / "cloud-20261011" / "state"
    assert (state / "wait.done").exists() and not (state / "after.done").exists()
    assert boot_lines(fake) and not fake.in_bucket("failed").exists()

    for flag in failing:
        flag.unlink()
    done, _ = box(fake, "--from-boot")
    assert done.returncode == 0, done.stdout + done.stderr
    assert to_rate_sent(fake) == TO_RATE


def test_an_area_to_rate_that_is_not_built_is_refused_at_the_start(fake, home) -> None:
    assert send(fake, home).returncode == 0

    done, _ = box(fake, "--rate-areas", "west-virginia", "--preflight-only")

    assert done.returncode == 2
    assert "--rate-areas names west-virginia, which this run does not build" in done.stderr
