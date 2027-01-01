# The rating model: an alternative to the raters, and a check on them

A small trained model that copies our AI raters is kept in `scripts/rating_model/`. The
raters stay the standard: **a level of theirs is never replaced by the model's.** It stands in for the formula on streets, side paths and at
junctions no rater has reached, tells the nightly raters which roads to read first, and lists the ratings worth a second, more
skeptical look. Each map's data release carries all three models
(`scripts/beta/data-release.sh`), with `scripts/rating_model/README.md` as their description. The owner, 2026-12-28:
"Keep the model and it's code in the repo as an
alternative and potential check", and "In the future, we could also use the model and more skeptically rate those that
differ."

```mermaid
flowchart LR
  F[A road's facts] --> R[AI raters]
  F --> M[Rating model]
  R --> D{A level or more apart?}
  M --> D
  D -->|no| K[The raters' level]
  D -->|yes, planned| S[A skeptical second rating, blind to both]
```

## Why the raters and not the model

Road data is often missing, stale or wrong. A rater can see that one fact doesn't fit the others, set it aside and say so.
The model, like a formula, takes each fact as given. The model also learns from the raters' own levels, so it can repeat
their mistakes and can't replace them. Riders read the longer version, with maps, at `/about/rating-examples.html`.

## First pass in a new area

Before raters have read a new area, the model is a better first guess than the formula, most of all at junctions:

| Within half a level, on an area hidden from the model | Model | Formula |
| --- | --- | --- |
| Streets | 97.8% | 64.6% |
| Crossing a junction | 84 to 96% | 36 to 54% |
| Turning left | 92 to 98% | 63 to 76% |

`rate streets --items units.jsonl.gz --out first.jsonl` (or `rate junctions`) writes its levels for us (the
map build puts its own estimates on streets, below). A suggested way to use them, not yet tried or decided:

1. Raters read the 20% of streets with the highest `_too_calm` figure, those most likely called too calm. In the pilot
   that caught 92% of those misses, but only 6% of the streets rated too harsh.
2. They also read any street the model calls calm and the formula stressful (the formula called fewer stressful streets
   calm, 86 against 115 of 17,182), and a random sample of the rest. If the sample is poor, they read them all.
3. Raters rate junctions as usage allows; the model fills in the rest (below).

Never train the model on its own levels.

## New and changed streets

The owner, 2026-12-31: "What about new data changes automatically get the latest machine learning model analysis
automatically, and then added to the queue?" From v0.56.0:

1. **Each map build** gives a street only the formula had rated the model's level (`pipeline.street_estimates`). The road
   panel says "estimated by our trained model", and `segment.estimate_miss` holds how far from a rater's level the model
   expects its own to be. The raters', agencies', corridor and special-case levels and the rural floor stand.
2. **Each night** the re-rate agent (docs/OPERATIONS.md) takes the changed roads, and the new streets with an expected
   miss of 0.3 or more (about the least certain tenth; our default), in one order: expected miss times length, up to a
   mile. A changed road keeps its level until a rater has read it again. The rater isn't told the model's level.

Measured on 4,133 roads re-rated on 2026-12-24 in the hidden squares. Share of the moves of a level or more found in the
first part of the queue:

| Order | First 10% | First 20% |
| --- | --- | --- |
| By what changed (before) | 51% | 60% |
| By the model, as the nightly job runs it | 90% | 95% |

Both steps give the model what the road's other stretches nearby say (its count, speed and lanes), which matters most for
a new piece with no count of its own. The state's traffic figures come later in a build, so they change only the
expected miss. On 25,000 rated, named streets of the live map in the hidden squares, as the build
gives them when it sets a level (third version of the model):

| | Within half a level | A level or more too calm |
| --- | --- | --- |
| All, without the other stretches | 97.8% | 1.4% |
| All, with them | 98.4% | 0.8% |
| 7,063 with no count, without | 96.9% | 2.5% |
| 7,063 with no count, with them | 98.1% | 1.1% |

**First pass of a new area.** When an area was rated outside the build, put the model's levels for what no rater read in
`DATA_ROOT/reference/first-pass-levels.csv.gz` (lines of `osm_way,highway,level`) before the inputs are sent. The build
uses them in place of its own while a way keeps its class, and still says "estimated by our trained model". That pass saw
local records the build doesn't have, and it covers side paths too. Raters' own levels are loaded as overrides, as always.

