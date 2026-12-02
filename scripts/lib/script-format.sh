# shellcheck shell=bash
# The format of the scripts the owner runs by hand (sourced; bash). Their checks come first,
# each printed as one numbered line, "Test N of Y: what ... PASS" (or FAIL, then why), so the
# check that stopped a run is plain at a glance; prompts (sudo) come with the checks, before
# the long work; the run ends with one line, "<script>: PASSED" or "<script>: FAILED", that
# names the log it kept.
#
#   sf_begin NAME TOTAL      the script's name for the last line, and how many checks it makes
#   sf_test "what"           the next check begins: a die (sf_fail_open) before sf_pass is its FAIL
#   sf_pass                  it passed
#   sf_skip WHY              it was not needed this time: "... SKIPPED (WHY)"
#   sf_fail_open             the open check, if any, failed: print its FAIL line (call in die)
#   sf_log_to FILE           keep a copy of all output from here on in FILE (once per run: a
#                            script started by one that keeps a log writes into that one)
#   sf_finish RC             the last line: PASSED for 0, FAILED otherwise, with the log
#   sf_sudo_first WHAT       ask for sudo now (the one prompt) and keep it fresh until the
#                            script ends, so a step hours later does not wait for a password
#
# The sudo command is $SUDO when it is set (tests), else sudo; an empty $SUDO skips it.

sf_name="" sf_total=0 sf_n=0 sf_open="" sf_log=${SF_LOG:-}

sf_begin() {
	sf_name=$1 sf_total=$2 sf_n=0 sf_open=""
}

sf_test() {
	sf_n=$((sf_n + 1))
	sf_open=$1
}

sf_pass() {
	[ -n "$sf_open" ] || return 0
	echo "Test $sf_n of $sf_total: $sf_open ... PASS"
	sf_open=""
}

sf_skip() {
	[ -n "$sf_open" ] || return 0
	echo "Test $sf_n of $sf_total: $sf_open ... SKIPPED ($1)"
	sf_open=""
}

sf_fail_open() {
	[ -n "$sf_open" ] || return 0
	echo "Test $sf_n of $sf_total: $sf_open ... FAIL" >&2
	sf_open=""
}

sf_log_to() {
	# A script run by another that keeps the log (launch.sh runs import-result.sh) adds to it.
	if [ -n "${SF_LOG:-}" ]; then
		sf_log=$SF_LOG
		return 0
	fi
	if ! { mkdir -p "$(dirname "$1")" && (umask 077 && : >>"$1"); }; then
		echo "WARNING: cannot write the log $1; this run keeps none" >&2
		return 0
	fi
	sf_log=$1
	export SF_LOG=$1
	exec > >(tee -a "$sf_log") 2> >(tee -a "$sf_log" >&2)
}

sf_finish() {
	sf_fail_open
	if [ "$1" = 0 ]; then
		echo "$sf_name: PASSED${sf_log:+. Log: $sf_log}"
	else
		echo "$sf_name: FAILED${sf_log:+. Log: $sf_log}" >&2
	fi
}

sf_sudo_first() {
	local sudo=${SUDO-sudo}
	[ -n "$sudo" ] || return 0
	echo "$sf_name: sudo is needed later for $1; asking for it now, once"
	$sudo -v || return 1
	# Refreshed every minute while this script runs; it holds none of the script's files
	# open (output, locks), so it never keeps a caller or a lock waiting.
	(while sleep 60 && kill -0 "$$" 2>/dev/null; do $sudo -n -v 2>/dev/null || true; done) \
		</dev/null >/dev/null 2>&1 8>&- 9>&- &
}
