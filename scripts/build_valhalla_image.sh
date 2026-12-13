#!/bin/sh
# DRAFT, not wired into any deploy: build a Valhalla image at the pinned version
# (valhalla/vendor/VERSION) with RouteMaker's patches (valhalla/patches/*.patch)
# applied, using upstream's own docker/Dockerfile.
#
#   scripts/build_valhalla_image.sh [tag]
#
# tag defaults to ghcr.io/macrophage87/routemaker-valhalla:<version>-rm<patch count>.
# Nothing is pushed; production keeps ghcr.io/valhalla/valhalla:<version> until
# compose.yaml / compose.beta.yaml are changed on purpose (valhalla/patches/README.md).
#
# The source is cloned at the tag into a fresh scratch directory, each patch must
# apply cleanly (`git apply --check` first, so a half-applied tree is never built),
# and the image is built from that tree. A full build takes an hour or more on 4
# cores; set CONCURRENCY to limit the build's jobs.
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="$(cat "$ROOT/valhalla/vendor/VERSION")"
PATCHES="$ROOT/valhalla/patches"
COUNT="$(find "$PATCHES" -maxdepth 1 -name '*.patch' | wc -l | tr -d ' ')"
TAG="${1:-ghcr.io/macrophage87/routemaker-valhalla:${VERSION}-rm${COUNT}}"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

git clone --quiet --depth 1 --branch "$VERSION" --recurse-submodules --shallow-submodules \
  https://github.com/valhalla/valhalla "$WORK/valhalla"

for patch in "$PATCHES"/*.patch; do
  [ -e "$patch" ] || continue
  git -C "$WORK/valhalla" apply --check "$patch" ||
    { echo "$(basename "$patch") does not apply to Valhalla ${VERSION}" >&2; exit 1; }
  git -C "$WORK/valhalla" apply "$patch"
  echo "applied $(basename "$patch")"
done

docker build \
  --build-arg CONCURRENCY="${CONCURRENCY:-$(nproc)}" \
  --build-arg VERSION_MODIFIER="rm${COUNT}" \
  -f "$WORK/valhalla/docker/Dockerfile" \
  -t "$TAG" \
  "$WORK/valhalla"
echo "built ${TAG} (Valhalla ${VERSION} + ${COUNT} patch(es)); not pushed"