A trail away from streets, a sidewalk and a service road are never estimated without that file. Both images carry the model and read it in plain Python (`routemaker.street_model`), about 1.5 ms a street, so
a build of an area with a million unrated streets would take about 25 minutes more.

## Side paths

The owner, 2027-01-01: "validate and improve the model as we've done with streets and junctions then incorporate into the code
and nightly reratings". A side path or protected lane drawn apart from its street has a small model of its own,
`models/paths.json.xz`. It reads the path's tags, width and length, and the class, speed, lanes and count of the street beside it.

1. **Each map build** gives one no rater has read the model's level (`street_estimates.side_paths`), after every street's level is
   final. Before, the formula gave it 1, or 1.5 or 2 beside a road at LTS 3 or 4.
2. **Each night** the re-rate agent takes those with an expected miss of 0.2 or more (about the least certain 40%, with
   60% or more of the misses of a level; our default), most miles times expected miss first. Up to 50 a night go ahead of the changed roads, as before.

Tested against our raters, each area by a model that had not learned from it:

| | Ways | Formula | Model |
| --- | --- | --- | --- |
| Within half a level, recent rating runs | 5,184 | 93.6% | 96.3% |
| A level or more too calm | 5,184 | 3.1% | 2.6% |
| A level or more too harsh | 5,184 | 3.4% | 1.1% |
| Within half a level, groups in New York, New Jersey, Pennsylvania and New England | 709 | 91.5% | 95.3% |

Most of the gain is fewer calm paths called stressful. In the nightly order the first tenth holds 59% of the miles a level or
more wrong, against 28% in the order used before (highest level first), mostly because longer paths now come first.

A sidewalk bikes may use but that isn't signed for them keeps its own rules (`routemaker.sidewalks`), and a named trail is left
at the formula's level.

## Improve it after each map build

The owner, 2026-12-28: "Each map build should then try to improve the model based off of the agent rerated versions."
A build on the cloud box writes `out/rated-roads.jsonl.gz`: the streets from our rating runs and the nightly
agent, with their facts and levels. Then, in a cloud thread, before the map's data release:

```
R=scripts/rating_model/rating_model.py; F=rated-roads.jsonl.gz
python3 $R improve streets --pair $F $F [--pair UNITS FINAL ...] --out new.json.xz
```

1. Add a `--pair` for each rating run kept in the project files. They carry local counts the map can't.
2. It writes a new model only if it clearly beats the present one in the **hidden squares**, the tenth of the map kept out
   of training.
3. If it wrote one, replace `models/streets.json.xz` in a pull request, with both score lines. If not, keep the present one.

