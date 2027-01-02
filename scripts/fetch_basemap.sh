#!/bin/sh
# Fetch the self-hosted base map into ${DATA_ROOT}/basemap, which compose binds
# read-only into Caddy at /srv/basemap and the Caddyfile serves at /basemap/*.
#
# PLAN.md "Base map": a PMTiles file extracted with `pmtiles extract` from the
# Protomaps daily build against the coverage region, with glyphs and sprites
# self-hosted beside it. What ends up in the directory:
#
#     region.pmtiles        the Protomaps basemap (v4 schema) over BBOX
#     fonts/<stack>/<range>.pbf, fonts/OFL.txt
#                           the glyphs, from protomaps/basemaps-assets
#     sprites/v4/<flavor>.json|.png|@2x.*, sprites/README.md
#                           the sprites, from the same commit, with that
#                           commit's README, which is where it states the
#                           licence of each directory
#     .region.source, .assets.source
#                           what each was made from; a run whose pins match
#                           these, with the files present, does nothing
#
# Licences and required credits are in docs/OPERATIONS.md, "The base map".
#
# Every input is pinned below. The pmtiles binary and the assets archive are
# checked against a sha256 before anything is unpacked, and a mismatch installs
# nothing. The region is not checksummed, because there is nothing to check it
# against - Protomaps publishes no digest for a daily build and an extract is
# a new file - so `pmtiles verify` is run on it instead before it is moved in.
#
# Usage. DATA_ROOT must be set, and the run must be as the owner of
# ${DATA_ROOT}/basemap, which scripts/prepare_data_root.sh hands to uid 10001.
# That uid has no account on the host and cannot read a checkout under a home
# directory, so the documented form runs the script in a container as 10001
# with only the script and that one directory mounted (docs/OPERATIONS.md,
# "The base map", has the command). The image needs sh, curl, tar, sha256sum
# and cut; the pinned pmtiles binary needs x86_64 Linux.
#
# `--build YYYYMMDD` overrides PROTOMAPS_BUILD for one run. build.protomaps.com
# keeps daily builds for a limited time only, so a pin older than that is a 404.
# Without --build, a pinned day that is gone does not fail the run: a region
# already installed over BBOX is kept, then our own kept copy (below) over BBOX,
# and otherwise the newest day available in the last FALLBACK_DAYS is used; each
# way it says to bump the pin. A pin older than REFRESH_AFTER_DAYS is reminded
# about on every run. `--print-stamps` prints what the stamps of a finished run
# with these pins would hold, and exits.
#
# Our own copy (the owner, 2026-10-29): after a good region is in place, a copy
# of it and its stamp is kept in BASEMAP_KEEP_DIR, by default
# ${DATA_ROOT}/backups/basemap, so a rebuild of the directory never depends on
# Protomaps still publishing the day. A region whose stamp the copy matches is
# installed from the copy with no download. Left at the default, a keep
# directory that is missing or not writable only skips the copy, with a note;
# named in BASEMAP_KEEP_DIR, it is an error.
#
# Nothing here touches the running stack: Caddy reads the files on each
# request, so a replaced region.pmtiles is served on the next one. The files
# are made world-readable, since the edge reads them as its own uid. There is
# no lock: two runs at once over the same directory delete each other's work.

set -eu

PMTILES_VERSION="1.31.2"
# The release asset's sha256 as GitHub records it for the asset (the release
# publishes no separate checksums file).
PMTILES_SHA256="3ed7dbf4ec2e6dfe5e25b6f70d1ffc932729f93c86db353bf514dd71010a312f"
PMTILES_URL="https://github.com/protomaps/go-pmtiles/releases/download/v${PMTILES_VERSION}/go-pmtiles_${PMTILES_VERSION}_Linux_x86_64.tar.gz"

ASSETS_COMMIT="028c18f713baecad011301ff7a69acc39bcc2ae7"
ASSETS_SHA256="57e40e8c512bd8042d0a3a251f19d0d1c8523ad963c666c3c6643bada4dc92d0"
ASSETS_URL="https://github.com/protomaps/basemaps-assets/archive/${ASSETS_COMMIT}.tar.gz"

