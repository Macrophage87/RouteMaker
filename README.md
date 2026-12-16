# RouteMaker

A free, open-source route planning and navigation tool for a wide variety of cycling
applications, from Baltimore through Washington, DC to Richmond, Charlottesville and the
Shenandoah Valley, and in Southwest Florida.

Every road is rated by how stressful it is to ride (levels 1 to 4 with half steps between,
then 4.5 and Avoid), and each
ride type plans differently: a commute, a gravel loop, a mass ride that takes the roadway at
parade pace, a tandem or cargo bike, bike and transit. Go plans a trip in a few taps, Plan
gives full control over a route, and Ride gives turn-by-turn cues on the way. (Planning a ride
together with other people, the first idea behind the project, is not built; PLAN.md says so.)

**[PLAN.md](PLAN.md) is the build specification.** It is the authority on scope,
architecture, and every decision taken so far, including the ones that were
reconsidered and why.

## Status

Release 0.42.0. The planner (the map, the ride types, transit and bikeshare
trips, saved and shared routes, sign-in with Discord, Google or Apple) runs as an
open beta: anyone can sign up from the app, and no account is needed to plan or ride.
It covers Baltimore through DC to Richmond, Charlottesville and the Shenandoah Valley
(Virginia on the beta since 2026-12-16), and Southwest Florida (Sarasota to Shark Valley,
since 2026-12-08). The help
pages in the app (`frontend/public/about/`, built by `docs/generator/`) say what
it does today. [docs/BETA-RUNBOOK.md](docs/BETA-RUNBOOK.md) is how that server is
set up and updated. Decisions live in [PLAN.md](PLAN.md): its "Implemented
as" notes and owner amendments record what was built and why (the
OWNER-DECISIONS numbers it cites are the owner's own record).
[docs/OPERATIONS.md](docs/OPERATIONS.md) runs a deployment, and
[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) works on the code. `handoff.md` and
`handoff-local.md` are the historical record of phase 1.

## Running it on this computer

With Docker running (Docker Desktop, or Docker Engine with the compose plugin),
from the checkout:

```sh
scripts/local-up.sh
```

That is the whole of it, the first time and every time after; the site is at
<http://localhost>. The first run writes a local `.env` with fresh secrets (an
existing one is never touched), prepares the data directory (`~/rmdata`, or
`--data-root DIR`), fetches the base map, builds the front end and the images,
and starts the stack. Later runs skip whatever is already done. `--help` lists
the options; `--dry-run` shows what a run would do.

It refuses to touch a stack that was started from another checkout or worktree
(run it from that one), and a `.env` for any stack but the local `routemaker`
one, such as the beta's. When the code under `frontend/` has changed, a run
republishes the front end straight away, so the running site serves it at
once. The map works signed out; signing in needs a Discord application, as the
note at the end of the generated `.env` explains.

Routing needs data that the first rebuild makes (hours, and three reference
files you supply). Until then the map loads but routes do not, and the script
prints the next step:
[PLAYBOOK section 7, "The first rebuild"](docs/PLAYBOOK.md#7-the-first-rebuild--a4).
Once a build is promoted, the same command starts the routers too, through
`scripts/boot/start-stack.sh`, which leaves running containers alone: after
pulling new code, `scripts/local-up.sh -- --force-recreate-all` puts the new
images into service (it stops a rebuild that is running).

It needs the internet on a first run: Docker Hub, ghcr.io, pypi.org,
deb.debian.org, registry.npmjs.org, build.protomaps.com and github.com, plus
download.geofabrik.de for the rebuild. Claude's cloud sessions block several of
these, so this runs on a real computer, not in one of them. On Windows, run it
inside WSL2, with the checkout in the Linux filesystem (`~/src`, not `/mnt/c`).

## Development

The suite needs PostgreSQL 16 with PostGIS, LuaJIT and a Python 3.11 venv
carrying the images' exact pins; docs/DEVELOPMENT.md, "The native loop", has
the commands. In short, once those are installed:

```sh
uv venv --python 3.11 .venv
uv pip install -r docker/requirements.txt -r requirements-dev.txt
sudo sh scripts/devdb.sh
PGDATABASE=routemaker_dev .venv/bin/python -m pytest tests/ -q -p no:randomly
```

The reference-route tests are the quality bar rather than a smoke test: they
assert that measurements reproduce the recorded tables in
`fixtures/reference-routes/README.md`, which is what stops a tuning change from
quietly redefining what a mass ride is.

## Licence

MIT, across the repository. Route data derived from OpenStreetMap is a separate
matter, governed by ODbL; see the Licensing section of the plan.
