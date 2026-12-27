#!/usr/bin/env bash
# One of box-rebuild.sh's background jobs, started by it beside the rebuild when the run was
# launched with --contours, --photon or --basemap. Run ON THE BOX, by box-rebuild.sh; docs/OPERATIONS.md,
# "Rebuilding on the cloud box", "Topo lines and place search on the box".
#
#   box-extra.sh contours|photon|basemap BUILD_DIR AREAS DIR
#
#   contours  scripts/build_contours.py for AREAS in GDAL's pinned image, its downloads kept in
#             DIR/work until it succeeds (a restart fetches nothing again). Its memory cap is
#             CLOUD_CONTOURS_MIB MiB, which box-rebuild.sh sets from what the box has left beside
#             the rebuild (--contours-memory); run by hand without it, the box's memory less 8 GiB
#             (our default, unmeasured), 2 GiB at least and 16 GiB at most. Measured figures:
#             docs/OPERATIONS.md, "Topo lines and place search on the box".
#             Writes DIR/contours.pmtiles
#   photon    downloads GraphHopper's USA Photon dump and its .md5 into DIR (a stopped download
#             is resumed), then scripts/import_photon.sh with AREAS: the md5 check, the trim to
#             AREAS's boxes and Photon's import, in the image compose.yaml serves Photon from,
#             capped at 3 GB (it picks up again after a finished trim). Writes DIR/photon.tar
#             (the index) and DIR/photon.txt (the image and the boxes, which home checks).
#             The download is made only because the launch named --photon: that flag is the
#             owner's yes to this one download (docs/DEPLOYMENT.md, "Photon", step 1)
#
#   basemap   scripts/fetch_basemap.sh for AREAS into CLOUD_DATA_ROOT/basemap, in the pinned curl
#             image as uid 10001 (docs/OPERATIONS.md, "The base map"), where the beta's bundle
#             and a copy of the site on this box both read it. Writes DIR/basemap.txt (its stamps)
#
# Exits 0 once the file is written. Environment: CLOUD_CONTOURS_MIB and CLOUD_DATA_ROOT (above),
# CLOUD_BASEMAP_LIMIT_S [7200, the longest the base map may take]; for tests,
# CLOUD_DOCKER [docker], CLOUD_CURL [curl], CLOUD_IMPORT_PHOTON [BUILD_DIR/scripts/import_photon.sh],
# CLOUD_MEMINFO [/proc/meminfo].
set -Eeuo pipefail

