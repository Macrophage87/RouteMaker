#!/usr/bin/env bash
# The Calm routes simulation (scripts/analysis/calm_routes) on the map the box built: 100,000
# made-up trips from homes to jobs, how many have a calm way, and which busy stretches and
# crossings break the most. docs/OPERATIONS.md, "The Calm routes simulation".
# Run by scripts/cloud/box-test.sh, which says what it is given (its top comment).
#
#   calm-routes.sh BUILD_DIR DATA_ROOT OUT_DIR --area FIPS[,FIPS...] [--buffer-mi 4]
#                  [--trips 100000] [--compare] [--lodes-year 2022]
#
#   --area        the counties, by five-digit FIPS code (51510 is Alexandria)
#   --buffer-mi   homes and jobs this far around them count as trip ends too
#   --trips       how many trips to draw
#   --compare     also run the map this one replaced (SIM_OLD_SCHEMA), and set the two side by side
#   --lodes-year  the year of the Census jobs files; 2022 is the year of the studies so far
#
# Leaves SUMMARY.md, ranked.csv, ranked.geojson, map.png, detours.csv, detours/ and logs/, and the
# old map's under old-map/. The database is only read, in read-only transactions, clipped to the
# area and sent to a file row by row. Street names come from DATA_ROOT/extracts/source.osm.pbf. The
# Census files are downloaded once into <runs>/.census-sims, with their checksums; block files the
# rebuild already has (<runs>/.census) are taken from there. The jobs files are of another year
# than the rebuild's, and it has no county outlines, so those are always this script's own.
#
# The libraries are in an image of their own, built here the first time (docker/
# calm-routes.Dockerfile). It runs with no network and no key, under SIM_MEM_MIB and SIM_CPUS.
#
# Exits 0 when it is all done, 1 when a step failed (SUMMARY.md says which), 2 when a check did.
# Environment: SIM_SCHEMA [live], SIM_OLD_SCHEMA, SIM_RUN, SIM_CPUS, SIM_MEM_MIB; for tests,
# CLOUD_DOCKER [docker], CLOUD_CURL [curl], CLOUD_DF [df], CLOUD_RUNS [~/cloud-runs].
set -Eeuo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../../.." && pwd)
# shellcheck source=scripts/lib/script-format.sh
. "$repo/scripts/lib/script-format.sh"
usage="usage: calm-routes.sh BUILD_DIR DATA_ROOT OUT_DIR --area FIPS[,FIPS...] [--buffer-mi 4] [--trips 100000] [--compare] [--lodes-year 2022]"
[ $# -ge 3 ] || { echo "$usage" >&2; exit 2; }
build_dir=$1 data_root=$2 out=$3
shift 3

DOCKER=${CLOUD_DOCKER:-docker}
CURL=${CLOUD_CURL:-curl}
DF=${CLOUD_DF:-df}
runs=${CLOUD_RUNS:-$HOME/cloud-runs}
schema=${SIM_SCHEMA:-live} old_schema=${SIM_OLD_SCHEMA:-}
cpus=${SIM_CPUS:-2} mem=${SIM_MEM_MIB:-8192}
census="$runs/.census-sims" rebuild_census="$runs/.census"
extract="$data_root/extracts/source.osm.pbf"
container="rm-calm-routes-$$"
work="" summary_done=0

note() { echo "calm-routes: $(date -u +%H:%M:%SZ) $*"; }
# Its reason is also the summary, which is all that anyone may read.
die() {
	sf_fail_open
	echo "calm-routes: $*" >&2
	if [ "$summary_done" = 0 ] && mkdir -p "$out" 2>/dev/null; then
		printf '# Calm routes: it did not run\n\n%s\n' "$*" >"$out/SUMMARY.md" || true
	fi
	exit "${die_rc:-1}"
}
finish() {
	local rc=$?
	trap - EXIT
	timeout -k 5 60 "$DOCKER" rm -f "$container" >/dev/null 2>&1 || true
	[ -z "$work" ] || rm -rf "$work"
	sf_finish "$rc"
	exit "$rc"
}
trap finish EXIT
trap 'exit 143' TERM INT

sf_begin calm-routes 8
die_rc=2

# --- the checks --------------------------------------------------------------------------
sf_test "the arguments"
area="" buffer=4 trips=100000 compare=0 year=2022
while [ $# -gt 0 ]; do
	case "$1" in
		--area) area=${2:-}; shift; [ $# -eq 0 ] || shift ;;
		--buffer-mi) buffer=${2:-}; shift; [ $# -eq 0 ] || shift ;;
		--trips) trips=${2:-}; shift; [ $# -eq 0 ] || shift ;;
		--lodes-year) year=${2:-}; shift; [ $# -eq 0 ] || shift ;;
		--compare) compare=1; shift ;;
		*) die "unknown argument $1. $usage" ;;
	esac
