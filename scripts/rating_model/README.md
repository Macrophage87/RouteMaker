# RouteMaker's rating models

Three trained models of how stressful a street, a side path or a junction is to ride, on RouteMaker's scale: 1 (calm) to 4, then 4.5 and
Avoid, in half steps. **On the RouteMaker map they only estimate streets, side paths and junctions our AI raters
have not reached, and those say so.**

- `models/streets.json.xz`: a street's level.
- `models/paths.json.xz`: the level of a side path or protected lane drawn apart from its street.
- `models/junctions.json.xz`: the level of crossing a junction, and of turning left.
- `rating_model.py` runs them (`python3 rating_model.py --help`; needs Python 3.10 or later, lightgbm and numpy). `features.py`
  lists the facts they read. Our data downloads are not in the form it reads. Give it a whole area at once:
  a street is judged partly by its road's other stretches.

## How far to trust them

- They learned from our AI raters' levels, not from riders. The raters are Claude, an AI, with instructions that
  RouteMaker's owner calibrated on roads they know well, in DC and parts of Florida. Nobody checked the levels
  on the ground, and the models repeat the raters' mistakes.
- In places kept hidden from them, 98.2% of streets came within half a level of our raters' ratings, but 45 of 7,180
  stressful streets were called calm. Side paths: 98.7%, on only 455. Junctions are less even, from state to state.
- They learned from parts of the eastern United States only. Rate a sample yourself before using them anywhere else.
- Don't use them alone to tell anyone a road is safe.

Every test and limit:
<https://github.com/Macrophage87/RouteMaker/blob/main/docs/stress/rating-model.md>

## License

The code is MIT (LICENSE), © 2026 RouteMaker contributors. The models learned from facts in OpenStreetMap (© OpenStreetMap
contributors) and public agencies' records (credited in the data download's README), so we offer them as we do our data, under the
[ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). They hold decision rules, not road records. The training
records are not included, because some agencies' terms don't let us pass them on.
