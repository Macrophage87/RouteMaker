#!/usr/bin/env bash
# Sends what a cloud rebuild needs from the LOCAL live stack to S3. Run at home.
# Pairs with scripts/cloud/box-rebuild.sh on the box and scripts/cloud/import-result.sh
# back here (docs/OPERATIONS.md, "Rebuilding on the cloud box").
#
#   scripts/cloud/send-inputs.sh [options] RUN_URL
#
#   RUN_URL   s3://<bucket>/rebuild-checkpoints/transfer/<run>, the run's folder. The last
#             part names the run (lowercase letters, digits, hyphens), e.g. cloud-20261011.
#             The bucket name is given here, at run time, and is written nowhere in the
#             repository.
#
# What goes to RUN_URL/in/:
#   db.tar                  a dump made for this run by scripts/beta/ship-data.sh (its db part
#                           only, --no-transfer): the same tables left out and the same person
#                           columns blanked as the beta's data, and the same refusal of a dump
#                           that carries them. No accounts, Homes, saved or shared routes, audit
#                           log or sessions leave home; the approved overrides (the road panel's
#                           stress edits among them) do, so they are all in the box's map.
#   reference.tar           DATA_ROOT/reference, or --reference-dir (crossings, urban areas,
#                           traffic counts)
#   elevation.tar           DATA_ROOT/elevation (saves the box the 3DEP download)
#   extracts.tar            DATA_ROOT/extracts (the box applies the same six-day rule to it)
#   MANIFEST.txt            run, commit, backup=db.tar, read_at=<the UTC time the dump began>,
#                           areas=<this send's areas: --areas, or RM_COVERAGE_AREAS> and ratings=<the home
#                           ratings' fingerprint, for import-result.sh --approve-beta>
#   SHA256SUMS              one line per file, sent LAST: a folder without it is unfinished,
#                           and box-rebuild.sh refuses it
# Each file is kept with its sha256 (S3 metadata) and checked after it is sent. A big one goes
# in 16 MiB parts, each tried again with a growing wait when the network drops. Running the
# same command again (after a drop or a PC restart) carries on: a stage that still matches
# its SHA256SUMS is kept (no new dump, so read_at and ratings stay the first dump's), files
# already in S3 with the same sha256 are skipped, and a part-sent file goes on from its
# last part (the upload's state is in <stage>/.uploads/).
#
# READ-ONLY on the live stack: it reads DATA_ROOT, the checkout's git state and (through
# ship-data.sh, with pg_dump and SELECTs) the database, which must be running, and writes
# only under --stage (default ~/cloud-runs/<run>/in), which it refuses to place inside
# DATA_ROOT or the checkout. The tars are made with sudo because DATA_ROOT's directories
# belong to the containers' uid (10001); --numeric-owner keeps that owner for the box.
#
# Options:
#   --live-dir DIR   the live stack's checkout: .env and the commit [this repository]
#   --areas LIST     the areas to build, comma-separated (e.g.
#                    dc-baltimore,virginia,virginia-rest) [RM_COVERAGE_AREAS in .env]: for a
#                    trial build of areas the live map does not serve yet, without editing the
#                    live .env. dc-baltimore first; each a known area (southwest-florida, or a
#                    src/config/areas/<name>.json in the checkout). Give the same list again to
#                    carry a stopped send on; a stage dumped for other areas, or an OLD run
#                    restamped for them, is refused, as with .env
#   --stage DIR      where the files are assembled [~/cloud-runs/<run>/in]
#   --profile NAME   the AWS CLI profile (`aws login --remote --profile NAME` first)
#   --reference-dir DIR
#                    the reference folder to send [DATA_ROOT/reference]. Refused when it lacks
#                    a traffic-count source the live map has (every agency in the live segment
#                    table's volume_source must be in its volume.json or roadway.json; not
#                    checked where there is no live table yet), or when a file of
#                    DATA_ROOT/reference, which the live build read, is missing from it or
#                    differs (by checksum, every file below it): the v0.7.0 staging run was
#                    sent a stale folder with no MDOT SHA counts and lost 5,954 segments'
#                    counts
#   --allow-dirty    send even though the checkout has uncommitted changes to tracked
#                    files (the box builds the commit, not those changes)
#   --no-transfer    assemble and checksum the stage, send nothing
#   --restamp OLD    no dump and no upload: copy run OLD's inputs (OLD is its name, beside
#                    RUN_URL, or its own RUN_URL) inside S3 to RUN_URL/in/, with MANIFEST.txt's
#                    run= and commit= lines made this run's and this checkout's (the rest kept,
#                    read_at among them, plus restamped_from=OLD) and SHA256SUMS made again,
#                    last. For building a new commit from an old dump without the hours of
#                    upload. Refused, so the dump is sent again, when anything that shapes the
#                    dump or the database it restores into differs between OLD's commit and
#                    this one: any file under a migrations/ folder, scripts/beta/ship-data.sh
#                    or scripts/cloud/ratings-fingerprint.sql (stricter than needed: a
#                    migration that leaves the dumped tables alone is refused too). Also
#                    refused when OLD's areas are not this send's (--areas, or RM_COVERAGE_AREAS), or RUN_URL has inputs
#                    other than these. Running it again carries it on.
#   --reference-tar URL --reference-sha256 SUM
#                    with --restamp: this reference.tar in S3, whose sha256 is SUM, in place of
#                    OLD's (its top folder is reference/, as this script packs it). With it
#                    --areas may name other areas than OLD's: the dump holds ratings, whatever
#                    the areas, and the box downloads their roads. Nothing here compares its
#                    traffic counts with the live map's, as a send does: check them first
#   -h, --help
# Environment (for tests): CLOUD_AWS [aws], CLOUD_SUDO [sudo], CLOUD_GIT [git],
# CLOUD_DOCKER [docker], CLOUD_SHIP_DATA [scripts/beta/ship-data.sh beside this script],
# CLOUD_SEND_TRIES [8], CLOUD_SEND_BACKOFF_S [30], CLOUD_SEND_BACKOFF_MAX_S [300],
# CLOUD_SEND_PART_BYTES [16777216; 5 MiB at least, unless CLOUD_TEST_SMALL_PARTS=1 (tests only)].
set -Eeuo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=scripts/lib/script-format.sh
. "$here/../lib/script-format.sh"
die() { sf_fail_open; echo "send-inputs: $*" >&2; exit 2; }
note() { echo "send-inputs: $*"; }
live_dir=$(cd "$here/../.." && pwd)
stage="" profile="" allow_dirty=0 transfer=1 url="" reference_dir="" old="" areas_given="" ref_tar="" ref_sum=""
while [ $# -gt 0 ]; do
	case "$1" in
		--live-dir) [ $# -ge 2 ] || die "$1 needs a value"; live_dir=$2; shift 2 ;;
		--areas) [ $# -ge 2 ] || die "$1 needs a value"; areas_given=$2; shift 2 ;;
		--stage) [ $# -ge 2 ] || die "$1 needs a value"; stage=$2; shift 2 ;;
		--profile) [ $# -ge 2 ] || die "$1 needs a value"; profile=$2; shift 2 ;;
		--reference-dir) [ $# -ge 2 ] || die "$1 needs a value"; reference_dir=$2; shift 2 ;;
		--allow-dirty) allow_dirty=1; shift ;;
		--restamp) [ $# -ge 2 ] || die "$1 needs the old run (its name or RUN_URL)"; old=$2; shift 2 ;;
		--reference-tar) [ $# -ge 2 ] || die "$1 needs a value"; ref_tar=$2; shift 2 ;;
		--reference-sha256) [ $# -ge 2 ] || die "$1 needs a value"; ref_sum=$2; shift 2 ;;
		--no-transfer) transfer=0; shift ;;
		-h | --help) sed -n '2,/^set -E/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
		-*) die "unknown option $1" ;;
		*) [ -z "$url" ] || die "one RUN_URL only"; url=$1; shift ;;
	esac