done
[[ "$area" =~ ^[0-9]{5}(,[0-9]{5})*$ ]] || die "--area takes five-digit county FIPS codes, comma-separated, as 51510 for Alexandria"
[[ "$buffer" =~ ^[0-9]{1,2}(\.[0-9]+)?$ ]] || die "--buffer-mi takes a number of miles from 0 to 99"
[[ "$trips" =~ ^[1-9][0-9]{3,6}$ ]] || die "--trips takes a number from 1000 to 9999999"
[[ "$year" =~ ^20[0-9][0-9]$ ]] || die "--lodes-year takes a year"
[[ "$cpus" =~ ^[1-9][0-9]*$ && "$mem" =~ ^[1-9][0-9]*$ ]] || die "SIM_CPUS and SIM_MEM_MIB must be whole numbers"
[[ "$schema" =~ ^[a-z_][a-z0-9_]*$ && "$old_schema" =~ ^([a-z_][a-z0-9_]*)?$ ]] || die "SIM_SCHEMA or SIM_OLD_SCHEMA is not a schema's name"
sf_pass

mkdir -p "$out/logs" "$census"
out=$(cd "$out" && pwd)
# Beside the runs and not in OUT_DIR, all of which is sent on.
work=$(mktemp -d "$runs/.calm-routes.XXXXXX")
mkdir -p "$work/area" "$work/new" "$work/old"

sf_test "8 GB of disk and 4 GB of memory are free for it"
free=$("$DF" -Pk "$work" | awk 'NR == 2 { print int($4 / 1048576) }')
[ "${free:-0}" -ge 8 ] || die "only ${free:-0} GB of disk is free at $runs; it needs 8"
[ "$mem" -ge 4096 ] || die "only $mem MiB of memory is free for it; it needs 4096"
sf_pass

# The database's own container knows its user and its name: no file with a password is read.
# shellcheck disable=SC2016 # the container's shell expands these
psql_() {
	(cd "$build_dir" && exec "$DOCKER" compose exec -T -e PGOPTIONS="-c default_transaction_read_only=on" postgis \
		sh -c 'exec psql -X -q -At -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$1"' sh "$1") </dev/null
}
columns_of() {
	psql_ "SELECT string_agg(column_name, ',') FROM information_schema.columns WHERE table_schema = '$1' AND table_name = '$2'"
}
sf_test "the map's database answers and holds the map ($schema)"
columns=$(columns_of "$schema" segment) || die "the map's database does not answer (docker compose, service postgis)"
[ -n "$columns" ] || die "the database has no table $schema.segment"
sf_pass
sf_test "it holds the crossing ratings"
[ -n "$(columns_of public core_junctionrater)" ] || die "the database has no table core_junctionrater, the crossing ratings"
sf_pass
sf_test "it holds the map this one replaced (--compare)"
old_columns=""
if [ "$compare" = 0 ]; then
	sf_skip "one map alone"
else
	[ -n "$old_schema" ] || die "--compare needs the map this one replaced, and the box has none (SIM_OLD_SCHEMA is empty)"
	old_columns=$(columns_of "$old_schema" segment) || die "the map's database does not answer"
	[ -n "$old_columns" ] || die "the database has no table $old_schema.segment"
	sf_pass
fi
sf_test "the map's OpenStreetMap extract is on the box"
[ -s "$extract" ] || die "no extract at $extract"
sf_pass

sf_test "its libraries' image is built"
# Named by what it is made from, so a changed pin builds a new one.
stamp=$(cat "$repo/docker/calm-routes.Dockerfile" "$repo/docker/requirements-calm-routes.txt" | sha256sum | cut -c1-12)
image="routemaker-calm-routes:$stamp"
if ! "$DOCKER" image inspect "$image" >/dev/null 2>&1; then
	"$DOCKER" build -t "$image" -f "$repo/docker/calm-routes.Dockerfile" "$repo" >"$out/logs/image.log" 2>&1 ||
		die "the image did not build; the end of logs/image.log says why: $(tail -n 2 "$out/logs/image.log" | tr '\n' ' ')"
fi
sf_pass