PROTOMAPS_BUILD="20261218"
# How far back to look for a build when the pin is gone, and how old a pin gets
# before every run says to refresh it.
FALLBACK_DAYS=30
REFRESH_AFTER_DAYS=45
# settings.COVERAGE_BBOX, west,south,east,north; tests/test_basemap.py holds
# the two equal.
BBOX="-78.05,38.2,-76.02,39.72"
# settings.SOUTHWEST_FLORIDA_BBOX: a second region of the base map when RM_COVERAGE_AREAS names
# the area. The two boxes are then extracted as one MultiPolygon (`pmtiles extract --region`),
# and BBOX, which the stamps record, names both, so the region is fetched again.
FLORIDA_BBOX="-82.75,25.65,-80.70,27.45"
# Each joined area's boxes (its file in src/config/areas; tests/test_fetch_basemap.py holds the two
# equal) are regions of the base map too when RM_COVERAGE_AREAS names it. They are written here
# because the documented command mounts this script alone, into an image with no Python.
joined_boxes() {
	case "$1" in
	virginia) echo "-78.76,37.1,-76.02,38.2;-79.49,38.2,-78.05,39.72" ;;
	western-md-pittsburgh) echo "-80.43,39.43,-78.05,39.72;-79.49,38.2,-78.05,39.43;-80.53,39.72,-78.6,41.18" ;;
	virginia-rest) echo "-83.7,36.52,-75.22,37.1;-83.7,37.1,-78.76,38.2;-79.91,38.2,-79.49,38.62;-76.02,37.1,-75.22,38.05" ;;
	west-virginia) echo "-82.67,37.18,-79.4,39.72;-80.89,39.72,-80.52,40.66" ;;
	maryland-delaware) echo "-76.02,37.88,-75.03,39.86;-76.6,37.88,-76.02,38.2" ;;
	pennsylvania-south-jersey) echo "-78.83,38.91,-74.29,39.95;-79.41,39.95,-74.46,40.45;-79.48,40.45,-75.04,40.7;-80.54,40.7,-76.78,41.2;-80.54,41.2,-78.06,41.65;-80.54,41.65,-79.59,42.29;-75.12,38.77,-74.94,38.91" ;;
	northern-pennsylvania) echo "-79.63,40.4,-74.67,42.02" ;;
	new-york-city) echo "-75.21,40.4,-75.05,40.7;-75.05,39.48,-74,41.38;-74,40.17,-73.5,41.55;-73.5,40.58,-71.84,41.31" ;;
	new-england) echo "-74.78,40.96,-69.93,41.65;-73.98,41.65,-69.91,42.55;-73.45,42.55,-70.16,43.65;-73.46,43.65,-68.17,44.3;-73.41,44.3,-66.93,45.05;-71.5,45.05,-67.08,45.35;-70.82,45.35,-67.42,45.85;-70.33,45.85,-67.75,47.46" ;;
	upstate-new-york) echo "-79.78,41.98,-73.28,42.65;-75.44,41.4,-73.89,41.98;-79.09,42.65,-73.22,43.55;-76.47,43.55,-73.23,44.4;-75.86,44.4,-73.27,44.75;-75.43,44.75,-73.31,45.02" ;;
	carolinas) echo "-81.22,32,-80.35,32.4;-81.45,32.4,-79.72,32.75;-81.61,32.75,-79.26,33.05;-81.97,33.05,-79.03,33.45;-82.29,33.45,-78.69,33.75;-82.77,33.75,-77.68,34.25;-83.11,34.25,-77.27,34.5;-83.38,34.5,-76.1,34.95;-84.35,34.95,-75.4,35.65;-83.41,35.65,-75.4,35.85;-82.95,35.85,-75.49,36.2;-82.01,36.2,-75.68,36.6" ;;
	georgia) echo "-82.27,30.3,-81.98,30.55;-84.01,30.55,-81.98,30.65;-85.04,30.65,-81.33,31.05;-85.14,31.05,-81.06,31.65;-85.17,31.65,-80.78,32.15;-85.11,32.15,-81.08,32.6;-85.27,32.6,-81.34,33.15;-85.37,33.15,-81.71,33.65;-85.43,33.65,-82.17,34;-85.55,34,-82.55,34.55;-85.63,34.55,-83.07,35.05" ;;
	florida) echo "-83,24.45,-80.83,24.75;-82.2,24.75,-80.5,24.9;-82.2,24.9,-80.1,25.65;-80.7,25.65,-79.97,27.45;-82.93,27.45,-80.2,28;-82.93,28,-80.45,29;-83.35,29,-80.8,29.35;-83.7,29.35,-81,29.8;-84.35,29.8,-81.19,30.75;-82.07,30.75,-81.4,30.9;-85.5,29.5,-84.35,29.8;-86.05,29.8,-84.35,30.2;-87.6,30.2,-84.35,30.75;-87.66,30.75,-84.85,31.05" ;;
	*) return 1 ;;
	esac
}
florida=""
for area in $(printf '%s' "${RM_COVERAGE_AREAS:-}" | tr ',' ' '); do
	case "$area" in
	dc-baltimore) continue ;;
	southwest-florida) florida=1; continue ;;
	esac
	boxes=$(joined_boxes "$area") || {
		echo "RM_COVERAGE_AREAS names '$area', whose boxes this script does not know; nothing was fetched" >&2
		exit 2
	}
	BBOX="$BBOX;$boxes"
