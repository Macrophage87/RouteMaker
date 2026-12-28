# The rating model: an alternative to the raters, and a check on them

A small trained model that copies our AI raters is kept in `scripts/rating_model/`. **It rates nothing on the map.** The
raters stay the standard. The model is there for two uses: listing the ratings worth a second, more skeptical look, and
rating streets if raters can't be used. Each map's data release carries both models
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

`rate streets --items units.jsonl.gz --out first.jsonl` (or `rate junctions`) writes its levels. They are for us, not the
map. A suggested way to use them, not yet tried or decided:

1. Raters read the 20% of streets with the highest `_too_calm` figure, those most likely called too calm. In the pilot
   that caught 92% of those
   misses, but only 6% of the streets rated too harsh.
2. They also read any street the model calls calm and the formula stressful (the formula called fewer stressful streets
   calm, 86 against 115 of 17,182), and a random sample of the rest. If the sample is poor, they read them all.
3. Raters rate every junction. The model's doubt flagged only 30 of the 210 hard crossings it called easy.

Never train the model on its own levels.

## Improve it after each map build

The owner, 2026-12-28: "Each map build should then try to improve the model based off of the agent rerated versions."
A build on the cloud box writes `out/rated-roads.jsonl.gz`: every street our AI raters have rated, the nightly agent's
included, with its facts and level. Then, in a cloud thread, before the map's data release:

```
R=scripts/rating_model/rating_model.py; F=rated-roads.jsonl.gz
python3 $R improve streets --pair $F $F [--pair UNITS FINAL ...] --out new.json.xz
```

1. Add a `--pair` for each rating run kept in the project files. They carry local counts the map can't.
2. It learns from all of them, then tests the new model and the present one in the **hidden squares**: about a tenth of
   the map that no model learns from. It writes the new one only if its misses are smaller, too calm counted twice.
3. If it wrote one, replace `models/streets.json.xz` in a pull request, with both score lines. If not, keep the present one.

Junctions: the build doesn't list their ratings yet. After a junction rating run, `improve junctions` works the same way.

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
  miss is chosen. A junction model can also say that a move doesn't exist. The settings are our default and were never
  tuned.
- **Facts.** 45 for a street and 66 for a junction, in `features.py`, from the same records the raters read. Names and
  notes are not read. A missing count or speed is filled from the local records the raters were shown.
- **Trained on** ratings on file on 2026-12-28 outside the hidden squares: 434,387 street groups (eastern Pennsylvania and
  South Jersey twice, as the raters' records and as the map's) and 130,727 junctions, in DC, Maryland, Virginia, West
  Virginia, Delaware, Pennsylvania, South Jersey and Southwest Florida. Some outer parts of Maryland and Virginia are
  not in it yet. The files in `models/` hold the trees, not the records. Some records came from agencies whose terms
  don't let us publish them, so the training rows stay out of the repository.
- **The models kept here, in the hidden squares:** streets 98.0% within half a level of 45,905 groups, 1.5% a level or
  more too calm, 247 of 11,902 stressful streets called calm. This is the first result of `improve`: adding the map's own
  records took it from 97.8% and 270. Junctions: crossing 95.6% (19 of 873 hard ones called easy), turning left 98.1%
  (15 of 3,352).
- **Hidden squares.** A tenth of the squares a quarter degree (about 15 miles) wide, picked by a checksum of their place,
  so the same ones every time. The size and the share are our defaults, unmeasured. So is counting too calm twice.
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
- **Tested on junctions with Pennsylvania hidden:** 96.3% within half a level for crossing and 98.3% for turning left. The
  pilot hid each state in turn: crossing ranged from 84% (DC) to 96%, turning left from 92% (Florida) to 98%.
- **`score` on ratings the model was trained on flatters it.** Test it in the hidden squares (`improve` prints that), or
  train without an area and pass that file with `--model`.
- **Junctions with no road named** are skipped: the model called 1,152 hard crossings easy for want of the crossed road.
- **Not known.** How it does in New York City, most of which is as dense as the densest third of Philadelphia: rate a
  sample there with raters first. All the ratings, and the judges in the tests, are Claude models; nobody checked on
  the ground.
- **If raters read only the riskiest streets** of an area, those ratings alone are not a fair test or lesson: rate the
  random sample too, and train on both.

</details>
