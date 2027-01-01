#!/usr/bin/env python3
"""A trained model of our raters: an alternative to them, and a check on them
(docs/stress/rating-model.md).

    R=scripts/rating_model/rating_model.py
    python3 $R differ streets --pair units.jsonl.gz final.csv.gz --out DIR
    python3 $R rate streets --items units.jsonl.gz --out rated.jsonl
    python3 $R score streets --pair units.jsonl.gz final.csv.gz [--model FILE]
    python3 $R train streets --pair UNITS FINAL [--pair ...] --out FILE
    python3 $R improve streets --pair UNITS FINAL [--pair ...] --out FILE

`differ` is the check: it lists what the model and the raters put a level or more apart, for a
second, more skeptical rating. It changes no rating. DIR gets `differ.csv` (both answers, for
whoever runs the review) and `blind.jsonl` (the records alone, to hand the second rater, who must
not see either answer). Records can hold local figures we may not publish: keep DIR out of the repo.

`improve`, after each map build, learns again from every rating file it is given and writes the new
model only if it clearly beats the present one in the hidden squares: the places, about a tenth of
them all, that no model here ever learns from. PAIR is as for `train`; a map's rated-roads.jsonl.gz
(`manage.py rating_export --rated`) is given as both of its files.

The kind is `streets`, `paths` (side paths and protected lanes drawn apart from their street) or
`junctions`. Files may be .gz. Ratings are a rating run's final file: a row an id with `final` or
`level` (streets, paths), or `answer` with `cross` and `left` (junctions). Needs
lightgbm and numpy (requirements-dev.txt); the site and the map build read the first two models with
`routemaker.street_model` instead of this file.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import lzma
import math
import sys
import zlib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import features  # noqa: E402

MODELS = Path(__file__).resolve().parent / "models"
# Half steps from LTS 1 to 4.5, then 5, Avoid.
LEVELS = np.array([1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5.0])
ABSENT = len(LEVELS)  # a junction move nobody can make
# The hidden squares: a tenth of the squares half a degree (about 30 miles) wide. The share is our
# default; the size is the largest a rating run's group can spread over, on the same grid, so a
# group is wholly in or out. The map's own groups sit on another grid and can reach REACH further.
# DRAW picks which tenth: this one hides Richmond and Silver Spring, and leaves DC, Baltimore,
# Philadelphia, Pittsburgh and Norfolk to learn from. Changing it spoils every later comparison.
SQUARE, HIDDEN_IN, REACH, DRAW = 0.5, 10, 0.1, "1"
# What it costs a model to say a move exists when raters say it doesn't, or the reverse, and how
# many standard errors better a new model must be. Our defaults, unmeasured.
WRONG_MOVE, SURE = 2.0, 2.0
# How much worse a level too calm is than one too harsh, when a model is judged and when it picks a
# junction's or side path's level (for streets it brought no gain overall): our default.
TOO_CALM = 2.0
MOVES = {"streets": ("level",), "paths": ("level",), "junctions": ("cross", "left")}
# Not tuned: the pilot's first settings (2026-12-28), our default.
COMMON = {
    "objective": "multiclass",
    "num_leaves": 31,
    "min_data_in_leaf": 20,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "lambda_l2": 2,
    "seed": 1,
    "deterministic": True,
    "force_row_wise": True,
    "num_threads": 4,
    "verbose": -1,
}
SETTINGS = {
    "streets": ({"learning_rate": 0.08, "feature_fraction": 0.7}, 250),
    # Side paths are few: small trees, as the map thread's first version had (2026-12-31).
    "paths": ({"learning_rate": 0.06, "num_leaves": 7, "feature_fraction": 0.7}, 90),
    "junctions": ({"learning_rate": 0.1, "feature_fraction": 0.6}, 150),
}


def read(path: str):
    """The rows of a .jsonl or .csv file, gzipped or not."""
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as lines:
        if ".csv" in path:
            yield from csv.DictReader(lines)
        else:
            for line in lines:
                if line.strip():
                    row = json.loads(line)
                    yield features.from_map(row) if "facts" in row else row


def read_items(kind: str, path: str) -> list[dict]:
    items = list(read(path))
    if kind == "streets":
        features.add_other_stretches(items)
    return items


def hidden(item: dict, reach: float = 0.0) -> bool:
    """In a square no model learns from (or within `reach` degrees), so all can be tested there."""
    lat, lon = map(float, item["near"].split(",") if "near" in item else (item["lat"], item["lon"]))
    return any(
        zlib.crc32(f"{DRAW}:{y // SQUARE:.0f},{x // SQUARE:.0f}".encode()) % HIDDEN_IN == 0
        for y in {lat - reach, lat + reach}
        for x in {lon - reach, lon + reach}
    )


def taught(item: dict) -> bool:
    """Whether a model may learn from it: no part of it is in a hidden square."""
    return not hidden(item, REACH if item.get("kind") == features.FROM_MAP else 0.0)


def _level(value) -> float | None:
    if isinstance(value, dict):
        value = value.get("stress")
    try:
        level = float(value)
    except (TypeError, ValueError):
        return None
    return level if 1 <= level <= 5 else None


def raters(kind: str, path: str) -> dict[str, tuple]:
    """Each id's rating, a level for each move. A street with none (closed to bikes) is left out."""
    out = {}
    for row in read(path):
        if kind != "junctions":
            level = _level(row.get("final") or row.get("level"))
            if level is not None:
                out[row["id"]] = (level,)
        else:
            answer = row.get("answer") or row
            out[row["id"]] = tuple(_level(answer.get(move)) for move in MOVES[kind])
    return out


