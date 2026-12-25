# The made-up rides

`rideTest.mjs` builds this checkout's front end, opens it in a phone-sized Chromium and rides
routes on the real Ride screen with a made-up GPS: a wrong turn, a red light, a stop, quick turns,
weak GPS, a line that doubles back, a walk at the end. It prints PASS or FAIL for each ride, and
keeps a transcript (`.txt`) and a sheet of pictures (`.png`).

    node scripts/rides/rideTest.mjs                          # every ride, about 5 minutes
    node scripts/rides/rideTest.mjs stop wrong-turn          # these
    node scripts/rides/rideTest.mjs --route answer.json      # a route kept from POST /api/route
    node scripts/rides/rideTest.mjs --live URL wrong-turn    # with a real server's re-routes

It needs Node 22, `npm ci` in `frontend/`, and a Chromium (`CHROMIUM=/path`, else `chromium`).
`--out DIR` says where the results go, `--port N` which port to use (and N + 1000). Read the
transcript and the pictures too: the checks hear a wrong or missing cue, not an unclear one.

`--live` is a report, never a gate: a server's map changes. Give it a dev server with
`DEV_STACK=https://...` (frontend/vite.config.ts). The first route is still the scenario's or the
file's; only requests that ask reach the server, and nothing is saved or counted.

KNOWN is a check that fails for an app bug still open, named by `known` in the script; it fails
the run once the bug is mended, so the mark is taken away.
