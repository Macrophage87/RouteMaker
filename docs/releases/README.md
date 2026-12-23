# Release notes for riders

One file per release tag (`v0.9.1.md`), written for riders: what's new and what's fixed, in plain
words, a few short lines, US units first with metric in brackets. When the beta deploys a tag, the
release agent has the owner's bot post that tag's file, pictures included, to the read-only
changelog channel (docs/BETA-RUNBOOK.md, "Alerts"), with a link to the full notes in the
release's pull request.
No server addresses, keys or riders' data.

**Pictures over words** (the owner, 2026-11-07: "People hate walls of text, so releases are
better as diagrams and mockups"). Show the main changes with the release's mockups, as-built
screenshots or diagrams, each on its own line where it belongs:

```markdown
- Saved routes take tags, and an Archive keeps old ones out of the way
![Tags and the Archive in My routes](images/v0.22.0/route-tags.png)
```

The files go in `images/<tag>/` beside the notes, named with letters, digits, `.`, `_` and `-`
only: PNG, JPEG, GIF or WebP, under 10 MB each
(smaller is kinder to phones; a few hundred KB is plenty). The bot posts each one as its own
message with the caption as its words and its alt text, and GitHub shows them in place. The same
rules as the words: no real ride, rider location, account or server address in a picture.

## Map releases

The owner, 2026-12-22: "for map releases post those to changelog too, as they are different from
the main set". A new map gets short notes, `maps/<build>.md` (such as
`maps/20261218T135804Z.md`), in the data pull request after its build: what riders see change.
Same rules as release notes; pictures under `maps/images/<build>/`. Once the map is live, the
beta posts them to the changelog with a link to the map's GitHub data release, and the release
links back to this file (docs/BETA-RUNBOOK.md, "Map releases").

```markdown
RouteMaker map, December 18, 2026
- The map reaches Pittsburgh, western Maryland and Harrisonburg
- Calmer ratings on the Great Allegheny Passage's road links
```

## The full notes live in the release pull request

The owner, 2026-11-08: "make sure that the release PRs have the full release notes and have the
discord post link to them". The pull request from `release/vX.Y.Z` into `main` carries the full
release notes in its description: every change in the release, grouped (riders' features, fixes,
routing and map data, operations), each with the pull request that made it. Write it before the
merge and keep it current as fixes land. The rider file here stays short.

The bot's post ends with `Full release notes: <link>`, the merged release pull request, found
through GitHub's public API. Until that pull request is merged, or if GitHub cannot be reached, the
link is this file at the tag. `discord_reports.py changelog ... --full-notes URL` names another
link, and `--full-notes ''` leaves it off.

## The documentation check, every release

Every release, patches included, gets docs reviewers before it goes to `main` (the owner,
2026-10-19). Checking only the text near each change let the pages drift (drift report,
2026-12-23), so:

- **Every page, in full.** The reviewers read every page under `frontend/public/about/` from top
  to bottom against the release branch's code, not memory or earlier notes. Split the 14 pages
  among them, one or a few pages each.
- **What changed outside the code** since the last release: map rebuilds, data loads, paused or
  stopped jobs, app store releases. A sentence about one says what is true now.
- **Promises.** Each "from the next update" or "once ..." is written with `common.next_map` or
  `common.next_release` (docs/generator/README.md), or said plainly if it has shipped.
- A page that no longer matches is fixed in its module in `docs/generator/` in the same release;
  if the page is right and the code is wrong, flag it. A new data source goes in Acknowledgements
  and `docs/SOURCES.md`.
- **A report each.** Each reviewer saves
  `/mnt/project-files/releases/vX.Y.Z/review/docs-<pages>.md`, listing every page it read in full
  and what it fixed or flagged. The release pull request names these reports.

A mismatch blocks the merge to `main` like a failing test. Rebuild with
`python3 docs/generator/build.py` and run
`pytest tests/test_about_pages.py tests/test_about_pages_build.py`.

## The simplicity lens

The simplicity reviewer, on each pull request and each release, checks taps, scrolling and walls
of text, and flags wordy new text and proposes the shorter wording (the owner, 2026-12-15: "We
don't want a novel on a routing app"). The point first, the nuance behind a tap.