Side paths work the same way, with `improve paths` and `reports/rated-side-paths.jsonl` (in the build's `reports.tar`) as both
files. So do junctions, with `improve junctions` and `rated-junctions.jsonl.gz`: a fifth of the junctions our raters
have rated, by place, leaving out any whose roads' facts have changed since.

## Fill in junctions no rater has rated

Without a rating, a junction is priced by the formula. The model does better there. At the same junctions, all in places
it had not learned from:

| | Within half a level | Hard ones (3.5 or more) called easy (2.5 or less) |
| --- | --- | --- |
| Crossing, model | 96.0% | 9 of 400 |
| Crossing, formula | 72.8% | 3 of 400 |
| Turning left, model | 94.4% | 15 of 568 |
| Turning left, formula | 68.3% | 170 of 568 |

```
python3 $R rate junctions --items junctions-to-rate.jsonl.gz --out model-junctions.jsonl
python manage.py load_model_junctions model-junctions.jsonl junctions-to-rate.jsonl.gz junction-nodes.tsv
```

1. Take the two lists from a build with `--rate-areas`, or from `junction_export --unrated` on the map being served.
   Always make them fresh: nothing can tell that an old list no longer fits the map.
2. Run the second command at home, never on the beta: it needs more memory than the beta can spare, and a load there makes
   the beta refuse home's next ratings as older. It says what it would load. `--confirm` loads it, on the owner's go: it
   changes riders' routes.
3. Run `manage.py mark_all_way_stops --again`, then ship with `--junction-ratings` (docs/BETA-RUNBOOK.md, "New data only").
4. Do all of this again after each map build, and after `load_junction_raters`, which clears the estimates.

A rater's rating is never replaced, and an estimated junction still counts as unrated, so raters can take it later. A rater's
rating within reach also comes before an estimate on a route. The junction's card says "Estimated by our trained model";
on a route's charts its mark is hollow. The map's dots don't tell the two apart.

## Run the check

```
python3 scripts/rating_model/rating_model.py differ streets --pair units.jsonl.gz final-by-group.csv.gz --out DIR
```

1. `DIR/differ.csv` lists every rating a level or more from the model's, with those the raters called calmer first.
2. Give `DIR/blind.jsonl` to a second rater with the usual brief and a skeptical note. It holds the records alone: a
   rater who sees either answer tends to agree with it.
3. Settle what still differs as a rating run settles any disagreement. Never load the model's level as the answer.

On Pennsylvania and South Jersey, hidden from the model, it lists 1,056 of 47,055 street groups (2.2%). In an earlier
blind test of 110 gaps, before the model was given local counts, new raters sided with the raters 83 times, the model 9
and neither 18. So expect most second looks to confirm the rating.

<details><summary>Full reasoning, tests and limits (for review)</summary>

- **Method.** Gradient-boosted decision trees (LightGBM), one model for streets and one each for crossing a junction and
  turning left. Each gives a chance for every level, half steps and Avoid included; the level with the smallest expected
  miss is chosen, and for a junction a level too calm counts twice (our default; on streets that brought more harsh
  misses and no gain overall). A junction model can also say that a move doesn't exist. The settings are our default and
  were never tuned.
- **The side path model** (2027-01-01) has 22 facts and 90 rounds of 7-leaf trees. The first version, made for the Virginia to
  Maine first pass, learned from rating runs' groups, each several ways read together. On single ways, as a build asks, it did no
  better than the formula: 93.8% of the same 5,184 ways (some of which it had learned from), against 93.6%. This version learned from 4,493 ways
  of the live map and 3,418 groups, outside the hidden squares. In those squares it gets 98.7% of 455 ways, the formula 97.1%.
  A level too calm counts twice when it picks, as at junctions: with no lean it called 3.8% too calm, not 2.6%.
  The beside street's level, driveways a mile, homes and jobs nearby brought no gain, so they are left out.
- **Left out of it:** the 9,032 ways read in the November 2026 runs over DC, Maryland and Virginia. Beside the same level of street
  those raters put a path about a quarter of a level higher than every run since, so the model sits a little calmer than the
  ratings around DC: a level or more too calm on 6.3% of their 1,508 in the hidden squares.
- **Stressful side paths are rare** (3 to 4): 44 of the 5,184, and the model called 40 of them 2 or less. Only raters find those.
- **Facts.** 55 for a street and 86 for a junction, in `features.py`, from the same records the raters read. Notes are not
  read, and names only to find a road's other stretches within about 8 miles: their middle count and speed, and most lanes. So give
  it every group of an area at once. A missing count or speed is filled from the local records the raters were shown.
- **Trained on** ratings outside the hidden squares: 244,079 street groups and 115,135 junctions (on file 2027-01-01), in
  DC, Maryland, Virginia, West Virginia, Delaware, Pennsylvania, New Jersey, New York, New England and Southwest Florida. Some outer parts of
  Maryland and Virginia are not in it yet. The files in `models/` hold the trees, not the records. Some records came
  from agencies whose terms don't let us publish them, so the training rows stay out of the repository.
- **The models kept here, in the hidden squares:** streets 98.2% within half a level of the older areas' 20,387 groups, 0.7% a
  level or more too calm, 45 of 7,180 stressful streets called calm; 98.5% of 2,338 in New England and upstate New York
  (4 of 443). All areas together, crossing a junction 97.7% of 4,834 (7 of 1,058 hard ones called easy), turning left 98.2% of
  9,527 (14 of 3,336). None of these squares is in New York City.
- **The fifth versions** (2027-01-01) also learned from what our raters read in New England and the rest of New York: 18,266
  street groups and 2,119 junctions outside the hidden squares. Each half of an area was tested by a model that had learned
  from the other half. Most of these groups are ones the earlier version was least sure of:

  | Within half a level | Fourth version | Fifth version | Stressful called calm, before and after |
  | --- | --- | --- | --- |
  | Streets, upstate New York (5,799) | 95.8% | 97.7% | 12 and 12 of 640 |
  | Streets, Connecticut, Rhode Island, lower Hudson (3,951) | 95.2% | 97.4% | 40 and 24 of 659 |
  | Streets, Massachusetts (6,813) | 94.1% | 97.1% | 48 and 19 of 1,946 |
  | Streets, Vermont, New Hampshire, Maine (4,041) | 96.8% | 97.1% | 28 and 21 of 949 |
  | Crossing, upstate New York | 80.1% | 96.7% | 1 and 1 of 8 |
  | Turning left, upstate New York | 90.8% | 99.2% | 1 and 0 of 27 |
  | Crossing, New England | 93.1% | 94.9% | 6 and 6 of 43 |
  | Turning left, New England | 90.2% | 98.2% | 4 and 3 of 94 |

  In the older areas' hidden squares streets do not change (-0.1 standard errors). In the new areas' the gain is 9.2. Junctions
  gain 2.5 standard errors over all hidden squares, 0.6 in the older areas', so they pass our rule only with the new areas.
  We kept these versions for the new areas.
- **First pass on the new areas:** before it learned from an area, the model was within half a level of the raters on 98.8%
  to 99.7% of 600 random streets in each of the four.
- **The fourth versions** (2026-12-31) also learned from what our raters read in New York City: 3,617 street groups and
  1,363 junctions. The street model now also reads, from a rating run's local records, a street's width between the curbs, how many
  sides have parking, and the bike lane the city lists. The third version was too harsh
  on avenues with a protected lane, and too calm at the city's riskier junctions. Each half of the city was tested
  by a model that had learned from the other half:

  | Within half a level, New York City | Third version | Fourth version | Fourth, without those three facts |
  | --- | --- | --- | --- |
  | Random other streets (700) | 98.3% | 98.7% | 98.3% |
  | Risky streets (2,118) | 80.1% | 94.2% | 92.3% |
  | Their stressful streets called calm | 26 of 260 | 15 of 260 | 18 of 260 |
  | Crossing (mostly risky junctions) | 85.5% | 97.9% | |
  | Turning left | 89.9% | 97.2% | |
  | Hard left turns called easy | 24 of 358 | 2 of 358 | |

  A map build doesn't have those facts, so the model learned each of the city's streets twice, with and without them.
  Learned only with them, it got 95.4% of the risky streets with the facts but 83.6% without.

  In the older areas' hidden squares nothing changes: -0.2 standard errors for streets, -0.4 for crossing and -0.1 for
  turning left. So our usual rule is not met, and we kept these versions for New York City.
- **The third versions** (2026-12-31) also learned from what our raters read in New York City's suburbs (Long Island,
  northern New Jersey, the lower Hudson) and from more junctions in northern Pennsylvania. Outside the hidden squares
  that is 7,013 street groups and 7,011 junctions. For a street with no count, the state's traffic figure now stands in,
  also when judging the road's other stretches, unless it is marked as an area's average (Pennsylvania's and South
  Jersey's in the training records carry no such mark). **We kept these versions for the gain in the new areas.** Each
  half of an area was tested by a model that had learned from the other half:

  | Within half a level | Second version | Third version |
  | --- | --- | --- |
  | Risky streets, New York City's suburbs | 95.0% | 97.6% |
  | Their stressful streets called calm | 75 of 1,179 | 25 of 1,179 |
  | Crossing, New York City's suburbs | 90.1% | 95.3% |
  | Turning left, New York City's suburbs | 88.5% | 96.8% |
  | Crossing, northern Pennsylvania | 82.5% | 98.6% |
  | Turning left, northern Pennsylvania | 80.5% | 98.7% |

  In the older areas' hidden squares the gain is 1.6 standard errors for streets, -1.6 for crossing and -0.6 for turning
  left. Our rule asks for two: streets fail it, and junctions pass only with the new areas' hidden squares (2.4 and 9.1).
  The suburbs' own 345 hidden streets show no gain (96.5% both).
- **First pass on New York City's suburbs:** before it learned from any of them, the second street version was within half
  a level of the raters on 99.4% of 700 random streets.
- **The street model's second version** (2026-12-31) also learned from 2,539 street groups our raters read in northern Pennsylvania (the
  riskiest, and a random sample), and reads what a road's other stretches say. On the same 20,042 hidden groups, first version to second:
  97.7% to 98.2% within half a level, 79 to 43 stressful streets called calm. The gain is 6.4 standard errors; retraining alone
  gave 2.4. (Earlier figures here used 24,476 hidden groups: they counted a second copy of eastern Pennsylvania, from the map.) Most of the stressful streets it now gets right are short stretches with no count of their own.