done
[ -z "$florida" ] || BBOX="$BBOX;$FLORIDA_BBOX"

usage() {
	echo "usage: DATA_ROOT=<path> fetch_basemap.sh [--build YYYYMMDD] [--print-stamps]" >&2
	exit 2
}

print_stamps=""
explicit_build=""
while [ $# -gt 0 ]; do
	case "$1" in
		--build)
			[ $# -ge 2 ] || usage
			PROTOMAPS_BUILD="$2"
			explicit_build=1
			shift 2
			;;
		--print-stamps)
			print_stamps=1
			shift
			;;
		*) usage ;;
	esac
done

case "$PROTOMAPS_BUILD" in
	20[0-9][0-9][0-9][0-9][0-9][0-9]) ;;
	*) echo "--build must be a date, YYYYMMDD, not '$PROTOMAPS_BUILD'" >&2; exit 2 ;;
esac

REGION_STAMP="build=$PROTOMAPS_BUILD bbox=$BBOX"
ASSETS_STAMP="commit=$ASSETS_COMMIT sha256=$ASSETS_SHA256"

if [ -n "$print_stamps" ]; then
	printf '.region.source %s\n.assets.source %s\n' "$REGION_STAMP" "$ASSETS_STAMP"
	exit 0
fi

: "${DATA_ROOT:?DATA_ROOT is not set; name the data root, e.g. DATA_ROOT=/srv/routemaker-data}"
case "$DATA_ROOT" in
	/?*) ;;
	*) echo "DATA_ROOT must be an absolute path, not '$DATA_ROOT'" >&2; exit 2 ;;
esac

target="$DATA_ROOT/basemap"
[ -d "$target" ] || {
	echo "$target does not exist; run scripts/prepare_data_root.sh first" >&2
	exit 2
}
[ -w "$target" ] || { echo "cannot write $target; run this as its owner" >&2; exit 2; }

keep="${BASEMAP_KEEP_DIR:-$DATA_ROOT/backups/basemap}"
case "$keep" in
	/?*) ;;
	*) echo "BASEMAP_KEEP_DIR must be an absolute path, not '$keep'" >&2; exit 2 ;;
esac
if [ ! -d "$keep" ] || [ ! -w "$keep" ]; then
	if [ -n "${BASEMAP_KEEP_DIR:-}" ]; then
		echo "cannot write BASEMAP_KEEP_DIR $keep; create it, owned by this user" >&2
		exit 2
	fi
	echo "note: $keep is missing or not writable, so no copy of the region is kept" >&2
	keep=""
fi
# The kept copy's stamp, or nothing when there is no whole copy.
kept_stamp=""
if [ -n "$keep" ] && [ -f "$keep/region.pmtiles" ]; then
	kept_stamp=$(cat "$keep/.region.source" 2>/dev/null || true)
fi

# Inside the target, so every move into place is a rename on one filesystem.
# The Caddyfile serves only region.pmtiles, fonts/ and sprites/, so neither
# this directory nor the stamps are ever reachable from outside. Removed first,
# before the "already current" exit, so a killed run's leftovers never outlive
# the next run.
work="$target/.work"
rm -rf "$work"

current() {
	# $1 stamp file, $2 expected stamp, $3... paths that must exist
	stamp_file="$1"
	expected="$2"
	shift 2
	# A missing stamp reads as empty, which matches no pin.
	[ "$(cat "$target/$stamp_file" 2>/dev/null)" = "$expected" ] || return 1
	for path in "$@"; do
		[ -e "$target/$path" ] || return 1
	done
	return 0
}

