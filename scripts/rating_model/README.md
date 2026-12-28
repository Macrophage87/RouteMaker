# RouteMaker's rating models

Two trained models of how stressful a street or a junction is to ride, on RouteMaker's scale: 1 (calm) to 4, then 4.5 and
Avoid, in half steps. **They are a check on our AI raters and rate nothing on the RouteMaker map.**

- `models/streets.json.xz`: a street's level.
- `models/junctions.json.xz`: the level of crossing a junction, and of turning left.
- `rating_model.py` runs them (`python3 rating_model.py --help`; needs Python 3.10 or later, lightgbm and numpy). `features.py`
  lists the facts they read. Our data downloads are not in the form it reads.

## How far to trust them

- They learned from our AI raters' levels, not from riders, and nobody checked the levels on the ground. They repeat the
  raters' mistakes.
- A streets model trained without eastern Pennsylvania and South Jersey came within half a level of our raters on 98.0%
  of the streets there, but called 143 of 17,215 stressful streets calm. The models here have seen those streets.
  Junctions are less even, from state to state.
- They learned from parts of the eastern United States only. Rate a sample yourself before using them anywhere else.
- Don't use them alone to tell anyone a road is safe.

Every test and limit:
<https://github.com/Macrophage87/RouteMaker/blob/main/docs/stress/rating-model.md>

## License

The code is MIT (LICENSE), © 2026 RouteMaker contributors. The models learned from facts in OpenStreetMap (© OpenStreetMap
contributors) and public agencies' records (credited in the data download's README), so we offer them as we do our data, under the
[ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). They hold decision rules, not road records. The training
records are not included, because some agencies' terms don't let us pass them on.