def usable(kind: str, item: dict) -> bool:
    """Streets and grouped streets (D and F), side paths (A), as trained; a junction naming a road
    for cars."""
    if kind == "streets":
        road = item.get("highway", "").removesuffix("_link") in features.ROAD_CLASS
        return item["id"][0] in "DF" and road
    if kind == "paths":
        return item["id"][0] == "A" and features.is_side_path(item)
    return features.names_crossed_road(item)


def facts(kind: str, items: list[dict]) -> np.ndarray:
    row = {"streets": features.street, "paths": features.side_path, "junctions": features.junction}
    return np.array([row[kind](item) for item in items], dtype=np.float32)


def load_pairs(kind: str, pairs: list[list[str]]) -> tuple[list[dict], list]:
    """The rated items the model can read, and their ratings."""
    items, ratings = [], []
    for items_path, ratings_path in pairs:
        rated = raters(kind, ratings_path)
        for item in read_items(kind, items_path):
            if item["id"] in rated and usable(kind, item):
                items.append(item)
                ratings.append(rated[item["id"]])
    if not items:
        raise SystemExit("FAILED: no rated item in those files that the model can read")
    return items, ratings


def train(kind: str, x: np.ndarray, ratings: list, move: int) -> str:
    import lightgbm

    own, rounds = SETTINGS[kind]
    wanted = [ABSENT if r[move] is None else round((r[move] - 1) * 2) for r in ratings]
    settings = {**COMMON, **own, "num_class": ABSENT + (kind == "junctions")}
    model = lightgbm.train(settings, lightgbm.Dataset(x, np.array(wanted)), rounds)
    return model.model_to_string()


def save(path: Path, texts: list[str]) -> None:
    path.write_bytes(lzma.compress(json.dumps(texts).encode(), preset=9))


def load(kind: str, path: str | None = None) -> list:
    import lightgbm

    data = Path(path or MODELS / f"{kind}.json.xz").read_bytes()
    return [lightgbm.Booster(model_str=text) for text in json.loads(lzma.decompress(data))]


