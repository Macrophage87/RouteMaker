#!/usr/bin/env bash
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
# The owner's format: every check first, one numbered line each; the tools' own output goes
# to the log only; the last line is PASSED, or FAILED with the reason, and names the log.
#
# The source is cloned at the tag into a fresh scratch directory and must be the commit
# pinned for that tag below (a moved tag stops the build); each patch must apply cleanly
# (`git apply --check` first, so a half-applied tree is never built), and the image is
# built from that tree. A full build takes an hour or more on 4 cores; set CONCURRENCY to
# limit the build's jobs.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PATCHES="$ROOT/valhalla/patches"
# The commit each Valhalla tag we build must be (git ls-remote; 3.9.1 is a lightweight tag
# on "Release 3.9.1 (#6372)"). A new VERSION needs its line here before it builds.
pinned_commit() {
	case "$1" in
		3.9.1) echo bafb69902220615a48307d5c790fb6c943802ba4 ;;
		*) return 1 ;;
	esac
}
# Room the build needs on the scratch disk and on Docker's: the source with its submodules
# and the build's layers. Our default, unmeasured.
MIN_FREE_GB=${MIN_FREE_GB:-40}

LOG="${BUILD_LOG_DIR:-$HOME/routemaker-logs}/build_valhalla_image-$(date -u +%Y%m%dT%H%M%SZ).log"
mkdir -p "$(dirname "$LOG")"
: >"$LOG"
TOTAL=6
n=0
open=""

fail() {
	if [ -n "$open" ]; then echo "Test $n of $TOTAL: $open ... FAIL" >&2; fi
	echo "FAILED: $1. Log: $LOG" >&2
	exit 1
}
check() { n=$((n + 1)); open=$1; }
pass() { echo "Test $n of $TOTAL: $open ... PASS"; open=""; }
run() { "$@" >>"$LOG" 2>&1; }

# The one input, taken first: the image tag. There are no prompts.
VERSION="$(cat "$ROOT/valhalla/vendor/VERSION" 2>>"$LOG")" || fail "cannot read valhalla/vendor/VERSION"
COUNT="$(find "$PATCHES" -maxdepth 1 -name '*.patch' 2>>"$LOG" | wc -l | tr -d ' ')"
TAG="${1:-ghcr.io/macrophage87/routemaker-valhalla:${VERSION}-rm${COUNT}}"

# --- Every check, before any work ---
check "docker is installed"
command -v docker >/dev/null 2>&1 || fail "docker is not installed"
pass
check "the Docker daemon is running"
run docker info || fail "the Docker daemon is not running (or this user cannot reach it)"
pass
check "git is installed"
command -v git >/dev/null 2>&1 || fail "git is not installed"
pass
check "Valhalla $VERSION has a pinned commit in this script"
COMMIT="$(pinned_commit "$VERSION")" || fail "no pinned commit for Valhalla $VERSION; add it to pinned_commit"
pass
check "valhalla/patches holds at least one patch"
[ "$COUNT" -gt 0 ] || fail "no *.patch in $PATCHES"
pass
check "at least $MIN_FREE_GB GB free for the scratch tree and Docker's storage"
docker_root="$(docker info -f '{{.DockerRootDir}}' 2>>"$LOG")" || docker_root=""
for dir in "${TMPDIR:-/tmp}" ${docker_root:+"$docker_root"}; do
	[ -d "$dir" ] || continue
	free_gb=$(($(df -Pk "$dir" | awk 'NR == 2 { print $4 }') / 1048576))
	[ "$free_gb" -ge "$MIN_FREE_GB" ] || fail "$dir has $free_gb GB free, under $MIN_FREE_GB GB"
done
pass

# --- The work: every tool's output to the log only ---
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

run git clone --depth 1 --branch "$VERSION" --recurse-submodules --shallow-submodules \
	https://github.com/valhalla/valhalla "$WORK/valhalla" ||
	fail "cloning Valhalla $VERSION failed"
head="$(git -C "$WORK/valhalla" rev-parse HEAD 2>>"$LOG")" || fail "cannot read the cloned commit"
[ "$head" = "$COMMIT" ] || fail "tag $VERSION is commit $head, not the pinned $COMMIT"
echo "Valhalla $VERSION is the pinned commit $COMMIT" >>"$LOG"

for patch in "$PATCHES"/*.patch; do
	run git -C "$WORK/valhalla" apply --check "$patch" ||
		fail "$(basename "$patch") does not apply to Valhalla $VERSION"
	run git -C "$WORK/valhalla" apply "$patch" || fail "applying $(basename "$patch") failed"
	echo "applied $(basename "$patch")" >>"$LOG"
done

run docker build \
	--build-arg CONCURRENCY="${CONCURRENCY:-$(nproc)}" \
	--build-arg VERSION_MODIFIER="rm${COUNT}" \
	-f "$WORK/valhalla/docker/Dockerfile" \
	-t "$TAG" \
	"$WORK/valhalla" ||
	fail "docker build failed"
echo "built $TAG (Valhalla $VERSION + $COUNT patch(es)); not pushed"
echo "PASSED. Log: $LOG"
