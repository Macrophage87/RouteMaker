#!/usr/bin/env bash
# Copies the beta's newest encrypted nightly backup to a private S3 bucket and deletes the copies
# over 6 days old there (docs/OPERATIONS.md, "The S3 copy of beta backups"). Run every hour by the
# timer alert.sh install writes, as the beta's login user, with no sudo; a pass with nothing to do
# is one listing. Until vars.sh sets both of these it does nothing:
#   RM_BACKUP_BUCKET, RM_BACKUP_REGION   the bucket's name and its AWS region
#
# RM_BACKUP_LOCAL_KEEP (3 to 7) in vars.sh is how many backups stay on the server. Unset it is 7,
# what the worker keeps (config.procrastinate BACKUP_KEEP), and nothing is deleted here. Set lower,
# a pass that ends ok deletes the older ones on the server, each only if S3 lists it, name and
# size, at that moment, and none while S3's newest is over 36 hours old. Not to be set before the
# owner agrees to it and a copy from S3 has been test-restored (docs/OPERATIONS.md, "Fewer backups
# on the server").
#
# Only routemaker-*.dump.age files travel, never the plain pre-*.dump ones. The worker's sha256 of
# the file is checked against the copy, then goes with the upload, and S3 refuses bytes that do not
# match it, so a cut-off copy is never stored. The deleting is done here, by the time in the file's
# name, because S3's own expiry can run days late (AWS: "We don't recommend relying on S3 Lifecycle
# alone for deletions that must complete by a fixed deadline") and the privacy page promises a
# week. The newest copy always stays, as on the server; the bucket's 14-day rule clears up if this
# stops running.
#
# After a pass that ends ok, $RM_STATE/s3-backup holds the newest copy's name, dated when that
# backup was made. A failed pass exits 1 and is tried again the next hour; its reason is in
# $RM_STATE/s3-backup-error, and $RM_STATE/s3-backup-failing is as old as the first failure in a
# row. alert.sh watch reads all three. It never changes a backup, only deletes as above.
#
# AWS access is the server's own role: saved sign-ins and keys are ignored, because an expired
# `aws login` on the beta would win over the role.
# For the tests: RM_S3_AWS [aws], RM_ALERT_COMPOSE [beta-compose.sh], RM_ALERT_DF [df].
set -uo pipefail
export LC_ALL=C PATH="$PATH:/snap/bin:$HOME/.local/bin"

NAME_RE='^routemaker-[0-9]{8}T[0-9]{6}Z\.dump\.age$'
PREFIX=beta/
# 6 days, and the timer is hourly: inside the week the privacy page promises.
MAX_AGE_S=$((6 * 86400))
# Left free on the disk that holds the temporary copy, so this never sets off the disk alert.
SPARE_MIB=3072

vars=${RM_VARS:-$HOME/routemaker-beta-state/vars.sh}
[ -f "$vars" ] || { echo "backup-s3: no $vars" >&2; exit 1; }
# shellcheck disable=SC1090
. "$vars"
: "${RM_STATE:?}" "${RM_SRC:?}"
if [ -z "${RM_BACKUP_BUCKET:-}" ] || [ -z "${RM_BACKUP_REGION:-}" ]; then
	echo "backup-s3: RM_BACKUP_BUCKET and RM_BACKUP_REGION are not both set; nothing done"
	exit 0
fi

mark="$RM_STATE/s3-backup"
work="$RM_STATE/s3-upload"
umask 077