def predict(
    models: list, x: np.ndarray, kind: str = "streets"
) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """For each move, the level of smallest expected miss (NaN: no such move), its chance, and how
    likely it is too calm: the expected miss that way, past the first half level."""
    miss = LEVELS[None, :] - LEVELS[:, None]
    out = []
    for model in models:
        # New facts are added at the end, so an older model reads the ones it knows.
        chance = model.predict(x[:, : model.num_feature()])
        present = chance[:, :ABSENT]
        lean = TOO_CALM if kind == "paths" or chance.shape[1] > ABSENT else 1
        weighed = np.where(miss > 0, lean * miss, -miss)
        level = chosen = LEVELS[np.argmin(present @ weighed.T, axis=1)]
        sure = present[np.arange(len(x)), np.searchsorted(LEVELS, level)]
        if chance.shape[1] > ABSENT:
            level = np.where(chance[:, ABSENT] < 0.5, level, np.nan)
        risk = (present * np.maximum(LEVELS[None, :] - chosen[:, None] - 0.5, 0)).sum(axis=1)
        out.append((level, sure, risk))
    return out


def gaps(kind: str, ratings: list, predicted: list, by: float) -> list[dict]:
    """The items `by` or more apart on a move, streets and moves the raters called calmer first."""
    out = []
    for i, rated in enumerate(ratings):
        for m, move in enumerate(MOVES[kind]):
            model, sure = predicted[m][0][i], predicted[m][1][i]
            if rated[m] is not None and not np.isnan(model) and abs(model - rated[m]) >= by:
                gap = {"move": move, "raters": rated[m], "model": float(model)}
                out.append({"index": i, **gap, "model_chance": round(float(sure), 2)})
    return sorted(out, key=lambda g: (g["raters"] - g["model"], -g["model_chance"]))


def score(rated: np.ndarray, model: np.ndarray) -> str:
    both = ~np.isnan(rated) & ~np.isnan(model)
    miss = (model - rated)[both]
    hard = rated[both] >= 3.5
    easy = hard & (model[both] <= 2.5)
    return (
        f"{len(miss)} rated, {100 * np.mean(np.abs(miss) <= 0.5):.1f}% within half a level, "
        f"{100 * np.mean(miss <= -1):.1f}% a level or more too calm, "
        f"{100 * np.mean(miss >= 1):.1f}% too harsh, "
        f"stressful called calm {easy.sum()} of {hard.sum()}"
    )


def run_differ(args) -> None:
    items, ratings = load_pairs(args.kind, args.pair)
    found = gaps(
        args.kind,
        ratings,
        predict(load(args.kind, args.model), facts(args.kind, items), args.kind),
        args.by,
    )
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "differ.csv").open("w", newline="", encoding="utf-8") as file:
        rows = csv.writer(file)
        rows.writerow(["id", "name", "where", "move", "raters", "model", "model_chance"])
        for gap in found:
            item = items[gap["index"]]
            where = item.get("near") or f"{item.get('lat')},{item.get('lon')}"
            tail = [gap[k] for k in ("move", "raters", "model", "model_chance")]
            rows.writerow([item["id"], item.get("name") or "", where, *tail])
    # In id order, so the order gives the second rater no hint.
    chosen = sorted({gap["index"] for gap in found}, key=lambda i: items[i]["id"])
    with (out / "blind.jsonl").open("w", encoding="utf-8") as file:
        file.writelines(json.dumps(items[i]) + "\n" for i in chosen)
    calmer = sum(gap["raters"] < gap["model"] for gap in found)
    print(
        f"{len(items)} compared, {len(chosen)} to look at again; "
        f"raters calmer in {calmer} of {len(found)} gaps"
    )


def run_rate(args) -> None:
    items = [item for item in read_items(args.kind, args.items) if usable(args.kind, item)]
    if not items:
        raise SystemExit("FAILED: no item in that file that the model can read")
    predicted = predict(load(args.kind, args.model), facts(args.kind, items), args.kind)
    with open(args.out, "w", encoding="utf-8") as file:
        for i, item in enumerate(items):
            row = {"id": item["id"], "rated_by": "model"}
            for move, (level, sure, risk) in zip(MOVES[args.kind], predicted, strict=True):
                row[move] = None if np.isnan(level[i]) else float(level[i])
                row[f"{move}_chance"] = round(float(sure[i]), 2)
                row[f"{move}_too_calm"] = round(float(risk[i]), 3)
            file.write(json.dumps(row) + "\n")
    print(f"{len(items)} rated by the model")


