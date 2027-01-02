# shellcheck shell=bash
# Sourced by queue.sh (home) and box-queue.sh (the box): whether a queued run is finished, from
# what the run itself writes to its folder. The caller defines q_aws, the AWS CLI with its options.

# 0 the object is there, 1 it is not, 2 S3 did not say.
there() {
	local rc=0
	q_aws s3 ls "$1" >/dev/null 2>&1 || rc=$?
	[ "$rc" -le 1 ] || rc=2
	return "$rc"
}
# RUN_URL OPTIONS (launch.sh's): 0 finished, 1 no result, 2 S3 did not say, 3 home's result is up
# and the beta's bundle is not: it is on the box alone until box-rebuild.sh gets past its upload
# step. A bundle that could not be made is a warning there, and the run goes on to finish.
run_state() {
	local rc=0 step
	there "$1/out/SHA256SUMS" || return $?
	[[ " $2 " == *" --beta "* ]] || return 0
	there "$1/beta/MANIFEST.txt" || rc=$?
	[ "$rc" = 1 ] || return "$rc"
	step=$(q_aws s3 cp "$1/status.txt" - --only-show-errors 2>/dev/null | sed -n 's/.* step=\([a-z-]*\).*/\1/p') || step=""
	case "$step" in notes | keep | prune | finished) return 0 ;; *) return 3 ;; esac
}