# The day `$1` days before today, YYYYMMDD, or nothing where `date` cannot say
# (GNU and busybox date both take -d @<epoch>).
days_ago() {
	date -u -d "@$(( $(date -u +%s) - $1 * 86400 ))" +%Y%m%d 2>/dev/null || true
}
build_url() {
	echo "https://build.protomaps.com/$1.pmtiles"
}
available() {
	curl -fsSI "$(build_url "$1")" >/dev/null 2>&1
}
remind() {
	echo "reminder: $1; bump PROTOMAPS_BUILD in scripts/fetch_basemap.sh to a recent day" >&2
	echo "(docs/OPERATIONS.md, \"The base map\")" >&2
}

cutoff=$(days_ago "$REFRESH_AFTER_DAYS")
if [ -z "$explicit_build" ] && [ -n "$cutoff" ] && [ "$PROTOMAPS_BUILD" -lt "$cutoff" ]; then
	remind "the pinned Protomaps build $PROTOMAPS_BUILD is over $REFRESH_AFTER_DAYS days old"
fi

need_region=1
need_assets=1
current .region.source "$REGION_STAMP" region.pmtiles && need_region=""
current .assets.source "$ASSETS_STAMP" fonts sprites sprites/README.md && need_assets=""

# Our kept copy of exactly this region: installed from there, with no request.
from_keep=""
if [ -n "$need_region" ] && [ -n "$kept_stamp" ] && [ "$kept_stamp" = "$REGION_STAMP" ]; then
	from_keep=1
fi

# A pinned day that build.protomaps.com no longer has. Named with --build it is
# the operator's own choice and fails below as before; the pin itself falls back,
# so a fresh host or a disaster rebuild is not stopped by a stale day: first to
# the installed region, then to our kept copy, then to a recent day.
if [ -n "$need_region" ] && [ -z "$from_keep" ] && [ -z "$explicit_build" ] && ! available "$PROTOMAPS_BUILD"; then
	installed=$(cat "$target/.region.source" 2>/dev/null || true)
	if [ -e "$target/region.pmtiles" ] && [ "${installed##* }" = "bbox=$BBOX" ]; then
		remind "the pinned build $PROTOMAPS_BUILD is gone; keeping the installed region ($installed)"
		REGION_STAMP="$installed"
		need_region=""
	elif [ "${kept_stamp##* }" = "bbox=$BBOX" ]; then
		remind "the pinned build $PROTOMAPS_BUILD is gone; installing the kept copy ($kept_stamp)"
		REGION_STAMP="$kept_stamp"
		from_keep=1
	else
		n=1
		found=""
		while [ "$n" -le "$FALLBACK_DAYS" ]; do
			day=$(days_ago "$n")
			[ -n "$day" ] || break
			if available "$day"; then
				found="$day"
				break
			fi
			n=$((n + 1))
		done
		if [ -n "$found" ]; then
			remind "the pinned build $PROTOMAPS_BUILD is gone; using $found instead"
			PROTOMAPS_BUILD="$found"
			REGION_STAMP="build=$PROTOMAPS_BUILD bbox=$BBOX"
		fi
	fi
fi

# Copy the installed region into the keep directory when the copy there is not
# of it. The stamp goes first and comes back last, so a copy cut short is never
# taken for a whole one. A failed copy is a note, never a failed run: the region
# itself is in place.
keep_copy() {
	[ -n "$keep" ] && [ -f "$target/region.pmtiles" ] || return 0
	installed=$(cat "$target/.region.source" 2>/dev/null || true)
	[ -n "$installed" ] && [ "$installed" != "$kept_stamp" ] || return 0
	rm -f "$keep/.region.source" "$keep/.region.pmtiles.part"
	if cp "$target/region.pmtiles" "$keep/.region.pmtiles.part" &&
		mv "$keep/.region.pmtiles.part" "$keep/region.pmtiles" &&
		printf '%s\n' "$installed" > "$keep/.region.source"; then
		kept_stamp="$installed"
		echo "kept a copy of the region in $keep: $installed"
	else
		rm -f "$keep/.region.pmtiles.part" "$keep/.region.source"
		kept_stamp=""
		echo "note: could not keep a copy of the region in $keep" >&2
	fi
}