- **Still weak:** a busy road's stretch with a count far too low for it. Of 123 rated 3 or more, 91.9% are within half a level (89.4%
  before). Raters set such counts aside.
- **First pass on a new area, northern Pennsylvania:** before it learned from any of them, the first version was within half a level of
  the raters on 98.9% of the 700 random streets.
- **First try of `improve`,** with the map's own copy of the eastern Pennsylvania and South Jersey ratings: no clear gain
  (stressful streets called calm 70, against 74), so the present model stayed. That copy held no new ratings.
- **Hidden squares.** A tenth of the squares half a degree (about 30 miles) wide, always the same ones. They hold
  Richmond and Silver Spring; DC, Baltimore, Philadelphia, Pittsburgh and Norfolk are left to learn from. The size is
  the widest a rating run's group spreads, so hardly any road is on both sides (54 of 6,310 checked). The share,
  counting too calm twice, a wrong "no such move" as two levels, and asking for a gain of two standard errors are our
  defaults, unmeasured.
- **The junction model's second version** (2026-12-28) also reads who has the stop sign or signal, the lanes to cross, the
  crosswalk's markings and what the quieter roads are; leans cautious when unsure; and learns only from junctions that
  name a road. Hiding Florida, Maryland, and Virginia with DC in turn (the tests it was chosen on), then Pennsylvania
  (run after):

  | | First version | Second version |
  | --- | --- | --- |
  | Crossing, the three | 92.1% | 95.5% |
  | Crossing, Florida | 92.0% | 92.9% |
  | Turning left, the three | 96.1% | 97.8% |
  | Hard crossings called easy | 130 of 5,934 | 45 of 5,954 |
  | Hard left turns called easy | 139 of 21,957 | 100 of 21,914 |
  | Crossing, Pennsylvania | 96.0% | 97.6% |
  | Turning left, Pennsylvania | 98.4% | 97.9% |
  | Pennsylvania's hard crossings called easy | 67 of 1,569 | 16 of 1,567 |
  | Pennsylvania's hard left turns called easy | 27 of 9,149 | 6 of 9,148 |

  In Florida, where the first version called more hard crossings easy than the formula, the two are now level: 23 and 21
  of 1,736. It is a little harsher there: 5.8% of crossings a level or more too stressful, against 4.7%.
