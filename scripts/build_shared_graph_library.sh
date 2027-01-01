#!/usr/bin/env bash
# Build valhalla/shared/sharedgraph.so, the small library that lets a router read the store all the
# graphs share (docs/OPERATIONS.md, "One shared store for the routing graphs").
#
#   scripts/build_shared_graph_library.sh           build it and put it in the repository
#   scripts/build_shared_graph_library.sh --check   build it again and compare, changing nothing
#
# The result is committed: the router image is used as published, by digest, and has no compiler,
# and neither needs the server one. It is built in Debian's gcc image, named by digest, so the same source
# gives the same bytes on any x86-64 machine with Docker. tests/test_shared_graphs.py fails when
# the source changed and the library was not rebuilt. It may use nothing newer than the
# router image's own C library (glibc 2.39, Ubuntu 24.04); this script checks that.
set -euo pipefail
export LC_ALL=C

IMAGE=gcc:14.2.0@sha256:b99b86a28812b1e6453a231a947dc43d76fe192788a12f344a9b568bf9f5d24c
here=$(cd "$(dirname "${BASH_SOURCE[0]}")/../valhalla/shared" && pwd)
case "${1:-}" in '' | --check) ;; *) sed -n '2,/^set -e/p' "${BASH_SOURCE[0]}" | sed '$d; s/^# \{0,1\}//'; exit 2 ;; esac
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
sha=$(sha256sum "$here/sharedgraph.c" | cut -d' ' -f1)
docker run --rm -i --platform linux/amd64 --network none "$IMAGE" sh -euc '
cat >/tmp/sharedgraph.c
cd /tmp
gcc -std=gnu11 -O2 -Wall -Wextra -Werror -fPIC -shared -s "-DSOURCE_SHA256=\"$1\"" \
	-Wl,--build-id=none -Wl,-z,relro,-z,now -Wl,-z,noexecstack -o sharedgraph.so sharedgraph.c
cat sharedgraph.so' sh "$sha" <"$here/sharedgraph.c" >"$out/sharedgraph.so"
newest=$(grep -ao 'GLIBC_2\.[0-9]*' "$out/sharedgraph.so" | sort -t. -k2n | tail -n 1)
[ "${newest#GLIBC_2.}" -le 39 ] || { echo "it needs $newest, newer than the router image has (2.39)" >&2; exit 1; }
if [ "${1:-}" = --check ]; then
	cmp "$out/sharedgraph.so" "$here/sharedgraph.so" || { echo "the committed library is not what this source builds" >&2; exit 1; }
	echo "the committed library is what this source builds (needs $newest)"
else
	install -m 644 "$out/sharedgraph.so" "$here/sharedgraph.so"
	echo "wrote $here/sharedgraph.so (needs $newest)"
fi