if [ -z "$need_region" ] && [ -z "$need_assets" ]; then
	keep_copy
	echo "$target is current: $REGION_STAMP; $ASSETS_STAMP"
	exit 0
fi

mkdir "$work"
trap 'rm -rf "$work"' EXIT
trap 'exit 1' INT TERM HUP

fetch_checked() {
	# $1 url, $2 sha256, $3 output
	curl -fsSL --retry 3 -o "$3" "$1"
	actual=$(sha256sum "$3" | cut -d' ' -f1)
	if [ "$actual" != "$2" ]; then
		echo "checksum mismatch for $1: expected $2, got $actual" >&2
		exit 1
	fi
}

if [ -n "$need_assets" ]; then
	echo "fetching basemaps-assets $ASSETS_COMMIT"
	fetch_checked "$ASSETS_URL" "$ASSETS_SHA256" "$work/assets.tar.gz"
	mkdir "$work/assets"
	top="basemaps-assets-$ASSETS_COMMIT"
	tar -xzf "$work/assets.tar.gz" -C "$work/assets" --strip-components=1 \
		"$top/fonts" "$top/sprites/v4" "$top/README.md"
	mv "$work/assets/README.md" "$work/assets/sprites/README.md"
fi

if [ -n "$from_keep" ]; then
	# Verified with `pmtiles verify` when it was first extracted.
	echo "installing the region from the kept copy in $keep: $REGION_STAMP"
	cp "$keep/region.pmtiles" "$work/region.pmtiles"
elif [ -n "$need_region" ]; then
	case "$(uname -s)-$(uname -m)" in
		Linux-x86_64) ;;
		*) echo "the pinned pmtiles binary is Linux x86_64; this is $(uname -s)-$(uname -m)" >&2; exit 2 ;;
	esac
	echo "fetching go-pmtiles $PMTILES_VERSION"
	fetch_checked "$PMTILES_URL" "$PMTILES_SHA256" "$work/pmtiles.tar.gz"
	tar -xzf "$work/pmtiles.tar.gz" -C "$work" pmtiles
	source_url=$(build_url "$PROTOMAPS_BUILD")
	curl -fsSI "$source_url" >/dev/null || {
		echo "$source_url is not available; build.protomaps.com keeps recent days only," >&2
		echo "so name a newer build with --build YYYYMMDD" >&2
		exit 1
	}
	echo "extracting $BBOX from $source_url"
	case "$BBOX" in
	*\;*)
		# One polygon per box, as GeoJSON.
		printf '%s' "$BBOX" | awk -F';' '{
			printf "{\"type\":\"MultiPolygon\",\"coordinates\":["
			for (i = 1; i <= NF; i++) {
				split($i, b, ",")
				if (i > 1) printf ","
				printf "[[[%s,%s],[%s,%s],[%s,%s],[%s,%s],[%s,%s]]]", b[1], b[2], b[3], b[2], b[3], b[4], b[1], b[4], b[1], b[2]
			}
			printf "]}"
		}' >"$work/region.geojson"
		"$work/pmtiles" extract "$source_url" "$work/region.pmtiles" --region="$work/region.geojson"
		;;
	*)
		"$work/pmtiles" extract "$source_url" "$work/region.pmtiles" --bbox="$BBOX"
		;;
	esac
	"$work/pmtiles" verify "$work/region.pmtiles"
fi

# Everything is downloaded, checked and unpacked; only renames from here.
if [ -n "$need_assets" ]; then
	chmod -R a+rX "$work/assets"
	for part in fonts sprites; do
		[ -e "$target/$part" ] && mv "$target/$part" "$work/old-$part"
		mv "$work/assets/$part" "$target/$part"
	done
	printf '%s\n' "$ASSETS_STAMP" > "$target/.assets.source"
fi
if [ -n "$need_region" ]; then
	chmod a+r "$work/region.pmtiles"
	mv "$work/region.pmtiles" "$target/region.pmtiles"
	printf '%s\n' "$REGION_STAMP" > "$target/.region.source"
fi
chmod a+r "$target"/.region.source "$target"/.assets.source 2>/dev/null || true
keep_copy

echo "basemap in $target: $REGION_STAMP; $ASSETS_STAMP"
