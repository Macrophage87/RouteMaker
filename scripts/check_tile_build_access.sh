#!/usr/bin/env bash
# Build tiny extracts with the real valhalla_build_tiles and check what reaches the tiles,
# the five real-tile suites (SUITES below): that every bicycle closure does (access), that the
# median ends' no-U-turn restrictions hold for a bicycle (median_uturns), that signalised
# crossings carry their signal (signals), that a sidewalk is ridden only beside a very
# stressful road (sidewalk_price), and that a routed leg traced round a corner stays on the
# streets (trace_corners). CI runs it on every release pull request, in the
# pipeline image it builds (.github/workflows/ci.yml).
#
# Runs inside the pipeline image, which has Valhalla and osmium but no pytest,
# using a local image only (--pull never), with no network, a memory cap and a
# timeout. The repo is mounted read-only. The tiles go to a throwaway directory.
#
#   scripts/check_tile_build_access.sh [image]
#
# ROUTEMAKER_REQUIRE_TILE_BUILD=1 is set inside the container: it is what makes
# a missing Valhalla binary a failure rather than a skip, and the documented way
# to force tests/test_tile_build_access.py anywhere it must not skip.
#
# Run it before deploying any change to lua/, valhalla/ or the image's Valhalla
# (docs/OPERATIONS.md, "Bicycle closures in the tiles"). About 2 s.
#
# Exit 0: every suite held. 1: at least one case failed. 2: missing binaries.
set -euo pipefail

IMAGE="${1:-ghcr.io/macrophage87/routemaker-pipeline:dev}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/tile-build-access.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

check() {
  MSYS_NO_PATHCONV=1 timeout 600 docker run --rm --pull never \
    --memory=1g --memory-swap=1g --network none \
    --user "$(id -u):$(id -g)" \
    -v "$REPO:/repo:ro" -v "$WORK:/work" \
    -e TMPDIR=/work -e ROUTEMAKER_REQUIRE_TILE_BUILD=1 \
    --entrypoint /opt/venv/bin/python3 \
    "$IMAGE" "/repo/tests/$1" </dev/null
}

# Every real-tile suite, each run even when one before it failed; the worse exit wins.
SUITES="test_tile_build_access.py test_tile_build_median_uturns.py test_tile_build_signals.py test_tile_build_sidewalk_price.py test_tile_build_sidewalk_routes.py test_tile_build_spot_fix.py test_tile_build_trace_corners.py"
status=0
for suite in $SUITES; do
  rc=0
  check "$suite" || rc=$?
  if [ "$rc" -gt "$status" ]; then status=$rc; fi
done
exit "$status"