[ $# = 4 ] || { echo "usage: box-extra.sh contours|photon|basemap BUILD_DIR AREAS DIR" >&2; exit 2; }
job=$1 build=$2 areas=$3 dir=$4
DOCKER=${CLOUD_DOCKER:-docker}
CURL=${CLOUD_CURL:-curl}
note() { echo "box-extra $job: $(date -u +%H:%M:%SZ) $*"; }
mkdir -p "$dir"

case "$job" in
	contours)
		# The image docs/OPERATIONS.md ("Topo lines") runs it in.
		image=ghcr.io/osgeo/gdal:ubuntu-small-3.9.3
		[ ! -s "$dir/contours.pmtiles" ] || { note "built before"; exit 0; }
		mib=${CLOUD_CONTOURS_MIB:-}
		if [ -z "$mib" ]; then
			box=$(awk '/^MemTotal:/ { print int($2 / 1024) }' "${CLOUD_MEMINFO:-/proc/meminfo}" 2>/dev/null || true)
			[[ "$box" =~ ^[1-9][0-9]*$ ]] || { note "cannot read the box's memory; set CLOUD_CONTOURS_MIB"; exit 2; }
			mib=$((box - 8192))
			[ "$mib" -ge 2048 ] || mib=2048
			[ "$mib" -le 16384 ] || mib=16384
		fi
		[[ "$mib" =~ ^[1-9][0-9]*$ ]] || { echo "box-extra.sh: CLOUD_CONTOURS_MIB must be a whole number of MiB" >&2; exit 2; }
		mkdir -p "$dir/out" "$dir/work"
		"$DOCKER" rm -f rm-box-contours >/dev/null 2>&1 || true
		note "building the topo lines for $areas, capped at $mib MiB"
		"$DOCKER" run --rm --name rm-box-contours -u "$(id -u):$(id -g)" \
			--memory "${mib}m" --memory-swap "${mib}m" -e RM_COVERAGE_AREAS="$areas" \
			-v "$dir/out:/out" -v "$dir/work:/work" \
			-v "$build/scripts/build_contours.py:/build_contours.py:ro" \
			-v "$build/src/config/areas:/areas:ro" \
			"$image" python3 /build_contours.py --out /out --work /work --keep-work --areas-dir /areas \
			</dev/null
		[ -s "$dir/out/contours.pmtiles" ] || { note "build_contours.py wrote no contours.pmtiles"; exit 1; }
		mv "$dir/out/contours.pmtiles" "$dir/contours.pmtiles"
		rm -rf "${dir:?}/work" "${dir:?}/out"
		note "done: $(du -h "$dir/contours.pmtiles" | cut -f1)"
		;;
	photon)
		# The one file the owner approved (docs/DEPLOYMENT.md, "Photon").
		url=https://download1.graphhopper.com/public/north-america/usa/photon-dump-usa-1.0-latest.jsonl.zst
		dump="$dir/${url##*/}"
		import=${CLOUD_IMPORT_PHOTON:-$build/scripts/import_photon.sh}
		[ ! -s "$dir/photon.tar" ] || { note "built before"; exit 0; }
		if [ ! -e "$dir/download.done" ]; then
			note "downloading ${url##*/} and its .md5 (about 5.1 GB)"
			# A stalled transfer gives up (under 50 kB/s for 2 minutes) and is tried again, the
			# download resumed, instead of holding the job until the export's wait runs out.
			"$CURL" -fsSL --retry 5 --retry-all-errors --connect-timeout 30 --max-time 300 -o "$dump.md5" "$url.md5"
			"$CURL" -fsSL -C - --retry 20 --retry-all-errors --connect-timeout 30 \
				--speed-limit 50000 --speed-time 120 -o "$dump" "$url"
			touch "$dir/download.done"
		fi
		if [ ! -e "$dir/imported.done" ]; then
			# import_photon.sh refuses a folder that exists unless its trim finished.
			[ -f "$dir/index/trimmed.done" ] || rm -rf "${dir:?}/index"
			note "trimming to $areas and importing (import_photon.sh checks the .md5 first)"
			RM_COVERAGE_AREAS=$areas bash "$import" "$dump" "$dir/index"
			[ -d "$dir/index/photon_data/node_1" ] || { note "import_photon.sh left no index"; exit 1; }
			touch "$dir/imported.done"
		fi
		{
			echo "image=$(RM_COVERAGE_AREAS=$areas bash "$import" --print-image)"
			RM_COVERAGE_AREAS=$areas bash "$import" --print-boxes | sed 's/^/box=/'
		} >"$dir/photon.txt"
		# photon.tar last: once it is there, the job is done.
		tar -C "$dir/index" -cf "$dir/photon.tar.part" .
		mv "$dir/photon.tar.part" "$dir/photon.tar"
		rm -rf "${dir:?}/index" "$dump" "$dump.md5"
		note "done: index $(du -h "$dir/photon.tar" | cut -f1)"
		;;
	basemap)
		data=${CLOUD_DATA_ROOT:-}
		[ -d "${data:-/nonexistent}/basemap" ] || { note "no CLOUD_DATA_ROOT/basemap to write (${data:-CLOUD_DATA_ROOT is not set})"; exit 2; }
		image=docker.io/curlimages/curl@sha256:58adaa4e8dca9c988bae2aba4ab3434a0bb2da16bbe3f92dec39ec7785166777
		"$DOCKER" rm -f rm-box-basemap >/dev/null 2>&1 || true
		note "fetching the base map for $areas"
		# The script is copied out first: uid 10001 may not reach into the box user's home.
		install -m 644 "$build/scripts/fetch_basemap.sh" "$dir/fetch_basemap.sh"
		rc=0
		timeout "${CLOUD_BASEMAP_LIMIT_S:-7200}" "$DOCKER" run --rm --name rm-box-basemap -u 10001:10001 \
			-e DATA_ROOT="$data" -e RM_COVERAGE_AREAS="$areas" -v "$data/basemap:$data/basemap" \
			-v "$dir/fetch_basemap.sh:/fetch_basemap.sh:ro" --entrypoint sh "$image" /fetch_basemap.sh </dev/null || rc=$?
		if [ "$rc" != 0 ]; then
			"$DOCKER" rm -f rm-box-basemap >/dev/null 2>&1 || true
			note "fetch_basemap.sh failed ($rc)"
			exit 1
		fi
		cat "$data/basemap/.region.source" "$data/basemap/.assets.source" >"$dir/basemap.txt"
		note "done: $(du -h "$data/basemap/region.pmtiles" | cut -f1)"
		;;
	*) echo "box-extra.sh: no job $job" >&2; exit 2 ;;
esac
