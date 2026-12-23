#!/usr/bin/env bash
# The beta's stress-tile pre-draw (`manage.py predraw_stress_tiles`, exec'd in the worker), run
# with the worker's memory cap raised for its length and put back after.
#
# Why: the pre-draw is a second Django process in the worker's cgroup (compose.beta.yaml, 768M,
# no swap), beside the procrastinate worker and whatever periodic job runs meanwhile. The first
# pre-draw after the four-area map (ship-held v0.44.0, 2026-12-19 20:10 UTC) was OOM-killed there
# (exit 137); the owner's rerun at 768M peaked at 273 MiB, but drew only the tiles the first left
# (no z7-z9 tile, the largest). What spiked is not measured: tile_cache.put no longer spells a
# tile's body into its query as hex (the one multiplier found), and this is the mitigation beside
# it, as the owner did by hand. A mitigation, not a cause fixed.
#
# Usage: predraw.sh   (the pre-draw's output, then its exit status as this script's)
# Env:   RM_PREDRAW_WORKER_MEM  the raised cap [768M: our default (unmeasured) for a first
#                               pre-draw after a map swap; the rerun's 273 MiB peak is a floor]
#        RM_PREDRAW_COMPOSE     beta-compose.sh [beside this script]
#        DOCKER                 docker [docker]
# A cap is never lowered: a worker already at or above the raised one (or with none) is left as
# it is. It is put back only on the same container; a recreated worker has compose's own cap.
set -uo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
compose=${RM_PREDRAW_COMPOSE:-$here/beta-compose.sh}
docker_=${DOCKER:-docker}
note() { echo "predraw: $*"; }

raised=$(numfmt --from=iec "${RM_PREDRAW_WORKER_MEM:-768M}" 2>/dev/null) || raised=""
id="" mem="" swap="" changed=0
put_back() {
	[ "$changed" = 1 ] || return 0
	changed=0
	local now swap_opt=()
	now=$("$compose" ps -q worker </dev/null 2>/dev/null) || now=""
	if [ "$now" != "$id" ]; then
		note "the worker was recreated meanwhile; it has compose's own cap"
		return 0
	fi
	[ "$swap" = 0 ] || swap_opt=(--memory-swap "$swap")
	if "$docker_" update --memory "$mem" ${swap_opt[@]+"${swap_opt[@]}"} "$id" >/dev/null; then
		note "the worker's memory cap is back to $(numfmt --to=iec "$mem")"
	else
		note "WARNING: could not put the worker's memory cap back to $(numfmt --to=iec "$mem"): docker update --memory $mem ${swap_opt[*]} $id (or recreate the worker)"
	fi
}
trap put_back EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
trap 'exit 129' HUP

if [ -z "$raised" ]; then
	note "WARNING: RM_PREDRAW_WORKER_MEM=${RM_PREDRAW_WORKER_MEM:-} is not a size; the pre-draw runs at the worker's own cap"
elif ! id=$("$compose" ps -q worker </dev/null 2>/dev/null) || [ -z "$id" ]; then
	id=""
	note "no running worker found; the pre-draw runs at the worker's own cap"
elif ! read -r mem swap < <("$docker_" inspect -f '{{.HostConfig.Memory}} {{.HostConfig.MemorySwap}}' "$id" 2>/dev/null) ||
	! [[ "$mem" =~ ^[0-9]+$ && "$swap" =~ ^-?[0-9]+$ ]]; then
	note "could not read the worker's memory cap; the pre-draw runs at its own cap"
elif [ "$mem" = 0 ] || [ "$mem" -ge "$raised" ]; then
	note "the worker's memory cap is $([ "$mem" = 0 ] && echo none || numfmt --to=iec "$mem"); left as it is"
else
	# Swap keeps its own size above the cap (none on the beta: memswap_limit equals the cap).
	new_swap=()
	if [ "$swap" -gt 0 ]; then
		new_swap=(--memory-swap $((swap - mem + raised)))
	elif [ "$swap" = -1 ]; then
		new_swap=(--memory-swap -1)
	fi
	if "$docker_" update --memory "$raised" ${new_swap[@]+"${new_swap[@]}"} "$id" >/dev/null; then
		changed=1
		note "the worker's memory cap is $(numfmt --to=iec "$raised") for the pre-draw (was $(numfmt --to=iec "$mem"))"
	else
		note "WARNING: could not raise the worker's memory cap; the pre-draw runs at $(numfmt --to=iec "$mem")"
	fi
fi

"$compose" exec -T worker ./manage.py predraw_stress_tiles </dev/null
rc=$?
put_back
exit "$rc"