def run_score(args) -> None:
    items, ratings = load_pairs(args.kind, args.pair)
    predicted = predict(load(args.kind, args.model), facts(args.kind, items), args.kind)
    for m, move in enumerate(MOVES[args.kind]):
        rated = np.array([np.nan if r[m] is None else r[m] for r in ratings])
        print(f"{move}: {score(rated, predicted[m][0])}")


def learn(kind: str, pairs: list[list[str]]) -> tuple[list[str], int]:
    """A model from the ratings outside the hidden squares, and how many there were."""
    items, ratings = load_pairs(kind, pairs)
    seen = [i for i, item in enumerate(items) if taught(item)]
    x = facts(kind, [items[i] for i in seen])
    ratings = [ratings[i] for i in seen]
    return [train(kind, x, ratings, m) for m in range(len(MOVES[kind]))], len(seen)


def cost(rated: np.ndarray, model: np.ndarray) -> np.ndarray:
    """Each miss past half a level, too calm counted TOO_CALM times: lower is better."""
    miss = np.nan_to_num(model - rated)
    out = np.maximum(np.abs(miss) - 0.5, 0) * np.where(miss < 0, TOO_CALM, 1)
    return np.where(np.isnan(rated) != np.isnan(model), WRONG_MOVE, out)


def better(present: np.ndarray, new: np.ndarray) -> bool:
    """Whether the new model's misses are smaller by more than chance would explain."""
    gain = present - new
    return bool(gain.mean() > SURE * gain.std() / math.sqrt(len(gain)))


def run_train(args) -> None:
    texts, n = learn(args.kind, args.pair)
    save(Path(args.out), texts)
    print(f"trained on {n} rated {args.kind}")


def run_improve(args) -> None:
    import lightgbm

    items, ratings = load_pairs(args.kind, args.pair)
    test = [i for i, item in enumerate(items) if hidden(item)]
    if not test:
        raise SystemExit("FAILED: no rating in a hidden square, so nothing to test on")
    x = facts(args.kind, [items[i] for i in test])
    texts, n = learn(args.kind, args.pair)
    new = [lightgbm.Booster(model_str=text) for text in texts]
    costs = {}
    for name, model in (("present", load(args.kind, args.model)), ("new", new)):
        costs[name] = 0.0
        for m, (move, found) in enumerate(
            zip(MOVES[args.kind], predict(model, x, args.kind), strict=True)
        ):
            rated = np.array([np.nan if ratings[i][m] is None else ratings[i][m] for i in test])
            missed = cost(rated, found[0])
            costs[name] = costs[name] + missed
            print(f"{name} {move}: {score(rated, found[0])}, miss {missed.mean():.4f}")
    if better(costs["present"], costs["new"]):
        save(Path(args.out), texts)
        print(f"better: the new model, from {n} rated {args.kind}, is in {args.out}")
    else:
        print("no better: keep the present model; nothing was written")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, run in (
        ("differ", run_differ),
        ("rate", run_rate),
        ("score", run_score),
        ("train", run_train),
        ("improve", run_improve),
    ):
        command = commands.add_parser(name)
        command.set_defaults(run=run)
        command.add_argument("kind", choices=tuple(MOVES))
        if name == "rate":
            command.add_argument("--items", required=True)
        else:
            command.add_argument(
                "--pair", nargs=2, action="append", required=True, metavar=("ITEMS", "RATINGS")
            )
        if name != "score":
            command.add_argument("--out", required=True)
        if name != "train":
            command.add_argument("--model", help="a model file; the one in models/ by default")
        if name == "differ":
            command.add_argument("--by", type=float, default=1.0, help="levels apart (default 1)")
    args = parser.parse_args(argv)
    args.run(args)
    print("PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