- **Junctions left to the formula.** One that names no road; riding along the busiest road, which the model doesn't rate;
  and a move the model says nobody can make. Waits stay the delay model's.
- **Copies.** Many quiet junctions carry the rating of one read for a whole group, so some of what the junction model
  learns from was not read one by one.
- **The map's records say less** than a rating run's: no local counts, turn lanes or who gave the lane count.
- **The tests below** used earlier models, each trained without the area it was tested on.
- **Tested on streets it had not seen** (trained without them): Pennsylvania outside the already mapped west,
  and South Jersey, against the final ratings, 97.8% within half a level (96.2% in the pilot before local counts and
  speeds were filled in, a change made after seeing
  these misses, so confirm it on a new area), 1.3% a level or more too calm, and 132 of 17,215 stressful streets
  called calm.
- **DC and Baltimore** (67,766 street groups, with central Maryland and Northern Virginia) were added later that day, from
  the ratings and facts on the December 23 map. With the same Pennsylvania and South Jersey streets hidden, adding them
  helped Philadelphia most:

  | Within half a level | Street groups | Before | After |
  | --- | --- | --- | --- |
  | All the hidden streets | 47,055 | 97.8% | 98.0% |
  | Philadelphia | 4,396 | 96.2% | 97.7% |
  | 8,000 or more homes a square mile | 1,628 | 94.8% | 97.6% |
  | Protected bike lanes | 152 | 64.5% | 98.7% |

  Nearly all the dense and protected-lane groups are in Philadelphia. One figure got slightly worse: stressful streets
  called calm went from 132 to 143 of 17,215. Against the final ratings, reading the 20% most likely too calm catches
  87% of those misses (88% before). The other test results on this page are from before the addition.
- **The first junction version, with Pennsylvania hidden:** 96.3% within half a level for crossing and 98.3% for turning
  left. The pilot hid each state in turn: crossing ranged from 84% (DC) to 96%, turning left from 92% (Florida) to 98%.
- **`score` on ratings the model was trained on flatters it.** Test it in the hidden squares (`improve` prints that), or
  train without an area and pass that file with `--model`.
- **Junctions with no road named** are skipped: the model called 1,152 hard crossings easy for want of the crossed road.
- **Who the raters are.** All the ratings, and the judges in the tests, are Claude models, so agreement with them is not
  proof. The owner calibrated the raters' instructions on roads they know well, in DC and parts of Florida. Nobody
  checked the levels on the ground.
- **If raters read only the riskiest streets** of an area, those ratings alone are not a fair test or lesson: rate the
  random sample too, and train on both.

</details>
