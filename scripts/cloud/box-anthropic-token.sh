#!/usr/bin/env bash
# The cloud box's own Claude sign-in: an identity token for Anthropic's Workload Identity
# Federation, minted from the box's instance role by AWS STS (GetWebIdentityToken). Run ON THE
# BOX, by box-rebuild.sh while its notes step (--notes) runs; docs/OPERATIONS.md, "Notes for the
# noteless ratings on the box".
#
#   box-anthropic-token.sh once DIR
#   box-anthropic-token.sh loop DIR [--every SECONDS] [--while-pid PID]
#
#   once   writes a fresh token to DIR/token (mode 600, DIR mode 700), replacing the old one
#          only once the new one is whole; exits 1 when STS gives none (the old one is kept)
#   loop   after each --every seconds [600], the same, until PID [its parent] has ended; a
#          failure is a line in its output and it tries again at the next turn
#
# The request (https://platform.claude.com/docs/en/manage-claude/wif-providers/aws):
#   aws sts get-web-identity-token --region R --audience https://api.anthropic.com
#     --signing-algorithm RS256 --duration-seconds 1800
# R is CLOUD_STS_REGION, else AWS_REGION, else AWS_DEFAULT_REGION, else us-east-1 (the call is
# only on regional endpoints). The token's `sub` is the instance role's ARN, which the
# federation rule matches. The SDK reads the file again at every exchange, and a token is
# exchanged once only (its jti), so the file is rewritten every turn, well inside the Anthropic
# token's life: that is the lesser of the rule's lifetime and twice what the token has left,
# at least (1800 - 600) x 2 s here. Nothing secret is kept anywhere else; the folder is meant to
# be a tmpfs (box-rebuild.sh uses /dev/shm), so a reboot leaves no token behind.
#
# Environment (for tests): CLOUD_AWS [aws], CLOUD_STS_REGION, CLOUD_TOKEN_DURATION_S [1800].
set -Eeuo pipefail

AWS=${CLOUD_AWS:-aws}
note() { echo "box-anthropic-token: $(date -u +%H:%M:%SZ) $*"; }
usage() { echo "usage: box-anthropic-token.sh once|loop DIR [--every SECONDS] [--while-pid PID]" >&2; exit 2; }

[ $# -ge 2 ] || usage
mode=$1 dir=$2
shift 2
every=600 parent=$PPID
while [ $# -gt 0 ]; do
	case "$1" in
		--every) [ $# -ge 2 ] || usage; every=$2; shift 2 ;;
		--while-pid) [ $# -ge 2 ] || usage; parent=$2; shift 2 ;;
		*) usage ;;
	esac
done
case "$mode" in once | loop) ;; *) usage ;; esac
[[ "$every" =~ ^[1-9][0-9]*$ ]] || usage
[[ "$parent" =~ ^[1-9][0-9]*$ ]] || usage
region=${CLOUD_STS_REGION:-${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-1}}}
duration=${CLOUD_TOKEN_DURATION_S:-1800}

umask 077
mkdir -p "$dir"
chmod 700 "$dir"

mint() {
	local token
	if ! token=$("$AWS" sts get-web-identity-token --region "$region" \
		--audience "https://api.anthropic.com" --signing-algorithm RS256 \
		--duration-seconds "$duration" --query WebIdentityToken --output text 2>"$dir/sts.err"); then
		note "STS gave no token: $(tail -n 3 "$dir/sts.err" | tr '\n' ' ')"
		return 1
	fi
	# A JWT: three parts of base64url joined by dots. Anything else (an empty answer, "None")
	# is never written where the SDK reads it.
	if ! [[ "$token" =~ ^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$ ]]; then
		note "STS answered with something that is not a token; the old one is kept"
		return 1
	fi
	printf '%s' "$token" >"$dir/token.part"
	mv -f "$dir/token.part" "$dir/token"
	rm -f "$dir/sts.err"
}

if [ "$mode" = once ]; then
	mint
	exit
fi
note "refreshing $dir/token every ${every}s while process $parent runs"
# The first token is `once`'s, written before the loop starts; each turn waits, then mints.
while kill -0 "$parent" 2>/dev/null; do
	# Short sleeps, so the loop ends soon after its parent.
	for ((waited = 0; waited < every; waited += 5)); do
		kill -0 "$parent" 2>/dev/null || break 2
		sleep "$((every - waited < 5 ? every - waited : 5))"
	done
	mint || true
done
note "process $parent has ended; stopping"
