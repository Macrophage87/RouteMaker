# Releasing

The whole procedure for a release, on one page (the owner, 2026-11-28, "Streamline the release
procedure"). A normal release takes about an hour. The owner is asked once.

## The owner's part

- **One go**, on a card at the start: merge, tag and ship vX.Y.Z, with the code now and the map
  later (a release held only for `lua/` or `valhalla/vendor/`), or with the map, or hold. That
  answer covers the merge to main, the tag and the agent's deploy. It lapses if a reviewer calls a hold or a fix changes what the release does; then ask
  again.
- **One pasted line** only when the beta agent holds the release: the `ship-held` line its report
  gives (below). Map swaps and anything with sudo stay his.

## The steps

1. **Start.** `python3 scripts/bump_version.py X.Y.Z` on the release branch; it also rebuilds the
   help pages for X.Y.Z, so commit them with the version. If main has commits
   the branch lacks, merge main in. Open the release pull request into main as a draft now: CI
   runs on the release branch from here, and each push replaces the run still going. Post the go
   card.
2. **Review, while CI runs.** Make the next release branch from this one, then label the release
   pull request `in-review`: from here only the reviewers' fixes go in, labelled `review-fix`;
   everything else targets the next branch. Reviewer agents, one per lens: correctness, ops, spec, scope,
   tests, a11y, simplicity (it flags wordy new text and proposes the shorter wording) and docs,
   patches included (the owner, 2026-11-28: "One reviewer per lens is better. The cost isn't
   huge"). The docs lens is several reviewers, the 14 help pages split among them, each saving a report
   (docs/releases/README.md, "The documentation check"). The release pull request names them.
   The tests and a11y reviewers run `npm run build` and the browser check when `frontend/src`
   changed; the tests reviewer also runs the made-up rides, `node scripts/rides/rideTest.mjs`
   (scripts/rides/README.md; `--live` only as a report). A fix is re-checked by the reviewer that asked for it, on the fix's diff only. Give
   the reviewers the known-deferred list so they don't report it again. The ops reviewer has any
   new or changed job, cache or data format run at the beta's memory and data size before the
   merge, and reports the peak.
   **Card check**, part of the simplicity lens (the owner, 2026-12-24: "Have this also be a release
   check for simplicity and clarity"). Read every card, sheet, popup and dialog on a 390 px phone,
   not only the changed ones, against "Text on cards" below. Each miss gets the shorter wording.
   An action that looks like a link is a miss too ("Buttons and links" below), here and on every pull request.
   **Bug screen** (the owner, 2026-12-23: "also do a bug test screen on each release"). About six
   agents split the code changed since the last tag by area, and read each changed file whole with
   its callers. Each proves a bug by running the real code (a script, a rendered page, a fake
   feed), then argues against it. A second agent writes the failing test before the fix, and drops
   what it cannot make fail. One agent builds the page and drives it in a browser: plan, open a
   link and a GPX file, save, load, start a ride. A crash, lost data or an unsafe route holds the
   release; the rest goes to the next one.
   **Battery panel** (the owner, 2026-12-25: "another panel for each release would be battery
   efficiency. It's pretty good, but i'm always looking for more efficiency there"). Two agents:
   one reads the release's changes for anything that uses more of a phone's battery (GPS, map
   redraws, timers, network calls, wake locks, animation); the other looks across the whole app
   for savings, starting with Ride with the screen on. Each measures where it can: redraws, timers
   or requests over the same simulated ride, on this version and the last. Unexplained extra drain
   holds the release; savings go to the next one.
3. **Local checks before each push** (for a pull request, `merge_pr.py` runs the quick ones): `ruff check src tests scripts mcp`, `ruff format --check src
   tests scripts mcp`, `npm test` and `npm run build` in `frontend/` if it changed, and pytest for
   the areas touched. The full suites, browser and a11y included, are CI's run on the release
   branch; don't repeat them locally.
4. **Notes, before the last push:** `docs/releases/vX.Y.Z.md` for riders (short, pictures first),
   the full notes in the pull request's description, the about pages rebuilt with
   `python3 docs/generator/build.py` after any later page change. A
   deploy step the beta needs goes in the pull request too, never in docs/OPERATIONS.md.
5. **Merge, once CI is green and the go is in.** If the go said code first, add the `code-first`
   label to the pull request. Then merge the release pull request with a merge commit (main takes
   changes only through a pull request, so a fast-forward push is refused). The merge commit has
   the tested head's tree, and the Release workflow and the agent take the head's `test` and
   `a11y` for it (`cd_logic.py merged-pr`). If main has moved, merge main into the branch and let
   CI pass first. The Release workflow then builds the api image, tests and builds the front end, and makes the tag by itself
   (`.github/workflows/release.yml`); nothing waits for approval in GitHub. It runs only on the
   push that bumps the version, so if that run fails, run it by hand (Actions, Release, Run
   workflow, on main).
6. **Beta.** The agent deploys the tag on its next pass (about 10 minutes): it pulls what the
   workflow built (v0.51.0's front end is still built on the server, about 45 minutes). The release notes
   post to Discord by themselves. If it holds the tag, its report names the one line to send the
   owner: `auto-release.sh ship-held vX.Y.Z` with `--map RUN_URL`, `--no-map` or `--accept` as it
   says. No dry run first: ship-held makes every check before it changes anything. No tmux
   needed, except with `--map`: a dropped connection never leaves the site down, but with `--map`
   it rolls the deploy back (docs/BETA-RUNBOOK.md, ship-held).
   **Then try it.** Once the beta serves the new version, one agent does "The try-out" below.
   Then "Clean up the beta".
7. **A map.** A mistake on some of its roads does not stop it: spot fix it on the machine serving
   the map, the home PC or the beta (docs/OPERATIONS.md, "A mistake found in a finished map: stop, or
   spot fix"). The data pull request that follows a map build adds the
   map's notes, `docs/releases/maps/<build>.md` (docs/releases/README.md, "Map releases"). Once that release
   is deployed and the map is live on the beta, the agent publishes the map's data release on
   GitHub and posts the notes to the changelog, linked to each other, then gives the data release a DOI on Zenodo
   (docs/BETA-RUNBOOK.md, "Map releases").
8. **After.** Merge main into the next release branch. After a map build, try to improve the rating model from it
   (docs/stress/rating-model.md, "Improve it after each map build"). Once a map
   swap on the beta is confirmed (or in the release itself, when its map ships with it), raise `MAP_RELEASE` in `docs/generator/common.py` (or set
   `DOCS_MAP_RELEASE`) to that map's release and rebuild the help pages, so "From the next map
   update" sentences it carries are said plainly.

## Merging a pull request into the release branch

`python3 scripts/merge_pr.py NUMBER`, on a clean checkout of its branch, after its one review. The
reviewer reads both answers in the description: was it tried, and is another place that uses or
states it missing?

## A test that fails, then passes on a re-run

Re-run it once and name it in the release pull request. The second time, on any branch, it is a
bug: ask what a rider would see, then fix the app or the test.

## The try-out, after each deploy

One agent uses the beta at 390 px wide, as a rider would, and does the release's new features and
these ten:

1. Go: route to a grocery store, and start the ride with a simulated location.
2. Plan: a route with a stop and a via point; undo, then redo.
3. Change ride type and two settings, copy the link, and open it in a fresh window: same route,
   same settings.
4. Save that route, reload, open it, then archive it (signed in, if a test sign-in is there).
5. Download the GPX and open it again.
6. Bike and Metro, with a transfer.
7. Routes in Virginia, Pittsburgh and, where it is served, Southwest Florida.
8. A route through a closure: the warning, and the way round.
9. The map: stress colors, topo lines and closures together, from the whole region to one street.
10. The same route in Spanish and in metric.

It archives every route it made and saves
`/mnt/project-files/releases/vX.Y.Z/review/try-out.md`: what it did, what it saw, what it couldn't
try. A rider-facing bug goes into the next release, or a patch if it is serious.

## Clean up the beta, after each try-out

The owner, 2026-12-27: "make sure to delete anything that isn't needed on beta after it ships. It
should have a cleanup step." After the try-out passes, the owner is happy and one nightly backup
has run, he pastes a page of its own to the Claude on the beta. Never part of the install.

- **Goes:** graph builds no `current` or `previous` link names, the map's download, databases left
  from an earlier swap, RouteMaker's images older than the last release.
- **Stays:** the live map and one step back, every backup and Docker volume, and other projects'
  things. No `prune` commands.
- It lists first and deletes only that list, after the smoke tests; sudo is one line of the owner's.
- S3 is cheaper than the beta's drive, but its bucket deletes a map run after 14 days. Lengthen
  that rule first if an old map must be kept.

Start from the last release's page, `/mnt/project-files/releases/vX.Y.Z/review/cleanup-step.md`.

## Is it working?

Each release adds a line to `/mnt/project-files/releases/release-log.md`: did the first CI run pass,
and which bugs found after shipping came in with that release. Over v0.48.0 to v0.52.0 the goals
are four first runs in five, and at most one such bug.

## Commands the owner runs

A reviewer agent checks a command block written for this release before the owner gets it. A
script in the repository run with its documented arguments (`ship-held`, `rollback`,
`import-result.sh`) is already reviewed and tested, so it goes as it is. Each line is its own
copyable box.

## What stays, and why

- The owner's go before main: a tag is never moved, and a tag deploys to the beta he rides on.
- The agent's database snapshot before a migration, with automatic rollback: protects beta's data.
- The image provenance check: only an image, and only a front end, that the Release workflow built
  from the tagged commit goes on the beta.
- `test` and `a11y` green on the exact tree: it is the one full test of the release.
- One reviewer on every pull request into the release branch, and the merge script.

## Text on cards

What a card, sheet, popup or dialog says to a rider (the owner, 2026-12-24: "People prefer brevity
and not giant walls of text. Ordered lines over paragraphs like numbers too"):

1. The fact that changes what the rider does comes first.
2. One fact a line. Numbers are a label and a value, never several in a sentence; steps are numbered.
3. About 8 words a line and 5 lines before anything folded.
4. Nothing repeats the heading, a button, the picture or another line.
5. Explanations sit behind the card's (i) or Details. No new control just to hold text.
6. Never cut or folded: closed, no bikes, walk your bike, elevator out, ice, storms, Avoid, dates,
   live or scheduled, counted or estimated. Privacy and license lines keep their exact meaning.
   On a road closed to bikes, the level (Avoid too) and its facts do fold: the closure and warnings lead.
7. A screen reader hears everything the screen shows.
8. A changed Go or Ride phrase is changed in all 20 languages.
9. An agency's notice and a rater's reason are quoted, never reworded.

## Buttons and links

The owner's rule of 2026-12-27 (quoted in CLAUDE.md):

1. Whatever does something in the app looks like a button. Blue or underlined text only goes to another
   page or site.
2. The main action is filled. The one beside it is `className="secondary"`.
3. An action in a line of words, or one of many in a list, is `className="link"`: despite its name, the
   app's quiet button, a thin outline in the text's color. It keeps many together light.
4. No outline needed: an icon, a list row that opens, a line with an arrow that unfolds.