done
if [ -n "$ref_tar$ref_sum" ]; then
	[ -n "$old" ] || die "--reference-tar goes with --restamp; a send takes --reference-dir"
	[[ "$ref_tar" =~ ^s3://[a-z0-9.-]+/[A-Za-z0-9._/-]+\.tar$ ]] && [[ "$ref_sum" =~ ^[0-9a-f]{64}$ ]] ||
		die "--reference-tar takes s3://<bucket>/.../<file>.tar, and --reference-sha256 its sha256"
fi
[ -n "$url" ] || die "usage: send-inputs.sh [options] s3://<bucket>/rebuild-checkpoints/transfer/<run>"
url=${url%/}
case "$url" in s3://?*/?*) ;; *) die "RUN_URL must be s3://<bucket>/.../<run>, not $url" ;; esac
run=${url##*/}
[[ "$run" =~ ^[a-z0-9][a-z0-9-]{0,62}$ ]] || die "the run name '$run' must be lowercase letters, digits and hyphens"

AWS=${CLOUD_AWS:-aws}
SUDO=${CLOUD_SUDO-sudo}
GIT=${CLOUD_GIT:-git}
DOCKER=${CLOUD_DOCKER:-docker}
aws_() { if [ -n "$profile" ]; then "$AWS" --profile "$profile" "$@"; else "$AWS" "$@"; fi; }
# One send per run at a time: two would share the stage, its part files and the bucket's copy.
mkdir -p "$HOME/cloud-runs/$run"
exec 9>"$HOME/cloud-runs/$run/.send-inputs.lock"
flock -n 9 || die "another send-inputs.sh is sending run $run; let it end first"

live_dir=$(cd "$live_dir" && pwd) || die "no such directory: $live_dir"
env_file="$live_dir/.env"
[ -r "$env_file" ] || die "no .env in $live_dir: --live-dir names the checkout the live stack runs from"
# One name out of .env with sed, never by sourcing it (docs/DEPLOYMENT.md, ".env is
# compose's input, not the shell's").
data_root=$(sed -n 's/^DATA_ROOT=//p' "$env_file" | tail -n1)
data_root=${data_root%\"}; data_root=${data_root#\"}
case "$data_root" in /?*) ;; *) die "DATA_ROOT in $env_file is not an absolute path" ;; esac
# The box builds with the defaults for these; a deployment that changed them would get a
# different map back. Only whether each is set is read, never its value.
for key in COVERAGE_POLYGON ROUTEMAKER_LIVE_SCHEMA ROUTEMAKER_STAGING_SCHEMA; do
	set_to=$(sed -n "s/^$key=//p" "$env_file" | tail -n1 | tr -d "\"'")
	[ -z "$set_to" ] ||
		die "$key is set in $env_file; the cloud box builds with its default, so its map would differ. Build here instead"
done
# The map's areas (config.settings.COVERAGE_AREAS) go to the box in MANIFEST.txt, so it
# builds the areas this deployment serves; unset is the home area alone.
# --areas names them instead, for a trial of areas the live map does not serve yet.
if [ -n "$areas_given" ]; then
	areas=$areas_given
	case "$areas" in *[!a-z,-]* | ,* | *, | *,,*) die "--areas is not a comma-separated list of area names: $areas" ;; esac
	[ "${areas%%,*}" = dc-baltimore ] || die "--areas must start with dc-baltimore, the home area: $areas"
	for name in ${areas//,/ }; do
		[ "$name" = dc-baltimore ] || [ "$name" = southwest-florida ] || [ -f "$live_dir/src/config/areas/$name.json" ] ||
			die "--areas names $name, which is not southwest-florida and has no src/config/areas/$name.json in $live_dir"
	done
else
	areas=$(sed -n 's/^RM_COVERAGE_AREAS=//p' "$env_file" | tail -n1 | tr -d "\"'")
	areas=${areas:-dc-baltimore}
	case "$areas" in *[!a-z,-]*) die "RM_COVERAGE_AREAS in $env_file is not a list of area names" ;; esac
fi
[ -d "$data_root" ] || die "DATA_ROOT $data_root does not exist"

# --- sending: every S3 call is tried again; used by the send and by --restamp ----------
# Sturdy against a dropped network and a PC restart (2026-12-22: the Wi-Fi dropped part way,
# twice, and the PC restarted). The old checksums go first, so a folder whose upload stops
# part way has no SHA256SUMS and the box refuses it. Then each file: skipped when the bucket
# holds it with this size and sha256; a small one sent whole; a big one as a multipart upload
# of PART_BYTES parts, each with its SHA-256 (S3 checks it on arrival) and recorded in
# <stage>/.uploads/<file> once S3 has it, so a re-run sends only the parts not recorded.
# Every call is tried $TRIES times, waiting $BACKOFF_S s, then twice as long each time (to
# $BACKOFF_MAX_S s; our default, unmeasured). SHA256SUMS last. An upload of ours that no
# longer fits its file is aborted; one S3 no longer has (the bucket's lifecycle rule ends
# unfinished uploads, docs/OPERATIONS.md "The launcher") is begun again.
TRIES=${CLOUD_SEND_TRIES:-8}
BACKOFF_S=${CLOUD_SEND_BACKOFF_S:-30}
BACKOFF_MAX_S=${CLOUD_SEND_BACKOFF_MAX_S:-300}
PART_BYTES=${CLOUD_SEND_PART_BYTES:-16777216}
[[ "$PART_BYTES" =~ ^[1-9][0-9]*$ ]] || die "CLOUD_SEND_PART_BYTES must be a whole number"
# S3 takes smaller parts one by one and refuses them all at the end (5 MiB at least, but the last).
[ "$PART_BYTES" -ge 5242880 ] || [ "${CLOUD_TEST_SMALL_PARTS:-0}" = 1 ] ||
	die "CLOUD_SEND_PART_BYTES must be 5 MiB (5242880) or more: S3 refuses smaller parts when the upload completes"
bucket=${url#s3://}; bucket=${bucket%%/*}
key=${url#s3://"$bucket"/}/in
there() { # name size sha256: the bucket holds this very file (asked again while S3 gives no answer)
	local got rc try=1 wait=$BACKOFF_S
	while :; do
		rc=0
		got=$(aws_ s3api head-object --bucket "$bucket" --key "$key/$1" \
			--query '[ContentLength,Metadata.sha256]' --output text 2>/dev/null) || rc=$?
		[ "$rc" = 255 ] && [ "$try" -lt "$TRIES" ] || break
		note "checking $1: no answer from S3 (try $try of $TRIES); trying again in ${wait}s"
		sleep "$wait"
		try=$((try + 1)) wait=$((wait * 2))
		[ "$wait" -le "$BACKOFF_MAX_S" ] || wait=$BACKOFF_MAX_S
	done
	[ "$rc" = 0 ] && [ "$got" = "$2	$3" ]
}
retried() { # what command...: up to $TRIES tries
	local what=$1 try=1 wait=$BACKOFF_S
	shift
	until "$@"; do
		[ "$try" -lt "$TRIES" ] || return 1
		note "$what: try $try of $TRIES failed; trying again in ${wait}s"
		sleep "$wait"
		try=$((try + 1)) wait=$((wait * 2))
		[ "$wait" -le "$BACKOFF_MAX_S" ] || wait=$BACKOFF_MAX_S
	done
}
put() { # name size sha256
	aws_ s3 cp "$stage/$1" "$url/in/$1" --only-show-errors --checksum-algorithm SHA256 \
		--metadata "sha256=$3" && there "$1" "$2" "$3"
}
b64sha() { printf '%b' "$(sha256sum "$1" | cut -c1-64 | sed 's/../\\x&/g')" | base64; }
s3api_() { # s3api call...: its answer on stdout; 3 when S3 has no such upload
	local rc=0
	aws_ s3api "$@" 2>"$uploads/err" || rc=$?
	[ "$rc" = 0 ] && return 0
	cat "$uploads/err" >&2
	! grep -q NoSuchUpload "$uploads/err" || return 3
	return "$rc"
}
gone=0 # S3 no longer has the upload (its lifecycle rule ended it, or a finish went through)
begin() { # name size sha256
	id=$(aws_ s3api create-multipart-upload --bucket "$bucket" --key "$key/$1" \
		--checksum-algorithm SHA256 --metadata "sha256=$3" --query UploadId --output text) &&
		[ -n "$id" ] && [ "$id" != None ]
}
part_put() { # name id n file sha
	local etag rc=0
	etag=$(s3api_ upload-part --bucket "$bucket" --key "$key/$1" --upload-id "$2" --part-number "$3" \
		--body "$4" --checksum-sha256 "$5" --query ETag --output text) || rc=$?
	[ "$rc" != 3 ] || { gone=1; return 0; }
	[ "$rc" = 0 ] && [ -n "$etag" ] || return 1
	echo "part $3 $etag $5" >>"$uploads/$1"
}
refused=0 # S3 refused the finish (a part it holds is not the one recorded): begin again
finish() { # name id
	local rc=0
	s3api_ complete-multipart-upload --bucket "$bucket" --key "$key/$1" --upload-id "$2" \
		--multipart-upload "file://$uploads/$1.json" >/dev/null || rc=$?
	[ "$rc" != 3 ] || gone=1
	! grep -qE 'InvalidPart|BadDigest|EntityTooSmall' "$uploads/err" || refused=1
	[ "$rc" = 0 ] || [ "$gone" = 1 ] || [ "$refused" = 1 ]
}
abort() { # name id: ours, so ours to end; the state goes either way
	aws_ s3api abort-multipart-upload --bucket "$bucket" --key "$key/$1" --upload-id "$2" ||
		note "$1: could not abort its upload; the bucket's lifecycle rule ends it"
	rm -f "$uploads/$1"
}
sent_parts() { # whole records only (a power cut can leave half a line)
	awk '$1 == "part" && NF == 4 && $2 ~ /^[0-9]+$/ && $3 ~ /^".+"$/ && length($4) == 44 && $4 ~ /^[A-Za-z0-9+\/]+=$/' "$1" |
		sort -k2,2n -u
}
mpu() { # name size sha256: a multipart upload, carried on from $uploads/<name>
	local name=$1 size=$2 sum=$3 st=$uploads/$1 part=$PART_BYTES id="" new=0 n count
	local -A had=()
	while [ $(((size + part - 1) / part)) -gt 10000 ]; do part=$((part * 2)); done # S3's limit
	count=$(((size + part - 1) / part))
	if [ -s "$st" ]; then
		id=$(sed -n 's/^id=//p' "$st")
		if [ "$(sed -n 's/^file=//p' "$st")" != "$size $sum $part" ]; then
			note "$name: aborting the upload begun for an older copy of it"
			abort "$name" "$id"
			id=""
		else
			note "$name: carrying on its upload ($(sent_parts "$st" | wc -l) of $count parts sent before)"
		fi
	fi
	if [ -z "$id" ]; then
		retried "beginning $name" begin "$name" "$size" "$sum" || return 1
		printf 'id=%s\nfile=%s %s %s\n' "$id" "$size" "$sum" "$part" >"$st"
		new=1
	fi
	gone=0
	while read -r _ n _; do had[$n]=1; done < <(sent_parts "$st")
	for ((n = 1; n <= count && gone == 0; n++)); do
		[ -z "${had[$n]:-}" ] || continue
		dd if="$stage/$name" of="$uploads/part" bs=1M iflag=skip_bytes,count_bytes \
			skip=$(((n - 1) * part)) count="$part" status=none || return 1
		retried "sending $name part $n of $count" part_put "$name" "$id" "$n" "$uploads/part" \
			"$(b64sha "$uploads/part")" || return 1
	done
	rm -f "$uploads/part"
	if [ "$gone" = 0 ]; then
		[ "$(sent_parts "$st" | wc -l)" = "$count" ] || { note "$name: $st does not list every part"; return 1; }
		sent_parts "$st" | awk '{gsub(/"/, "\\\"", $3)
			printf "%s{\"PartNumber\":%s,\"ETag\":\"%s\",\"ChecksumSHA256\":\"%s\"}", (NR > 1 ? "," : "{\"Parts\":["), $2, $3, $4}
			END {print "]}"}' >"$uploads/$name.json"
		retried "finishing $name" finish "$name" "$id" || return 1
		if [ "$refused" = 1 ]; then
			abort "$name" "$id"
			note "$name: S3 refused its parts; run again to send it from the start"
			return 1
		fi
	fi
	if there "$name" "$size" "$sum"; then rm -f "$st" "$uploads/$name.json"; return 0; fi
	[ "$gone" = 1 ] && [ "$new" = 0 ] || return 1
	note "$name: S3 no longer has its upload; beginning again"
	rm -f "$st"
	mpu "$@"
}
sum_of() { # name: its sha256, from SHA256SUMS (SHA256SUMS's own, worked out)
	local sum
	sum=$(awk -v n="$1" '$2 == n {print $1}' "$stage/SHA256SUMS")
	[ -n "$sum" ] || sum=$(sha256sum <"$stage/$1" | cut -d' ' -f1)
	echo "$sum"
}
send_one() { # name
	local size sum
	size=$(stat -c %s "$stage/$1")
	sum=$(sum_of "$1")
	if there "$1" "$size" "$sum"; then
		rm -f "$uploads/$1"
		note "$1: already sent, skipped"
		return 0
	fi
	if [ "$size" -gt "$PART_BYTES" ]; then
		mpu "$1" "$size" "$sum" && there "$1" "$size" "$sum" ||
			die "$1 did not arrive. Run the same command again to carry on from where it stopped"
	else
		retried "sending $1" put "$1" "$size" "$sum" ||
			die "$1 did not arrive after $TRIES tries. Run the same command again to carry on"
	fi
}
# safe.directory: run with sudo, or as another user than the checkout's owner, git refuses
# the checkout as "dubious ownership" without it.
git_() { "$GIT" -c safe.directory="$live_dir" -C "$live_dir" "$@"; }
check_commit() { # sets commit: this checkout's, clean and on GitHub
	commit=$(git_ rev-parse HEAD) || die "$live_dir is not a git checkout"
	if [ -n "$(git_ status --porcelain --untracked-files=no)" ]; then
		[ "$allow_dirty" = 1 ] || die "$live_dir has uncommitted changes to tracked files; the box builds commit $commit without them. Commit them, or pass --allow-dirty"
		note "WARNING: uncommitted changes in $live_dir are not in the box's build"
	fi
	# The box clones from GitHub, so the commit has to be there.
	[ -n "$(git_ branch -r --contains "$commit" 2>/dev/null)" ] ||
		die "commit $commit is on no remote branch; push it first, or the box cannot check it out"
}
stage_files="MANIFEST.txt db.tar elevation.tar extracts.tar reference.tar" # as LC_ALL=C sorts them

# --- --restamp: an old run's dump, this commit, no upload ---------------------------------
if [ -n "$old" ]; then
	case "$old" in s3://*) old_url=${old%/} ;; *) old_url=${url%/*}/$old ;; esac
	old_run=${old_url##*/}
	[[ "$old_run" =~ ^[a-z0-9][a-z0-9-]{0,62}$ ]] && [ "$old_url" != "$url" ] ||
		die "--restamp takes another run than $run (its name or RUN_URL), not $old"
	obucket=${old_url#s3://}; obucket=${obucket%%/*}
	okey=${old_url#s3://"$obucket"/}/in
	sf_begin send-inputs $((4 + (${#ref_tar} > 0)))
	sf_log_to "$HOME/cloud-runs/$run/logs/send-inputs-restamp-$(date -u +%Y%m%dT%H%M%SZ).log"
	trap 'sf_finish $?' EXIT
	stage="$HOME/cloud-runs/$run/restamp" # MANIFEST.txt and SHA256SUMS only
	mkdir -p "$stage"
	sf_test "the checkout's commit is clean and pushed (the box clones it)"
	check_commit
	sf_pass
	sf_test "run $old_run's inputs are all in S3"
	retried "reading $old_run's SHA256SUMS" aws_ s3 cp "$old_url/in/SHA256SUMS" "$stage/old-SHA256SUMS" --only-show-errors ||
		die "cannot read $old_url/in/SHA256SUMS: run $old_run's inputs were never all sent"
	retried "reading $old_run's MANIFEST.txt" aws_ s3 cp "$old_url/in/MANIFEST.txt" "$stage/old-MANIFEST.txt" --only-show-errors ||
		die "cannot read $old_url/in/MANIFEST.txt"
	[ "$(awk '{print $2}' "$stage/old-SHA256SUMS" | LC_ALL=C sort | xargs)" = "$stage_files" ] ||
		die "$old_url/in/SHA256SUMS does not name exactly $stage_files"
	[ "$(awk '$2 == "MANIFEST.txt" {print $1}' "$stage/old-SHA256SUMS")" = "$(sha256sum <"$stage/old-MANIFEST.txt" | cut -d' ' -f1)" ] ||
		die "$old_url/in/MANIFEST.txt is not the one its SHA256SUMS names"
	declare -A old_size=()
	while read -r sum name; do
		[ "$name" != MANIFEST.txt ] || continue
		got=$(aws_ s3api head-object --bucket "$obucket" --key "$okey/$name" \
			--query '[ContentLength,Metadata.sha256]' --output text 2>/dev/null) ||
			die "$old_url/in/$name is not there"
		[ "${got#*	}" = None ] || [ "${got#*	}" = "$sum" ] ||
			die "$old_url/in/$name is not the file its SHA256SUMS names"
		old_size[$name]=${got%%	*}
	done <"$stage/old-SHA256SUMS"
	old_commit=$(sed -n 's/^commit=//p' "$stage/old-MANIFEST.txt" | tail -n1)
	[[ "$old_commit" =~ ^[0-9a-f]{40}$ ]] || die "$old_url/in/MANIFEST.txt names no commit"
	[ -n "$ref_tar" ] || [ "$(sed -n 's/^areas=//p' "$stage/old-MANIFEST.txt" | tail -n1)" = "$areas" ] ||
		die "run $old_run was dumped for other areas than this send's ($areas); send the inputs again"
	sf_pass
	# The dump restores into this commit's database: refused when anything that shapes the
	# dump or that database changed in between (any migration: stricter than needed).
	sf_test "nothing that shapes the dump changed since run $old_run's commit"
	git_ cat-file -e "$old_commit^{commit}" 2>/dev/null ||
		die "this checkout does not have $old_commit, run $old_run's commit; git fetch first"
	changed=$(git_ diff --name-only "$old_commit" "$commit" -- ':(glob)**/migrations/**' \
		scripts/beta/ship-data.sh scripts/cloud/ratings-fingerprint.sql) ||
		die "git could not compare $old_commit with $commit"
	[ -z "$changed" ] ||
		die "these changed since run $old_run's dump: $(xargs <<<"$changed"). Its dump may not fit this commit; send the inputs again (a new dump): scripts/cloud/send-inputs.sh $url"
	sf_pass
	if [ -n "$ref_tar" ]; then
		sf_test "the reference folder $ref_tar is there"
		rbucket=${ref_tar#s3://}; rbucket=${rbucket%%/*}
		got=$(aws_ s3api head-object --bucket "$rbucket" --key "${ref_tar#s3://"$rbucket"/}" \
			--query '[ContentLength,Metadata.sha256]' --output text 2>/dev/null) || die "$ref_tar is not there"
		[ "${got#*	}" = None ] || [ "${got#*	}" = "$ref_sum" ] || die "$ref_tar was kept with another sha256 than $ref_sum"
		old_size[reference.tar]=${got%%	*}
		sf_pass
	fi
	{
		sed -e "s/^run=.*/run=$run/" -e "s/^commit=.*/commit=$commit/" -e '/^restamped_from=/d' ${ref_tar:+-e '/^areas=/d'} "$stage/old-MANIFEST.txt"
		echo "restamped_from=$old_run"
		[ -z "$ref_tar" ] || echo "areas=$areas"
	} >"$stage/MANIFEST.txt"
	new_sum=$(sha256sum <"$stage/MANIFEST.txt" | cut -d' ' -f1)
	awk -v s="$new_sum" -v r="$ref_sum" '$2 == "MANIFEST.txt" {print s "  " $2; next}
		$2 == "reference.tar" && r {print r "  " $2; next} {print}' \
		"$stage/old-SHA256SUMS" >"$stage/SHA256SUMS"
	sf_test "$url/in/ holds no other inputs"
	rc=0
	aws_ s3 cp "$url/in/SHA256SUMS" "$stage/new-SHA256SUMS" --only-show-errors 2>/dev/null || rc=$?
	if [ "$rc" = 0 ]; then
		cmp -s "$stage/new-SHA256SUMS" "$stage/SHA256SUMS" ||
			die "$url/in/ has other inputs already; name another run"
		sf_pass
		note "$url/in/ holds these inputs already; nothing copied"
		exit 0
	fi
	sf_pass
	note "copying run $old_run's inputs inside S3 to $url/in/ (nothing is uploaded from here)"
	copy_one() { # name sha256 size
		local from="$old_url/in/$1"
		[ "$1" != reference.tar ] || from=${ref_tar:-$from}
		aws_ s3 cp "$from" "$url/in/$1" --copy-props none --metadata "sha256=$2" \
			--only-show-errors && there "$1" "$3" "$2"
	}
	while read -r sum name; do
		[ "$name" != MANIFEST.txt ] || continue
		if there "$name" "${old_size[$name]}" "$sum"; then note "$name: already copied, skipped"; continue; fi
		retried "copying $name" copy_one "$name" "$sum" "${old_size[$name]}" ||
			die "$name was not copied after $TRIES tries. Run the same command again to carry on"
	done <"$stage/SHA256SUMS"
	for name in MANIFEST.txt SHA256SUMS; do # SHA256SUMS last: the folder is whole from then on
		retried "sending $name" put "$name" "$(stat -c %s "$stage/$name")" "$(sha256sum <"$stage/$name" | cut -d' ' -f1)" ||
			die "$name did not arrive after $TRIES tries. Run the same command again to carry on"
	done
	note "restamped: $url/in/ holds run $old_run's dump (read_at $(sed -n 's/^read_at=//p' "$stage/MANIFEST.txt" | tail -n1)) for commit $commit"
	note "next: scripts/cloud/launch.sh --no-send [options] $url"
	exit 0
fi

# The owner's format: the checks numbered (sudo first among them), the run's output kept in
# ~/cloud-runs/<run>/logs/, and PASSED or FAILED with that log at the end.
sf_begin send-inputs 9
sf_log_to "$HOME/cloud-runs/$run/logs/send-inputs-$(date -u +%Y%m%dT%H%M%SZ).log"
trap 'sf_finish $?' EXIT
sf_test "sudo, for reading and packing DATA_ROOT"
sf_sudo_first "reading and packing DATA_ROOT" || die "sudo was not given; nothing was read or sent"
sf_pass
sf_test "the checkout's commit is clean and pushed (the box clones it)"
check_commit
sf_pass

sf_test "DATA_ROOT has reference, elevation and extracts"
for part in reference elevation extracts; do
	[ -d "$data_root/$part" ] || die "$data_root/$part is missing"
done
live_reference="$data_root/reference"
reference_dir=${reference_dir:-$live_reference}
[ -d "$reference_dir" ] || die "--reference-dir $reference_dir is not a directory"
reference_dir=$(cd "$reference_dir" && pwd)
sf_pass

# The reference folder against the live map. A folder without a count source the live map
# has builds a map that silently loses those counts (the v0.7.0 staging run: no MDOT SHA
# counts, so 5,986 busy roads lost their volume step-ups and the narrow-road rule read
# 421 mi of counted rural roads as uncounted).
sf_test "the reference folder has every traffic-count source the live map has"
pguser=$(sed -n 's/^PGUSER=//p' "$env_file" | tail -n1 | tr -d "\"'")
pgdb=$(sed -n 's/^PGDATABASE=//p' "$env_file" | tail -n1 | tr -d "\"'")
live_sql() {
	(cd "$live_dir" && "$DOCKER" compose exec -T postgis psql -U "${pguser:-routemaker}" \
		-d "${pgdb:-routemaker}" -AtX -v ON_ERROR_STOP=1 -c "$1" </dev/null)
}
has_live=$(live_sql "SELECT to_regclass('live.segment') IS NOT NULL") ||
	die "could not ask the database whether there is a live map (its message is above; is it running?); the reference folder is checked against the live map's count sources"
if [ "$has_live" != t ]; then
	note "no live segment table here (a first deployment?): the reference folder's count sources are not checked against a live map"
else
	live_sources=$(live_sql "SELECT DISTINCT volume_source FROM live.segment
		WHERE volume_source IS NOT NULL AND volume_source <> 'none' ORDER BY 1") ||
		die "could not read the live map's count sources (its message is above); the reference folder is checked against them"
	# The agencies named in the count files, one a line. These are one-line JSON files of
	# hundreds of MB (525 and 707 MB, 2026-12-24), where `grep -o` had not finished after 50 s;
	# Python reading the file as one mapped block took 13 s.
	agency_values=$(
		cat <<'PY'
import mmap, os, re, sys
with open(sys.argv[1], "rb") as f:
    if os.fstat(f.fileno()).st_size:
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
            found = set(re.findall(rb'"agency": *"([^"\n]*)"', m))
            sys.stdout.buffer.write(b"".join(v + b"\n" for v in found))
PY
	)
	held=$(for f in volume.json roadway.json; do
		[ ! -e "$reference_dir/$f" ] || $SUDO python3 -c "$agency_values" "$reference_dir/$f" || exit 1
	done | sort -u) ||
		die "could not read the traffic-count agencies in $reference_dir/volume.json or roadway.json (its message is above)"
	missing=()
	while IFS= read -r agency; do
		[ -n "$agency" ] || continue
		grep -qxF -- "$agency" <<<"$held" || missing+=("$agency")
	done <<<"$live_sources"
	[ ${#missing[@]} -eq 0 ] ||
		die "$reference_dir has no traffic counts from ${missing[*]}, which the live map has; the box would build a map without them. Send the folder the live build read ($live_reference), or reinstall the counts (scripts/install_reference_data.py --volume ...)"
fi
sf_pass
sf_test "the reference folder holds every file the live build read, unchanged"
# Another folder than the live build's must hold every file the live build read, with
# the same contents: anything else is an older (or other) copy, and the box would build
# a different map from it. Newer data goes into DATA_ROOT/reference first.
if [ "$reference_dir" != "$(cd "$live_reference" && pwd)" ]; then
	while IFS= read -r -d '' rel; do
		[ -e "$reference_dir/$rel" ] ||
			die "$reference_dir has no $rel, which $live_reference (the live build's) has"
		ours=$($SUDO sha256sum -- "$live_reference/$rel" | cut -d' ' -f1)
		theirs=$($SUDO sha256sum -- "$reference_dir/$rel" | cut -d' ' -f1)
		[ "$ours" = "$theirs" ] ||
			die "$reference_dir/$rel differs from $live_reference/$rel, which the live build read; send the live build's folder, or install the newer data there first"
	done < <($SUDO find "$live_reference" -type f -printf '%P\0')
fi
# The agencies' own stress ratings (pipeline.agency_ratings): the box's rebuild refuses
# to run without every approved agency in agency-lts.json, so a folder short of one is
# refused here, before hours of upload and box time (v0.8.0 was built with none and the
# map carried no agency rating). The list is routemaker.agency_lts.AGENCIES's keys
# (tests/test_cloud_scripts.py checks they agree).
sf_pass
sf_test "agency-lts.json has every approved agency's stress ratings"
AGENCY_LTS_AGENCIES=(moco ddot mdot-sha)
agency_lts="$reference_dir/agency-lts.json"
$SUDO test -s "$agency_lts" ||
	die "$agency_lts is missing or empty; the box's rebuild refuses to run without it. Install it first: docs/OPERATIONS.md, \"Agency stress ratings (agency-lts.json)\""
rated=$($SUDO grep -o '"agency": *"[^"]*"' "$agency_lts" | sed 's/.*"\([^"]*\)"$/\1/' | sort -u || true)
unrated=()
for agency in "${AGENCY_LTS_AGENCIES[@]}"; do
	grep -qxF -- "$agency" <<<"$rated" || unrated+=("$agency")
done
[ ${#unrated[@]} -eq 0 ] ||
	die "$agency_lts has no stress ratings from ${unrated[*]}; the box's rebuild refuses to run without them. Reinstall it with all three: docs/OPERATIONS.md, \"Agency stress ratings (agency-lts.json)\""
# The Scenic layer's agency lines (pipeline.scenic_layer): optional to the rebuild, which
# only warns without them, so v0.8.0 was built with none and the layer showed no Rustic
# Road or Scenic Byway (the owner, 2026-10-17: "the rustic roads and exceptional rustic
# roads from moco aren't there"). Refused here, as agency-lts.json is. The list is
# routemaker.scenic.SOURCES's keys (tests/test_cloud_scripts.py checks they agree).
sf_pass
sf_test "scenic.json has both layers"
SCENIC_SOURCES=(moco-rustic md-byways)
scenic_json="$reference_dir/scenic.json"
$SUDO test -s "$scenic_json" ||
	die "$scenic_json is missing or empty; the map would have no Rustic Roads or Scenic Byways. Install it first: docs/OPERATIONS.md, \"The Scenic layer (v0.8.0)\""
designated=$($SUDO grep -o '"source": *"[^"]*"' "$scenic_json" | sed 's/.*"\([^"]*\)"$/\1/' | sort -u || true)
undesignated=()
for source in "${SCENIC_SOURCES[@]}"; do
	grep -qxF -- "$source" <<<"$designated" || undesignated+=("$source")
done
[ ${#undesignated[@]} -eq 0 ] ||
	die "$scenic_json has no lines from ${undesignated[*]}; reinstall it with both layers: docs/OPERATIONS.md, \"The Scenic layer (v0.8.0)\""

# The popular bike corridors' trip counts (pipeline.bikeshare_corridors): optional to the
# rebuild, which only warns without them, as the Scenic layer's were. Refused here so a map is
# never built with no popular corridors but the named ones.
sf_pass
sf_test "bikeshare-trips.json is there"
bikeshare_trips="$reference_dir/bikeshare-trips.json"
$SUDO test -s "$bikeshare_trips" ||
	die "$bikeshare_trips is missing or empty; the map would draw only the named corridors as popular. Install it first: docs/OPERATIONS.md, \"Popular bike corridors (v0.11.0)\""

sf_pass
[ -n "$stage" ] || stage="$HOME/cloud-runs/$run/in"
# Checked before anything is created, so a mistaken --stage never writes into DATA_ROOT.
sf_test "--stage is outside DATA_ROOT and the checkout"
stage=$(realpath -m "$stage")
case "$stage/" in
	"$(realpath -m "$data_root")"/* | "$(realpath -m "$live_dir")"/*)
		die "--stage $stage is inside DATA_ROOT or the checkout; put it elsewhere" ;;
esac
sf_pass
backup=db.tar
# A stage this run finished before (a drop, a PC restart) is kept as long as it matches its
# SHA256SUMS: a new dump would move the ratings freeze. Anything else is dumped again.
reuse=0
if [ -s "$stage/SHA256SUMS" ] || [ -e "$stage/MANIFEST.txt" ] || compgen -G "$stage/*.tar" >/dev/null; then
	if [ "$(awk '{print $2}' "$stage/SHA256SUMS" 2>/dev/null | LC_ALL=C sort | xargs)" = "$stage_files" ] &&
		grep -qx "run=$run" "$stage/MANIFEST.txt" 2>/dev/null &&
		(cd "$stage" && sha256sum --quiet --strict -c SHA256SUMS) >/dev/null 2>&1; then
		reuse=1
	else
		note "the stage in $stage is unfinished or does not match its SHA256SUMS: dumping again"
	fi
fi
if [ "$reuse" = 1 ]; then
	read_at=$(sed -n 's/^read_at=//p' "$stage/MANIFEST.txt" | tail -n1)
	grep -qx "commit=$commit" "$stage/MANIFEST.txt" && grep -qx "areas=$areas" "$stage/MANIFEST.txt" ||
		die "the stage in $stage was dumped at another commit or for other areas; check that commit out to carry the run on, or name a new run"
	note "keeping the stage dumped at $read_at (it matches its SHA256SUMS): no new dump"
else
	mkdir -p "$stage"
	rm -rf "$stage/db-bundle"
	rm -f "$stage"/routemaker-*.dump "$stage"/*.tar "$stage/MANIFEST.txt" "$stage/SHA256SUMS"

	# Not the nightly backup: that keeps accounts, Homes and the audit log for a restore here,
	# and none of them belongs in the cloud. The rebuild reads none of them either (it reads the
	# approved overrides and the segment tables). Taken before the dump starts, so an override
	# approved while it runs counts as later than the copy (import_cloud_build lists those).
	# The ratings' fingerprint first, for the same reason: import-result.sh --approve-beta compares it.
	ratings=$(live_sql "$(cat "$here/ratings-fingerprint.sql")") ||
		{ note "WARNING: could not read the ratings' fingerprint; the beta's go will compare times only"; ratings=""; }
	read_at=$(date -u +%Y%m%dT%H%M%SZ)
	note "dumping the database without identities (scripts/beta/ship-data.sh's db part), commit $commit"
	(umask 077 && "${CLOUD_SHIP_DATA:-$here/../beta/ship-data.sh}" --live-dir "$live_dir" --stage "$stage/db-bundle" \
		--no-transfer --without tiles --without elevation --without basemap --without photon \
		--without transit --without frontend) ||
		die "ship-data.sh made no database dump (its message is above)"
	[ -s "$stage/db-bundle/db/routemaker.dump" ] || die "ship-data.sh staged no db/routemaker.dump"
	(umask 077 && tar -C "$stage/db-bundle" -cf "$stage/$backup" db)
	rm -rf "$stage/db-bundle"
	note "packing reference (from $reference_dir)"
	# Always packed as reference/, whichever folder it came from.
	$SUDO tar -C "$reference_dir" --sort=name --numeric-owner --transform 's,^\.,reference,' -cf "$stage/reference.tar" .
	$SUDO chown "$(id -u):$(id -g)" "$stage/reference.tar" 2>/dev/null || true
	for part in elevation extracts; do
		note "packing $part"
		$SUDO tar -C "$data_root" --sort=name --numeric-owner -cf "$stage/$part.tar" "$part"
		$SUDO chown "$(id -u):$(id -g)" "$stage/$part.tar" 2>/dev/null || true
	done
	{
		echo "run=$run"
		echo "commit=$commit"
		echo "backup=$(basename "$backup")"
		echo "read_at=$read_at"
		echo "areas=$areas"
		[ -z "$ratings" ] || echo "ratings=$ratings"
		echo "created=$(date -u +%Y%m%dT%H%M%SZ)"
	} >"$stage/MANIFEST.txt"
	(cd "$stage" && sha256sum -- "$backup" reference.tar elevation.tar extracts.tar MANIFEST.txt >SHA256SUMS)
	note "staged in $stage: $(du -sh "$stage" | cut -f1)"
fi

if [ "$transfer" = 0 ]; then
	note "--no-transfer: nothing sent"
	exit 0
fi
uploads=$stage/.uploads # pieces of the dump: private
mkdir -p "$uploads" && chmod 700 "$uploads"
names=("$backup" reference.tar elevation.tar extracts.tar MANIFEST.txt)
all_there=1
for name in "${names[@]}" SHA256SUMS; do
	there "$name" "$(stat -c %s "$stage/$name")" "$(sum_of "$name")" || { all_there=0; break; }
done
if [ "$all_there" = 1 ]; then
	note "every input is in $url/in/ already (sha256 checked); nothing sent"
	exit 0
fi
retried "clearing the old SHA256SUMS" aws_ s3 rm "$url/in/SHA256SUMS" --only-show-errors ||
	die "could not clear $url/in/SHA256SUMS (the network?); nothing else was sent"
# Files of an earlier send that this one does not have (an older dump's name).
{ aws_ s3 ls "$url/in/" 2>/dev/null || true; } | awk '$1 != "PRE" {print $NF}' | while IFS= read -r old; do
	case " ${names[*]} SHA256SUMS " in *" $old "*) ;; *) aws_ s3 rm "$url/in/$old" --only-show-errors || true ;; esac
done
for name in "${names[@]}"; do send_one "$name"; done
send_one SHA256SUMS
note "sent to $url/in/ (sha256 checked)"
note "next, on the box: scripts/cloud/box-rebuild.sh $url"