fail() {
	echo "backup-s3: FAILED: $*" >&2
	[ -f "$RM_STATE/s3-backup-failing" ] || : >"$RM_STATE/s3-backup-failing"
	printf '%s\n' "$*" | tr '\n' ' ' | cut -c1-300 >"$RM_STATE/s3-backup-error"
	exit 1
}
worker() { timeout 900 "${RM_ALERT_COMPOSE:-$RM_SRC/scripts/beta/beta-compose.sh}" exec -T worker "$@" </dev/null; }
s3api() {
	env -u AWS_ACCESS_KEY_ID -u AWS_SECRET_ACCESS_KEY -u AWS_SESSION_TOKEN -u AWS_PROFILE -u AWS_DEFAULT_PROFILE \
		AWS_CONFIG_FILE=/dev/null AWS_SHARED_CREDENTIALS_FILE=/dev/null AWS_PAGER="" \
		timeout 1800 "${RM_S3_AWS:-aws}" s3api "$@" --region "$RM_BACKUP_REGION" </dev/null
}
# When a backup was made, in seconds, from routemaker-YYYYMMDDTHHMMSSZ.dump.age.
made() {
	local s=${1#routemaker-}
	date -u -d "${s:0:4}-${s:4:2}-${s:6:2} ${s:9:2}:${s:11:2}:${s:13:2}" +%s 2>/dev/null
}
# "name size" for each backup in the bucket.
stored() {
	local out
	out=$(s3api list-objects-v2 --bucket "$RM_BACKUP_BUCKET" --prefix "$PREFIX" \
		--query 'Contents[].[Key,Size]' --output text) || return 1
	printf '%s\n' "$out" | while read -r key size; do
		[[ ${key#"$PREFIX"} =~ $NAME_RE ]] && printf '%s %s\n' "${key#"$PREFIX"}" "$size"
	done
	return 0
}

exec 8>"$RM_STATE/s3-backup.lock"
flock -n 8 || { echo "backup-s3: another pass is running"; exit 0; }
trap 'rm -rf "$work"' EXIT
rm -rf "$work"
mkdir -p "$work" || fail "cannot write in $RM_STATE"

# Deletes the copies over 6 days old, but never the newest one there. Before the upload as well as
# after, so a backup that cannot be read or sent does not stop the deleting; and a delete that
# fails is only noted, so it does not stop the upload.
undeleted=""
prune() {
	local newest_there old at late=""
	newest_there=$(cut -d' ' -f1 <<<"$copies" | sort | tail -n 1)
	while read -r old _; do
		[ -n "$old" ] && [ "$old" != "$newest_there" ] && at=$(made "$old") || continue
		[ $(($(date +%s) - at)) -gt "$MAX_AGE_S" ] || continue
		if s3api delete-object --bucket "$RM_BACKUP_BUCKET" --key "$PREFIX$old" >/dev/null 2>"$work/err"; then
			echo "backup-s3: deleted $old (over 6 days old)"
		else
			late="$late $old"
		fi
	done <<<"$copies"
	undeleted=${late:+"could not delete$late: $(tail -n 2 "$work/err")"}
}

copies=$(stored 2>"$work/err") || fail "cannot list the bucket: $(tail -n 2 "$work/err")"
prune
newest=$(worker find /data/backups -maxdepth 1 -type f -name 'routemaker-*.dump.age' -printf '%f %s\n' 2>/dev/null |
	grep -E '^routemaker-[0-9]{8}T[0-9]{6}Z\.dump\.age [0-9]+$' | sort | tail -n 1)
[ -n "$newest" ] || fail "no backup found on the server (or the worker is down)"
name=${newest% *} size=${newest#* }

# Not when S3 already holds a newer one (the server's disk was put back to an older day).
if ! grep -qxF "$newest" <<<"$copies" && [ "$(printf '%s\n%s\n' "$newest" "$copies" | cut -d' ' -f1 | sort | tail -n 1)" = "$name" ]; then
	free=$("${RM_ALERT_DF:-df}" -Pm "$work" 2>/dev/null | awk 'NR == 2 { print $4 }')
	[ "${free:-0}" -ge $((size / 1048576 + SPARE_MIB)) ] ||
		fail "not enough disk for a temporary copy: ${free:-0} MiB free in $RM_STATE"
	sum=$(worker sha256sum "/data/backups/$name" 2>/dev/null | cut -c1-64)
	[[ $sum =~ ^[0-9a-f]{64}$ ]] || fail "could not read $name in the worker"
	worker cat "/data/backups/$name" >"$work/$name" 2>/dev/null || fail "could not copy $name out of the worker"
	[ "$(sha256sum <"$work/$name" | cut -c1-64)" = "$sum" ] || fail "the copy of $name was cut off; tried again next hour"
	s3api put-object --bucket "$RM_BACKUP_BUCKET" --key "$PREFIX$name" --body "$work/$name" \
		--checksum-sha256 "$(printf '%s' "$sum" | "${RM_PY:-python3}" -c 'import base64, sys; print(base64.b64encode(bytes.fromhex(sys.stdin.read())).decode())')" \
		>/dev/null 2>"$work/err" || fail "the upload of $name was refused: $(tail -n 2 "$work/err")"
	copies=$(stored 2>"$work/err") || fail "cannot list the bucket: $(tail -n 2 "$work/err")"
	grep -qxF "$newest" <<<"$copies" || fail "$name is not in the bucket after its upload"
	echo "backup-s3: uploaded $name ($((size / 1048576)) MiB)"
	prune
fi

# Fewer backups on the server than the worker's seven, once S3 holds the rest (the header).
LOCAL_KEPT=7
RECENT_S=$((36 * 3600)) # alert.sh's S3_STALE_MIN
trim_server() { # the newest copy's name in S3
	local keep=${RM_BACKUP_LOCAL_KEEP:-$LOCAL_KEPT} there here line
	[[ $keep =~ ^[3-7]$ ]] || fail "RM_BACKUP_LOCAL_KEEP is a number from 3 to 7, not '$keep'; no backup was deleted on the server"
	[ "$keep" -lt "$LOCAL_KEPT" ] || return 0
	if [ $(($(date +%s) - $(made "$1"))) -gt "$RECENT_S" ]; then
		echo "backup-s3: the newest copy in S3 is over 36 hours old; all backups on the server stay"
		return 0
	fi
	# Listed again: prune above may have deleted old copies there.
	there=$(stored 2>"$work/err") || fail "cannot list the bucket: $(tail -n 2 "$work/err")"
	here=$(worker find /data/backups -maxdepth 1 -type f -name 'routemaker-*.dump.age' -printf '%f %s\n' 2>/dev/null) ||
		fail "could not list the backups on the server"
	while read -r line; do
		[[ ${line% *} =~ $NAME_RE ]] || continue
		if ! grep -qxF -- "$line" <<<"$there"; then
			echo "backup-s3: ${line% *} is not in S3; it stays on the server"
		elif worker rm -f -- "/data/backups/${line% *}" 2>"$work/err"; then
			echo "backup-s3: deleted ${line% *} on the server (S3 has it; the newest $keep stay)"
		else
			fail "could not delete ${line% *} on the server: $(tail -n 2 "$work/err")"
		fi
	done < <(sort -r <<<"$here" | tail -n +$((keep + 1)))
}

name=$(cut -d' ' -f1 <<<"$copies" | sort | tail -n 1)
printf '%s\n' "$name" >"$work/mark" && touch -d "@$(made "$name")" "$work/mark" && mv -f "$work/mark" "$mark" ||
	fail "cannot write $mark"
[ -z "$undeleted" ] || fail "$undeleted"
trim_server "$name"
rm -f "$RM_STATE/s3-backup-error" "$RM_STATE/s3-backup-failing"
echo "backup-s3: ok: newest $name"
