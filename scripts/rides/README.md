# The made-up rides

`rideTest.mjs` builds this checkout's front end, opens it in a phone-sized Chromium and rides
routes on the real Ride screen with a made-up GPS: a wrong turn, a red light, a stop, quick turns,
weak GPS, a line that doubles back, a walk at the end. It prints PASS or FAIL for each ride, and
keeps a transcript (`.txt`) and a sheet of pictures (`.png`).

    node scripts/rides/rideTest.mjs                          # every ride, about 7 minutes
    node scripts/rides/rideTest.mjs stop wrong-turn          # these
    node scripts/rides/rideTest.mjs --route answer.json      # a route kept from POST /api/route
    node scripts/rides/rideTest.mjs --live URL --route a.json  # URL's own site and re-routes: a report

It needs Node 22, `npm ci` in `frontend/`, and a Chromium (`CHROMIUM=/path`, else `chromium`).
`--out DIR` says where the results go, `--port N` which port to use (and N + 1000).