# --- the Census files --------------------------------------------------------------------
sum_line() { awk -v n="$2" '$2 == n || $2 == "*" n { line = $0 } END { if (line != "") print line }' "$1/SHA256SUMS" 2>/dev/null; }
have() { # DIR NAME: it is there and still what was downloaded
	local line
	[ -s "$1/$2" ] && line=$(sum_line "$1" "$2") && [ -n "$line" ] &&
		(cd "$1" && echo "$line" | sha256sum --quiet -c - >/dev/null 2>&1)
}
keep() { # NAME: NAME.part is whole; it and its checksum are kept
	mv "$census/$1.part" "$census/$1"
	{ awk -v n="$1" '$2 != n && $2 != "*" n' "$census/SHA256SUMS" 2>/dev/null || true
		(cd "$census" && sha256sum "$1"); } >"$census/SHA256SUMS.part"
	mv "$census/SHA256SUMS.part" "$census/SHA256SUMS"
}
get() {
	"$CURL" -fsSL --retry 5 --retry-all-errors --connect-timeout 30 --speed-limit 50000 --speed-time 120 -o "$1" "$2"
}
fetch() { # KIND URL
	local kind=$1 url=$2 name=${2##*/} want got
	if have "$census" "$name"; then note "$name: kept from an earlier run"; return 0; fi
	if [ "$kind" = blocks ] && have "$rebuild_census" "$name"; then
		note "$name: the rebuild's copy"
		cp "$rebuild_census/$name" "$census/$name.part" && keep "$name"
		return
	fi
	note "$name: downloading"
	get "$census/$name.part" "$url" || { rm -f "$census/$name.part"; return 1; }
	if [ "$kind" = jobs ]; then
		# The Census Bureau's own checksum, which is of the file unpacked.
		get "$census/$name.sum" "${url%.gz}.sha256sum" || { rm -f "$census/$name.part" "$census/$name.sum"; return 1; }
		want=$(awk 'NR == 1 { print $1 }' "$census/$name.sum")
		rm -f "$census/$name.sum"
		got=$(gzip -dc "$census/$name.part" 2>/dev/null | sha256sum | cut -d' ' -f1) || got=""
		if [ -z "$want" ] || [ "$want" != "$got" ]; then
			rm -f "$census/$name.part"
			note "$name: it fails the Census Bureau's checksum"
			return 1
		fi
	elif ! python3 -I -c 'import sys, zipfile; sys.exit(zipfile.ZipFile(sys.argv[1]).testzip() is not None)' "$census/$name.part" 2>/dev/null; then
		rm -f "$census/$name.part"
		note "$name: the download is not whole"
		return 1
	fi
	keep "$name"
}
# In the image: our code and the Census files to read, the work folder and OUT_DIR to write.
in_image() { # LOG [DOCKER-RUN-OPTION...] -- SCRIPT [ARG...]
	local log=$1 more=()
	shift
	while [ "$1" != -- ]; do more+=("$1"); shift; done
	shift
	"$DOCKER" run --rm --init --name "$container" --network none --cap-drop ALL --security-opt no-new-privileges \
		--user "$(id -u):$(id -g)" --cpus "$cpus" --memory "${mem}m" --memory-swap "${mem}m" -e HOME=/tmp \
		-v "$repo/scripts/analysis:/code/scripts/analysis:ro" -v "$repo/src:/code/src:ro" \
		-v "$census:/census:ro" -v "$work:/work" -v "$out:/out" ${more[@]+"${more[@]}"} \
		"$image" python -I "/code/scripts/analysis/calm_routes/$1" "${@:2}" </dev/null >"$log" 2>&1
}
outlines=https://www2.census.gov/geo/tiger/TIGER2020/COUNTY/tl_2020_us_county.zip
sf_test "the counties are known ($area)"
fetch outlines "$outlines" || die "could not download the Census county outlines ($outlines)"
in_image "$work/area.log" -- area.py "/census/${outlines##*/}" /work/area --area "$area" --buffer-mi "$buffer" --lodes-year "$year" ||
	die "$(tail -n 1 "$work/area.log")"
sf_pass
die_rc=1

while read -r kind url; do
	[ -n "$url" ] || continue
	fetch "$kind" "$url" || die "could not download $url. Try again later; what was fetched is kept"
done <"$work/area.log"
cp "$census/SHA256SUMS" "$out/logs/census-SHA256SUMS"

# --- the map -----------------------------------------------------------------------------
sql() { python3 -I "$repo/scripts/analysis/calm_routes/sql.py" "$@"; }
read_map() { # SCHEMA COLUMNS DIR
	local query
	note "reading the roads of $1"
	query=$(sql roads "$work/area/meta.json" "$1" "$2") || die "could not write the query for $1"
	psql_ "$query" >"$3/roads.csv" || die "could not read the roads of $1"
	[ "$(head -n 2 "$3/roads.csv" | wc -l)" = 2 ] || die "$1 has no road near $area: the map does not cover it"
}
read_map "$schema" "$columns" "$work/new"
query=$(sql junctions "$work/area/meta.json") || die "could not write the query for the crossing ratings"
psql_ "$query" >"$work/new/junctions.csv" || die "could not read the crossing ratings"
maps=(/work/new)
if [ "$compare" = 1 ]; then
	read_map "$old_schema" "$old_columns" "$work/old"
	cp "$work/new/junctions.csv" "$work/old/junctions.csv"
	maps+=(/work/old)
fi

# --- the simulation ----------------------------------------------------------------------
note "simulating $trips trips on ${#maps[@]} map(s), $cpus cores, $mem MiB; each step's output is in logs/"
rc=0
in_image "$out/logs/run.log" -v "$extract:/extract.osm.pbf:ro" -- run.py /work/area /census /out "${maps[@]}" \
	--extract /extract.osm.pbf --trips "$trips" --cpus "$cpus" --mem-mib "$mem" --run "${SIM_RUN:-}" || rc=$?
cat "$out/logs/run.log"
[ ! -s "$out/SUMMARY.md" ] || summary_done=1
[ "$rc" = 0 ] || die "a step failed (exit $rc); SUMMARY.md and logs/ say which"
note "done: $out/SUMMARY.md"
