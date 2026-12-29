"""`manage.py junction_priority` - which exported junctions to rate first.

    python manage.py junction_priority --dir <work folder>

Reads `items.jsonl.gz` (`junction_export`) and writes `priority.tsv`: every junction, ranked,
with its tier (`core.junction_priority`), why, its quiet group, whether it is sent to the
raters (`rate`: tiers 1 and 2, and one representative a quiet group), its area and state, the
busiest road there, and the estimated input tokens of its record. Then the counts by tier and
by area and state, and an estimate of what each tier costs through the batch job
(`core.junction_batch`: its guesses are labelled). Read only.
"""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from django.core.management.base import BaseCommand

from core import junction_batch as jb
from core import junction_priority as jp


def _rated() -> tuple[dict[int, str], set[str]]:
    """Each rated node's junction, and the rated junctions whose facts moved since."""
    from core.models import JunctionRatedFacts, JunctionRater

    nodes = dict(
        JunctionRater.objects.filter(by_model=False)
        .values_list("node", "junction")
        .iterator(chunk_size=20000)
    )
    moved = set(JunctionRatedFacts.objects.exclude(changed="").values_list("junction", flat=True))
    return nodes, moved


def _usd(model: str, inp: float, n: int) -> float:
    price_in, _, price_read, price_out = jb.PRICES[model]
    brief = len(jb.brief()) / jb.CHARS_PER_TOKEN / jb.PER_REQUEST
    out = jb.OUT_TOKENS[("first", model)]
    return (inp * price_in + brief * n * price_read + out * n * price_out) / 1e6 * (jb.DISCOUNT)


class Command(BaseCommand):
    help = "Rank the exported junctions for rating (priority.tsv). Read only."

    def add_arguments(self, parser):
        parser.add_argument("--dir", required=True, help="the work folder (items.jsonl.gz)")

    def handle(self, *args, **options):
        folder = Path(options["dir"])
        nodes, moved = _rated()
        rows = []
        for item in jb.read_items(folder):
            tier, why = jp.tier_of(item)
            rated = {nodes[n] for n in item.get("osm_nodes") or [] if n in nodes}
            if rated and not rated & moved:
                tier, why = "skip", f"rated ({sorted(rated)[0]}), facts unchanged"
            elif rated:
                why += "; rated before, facts moved since"
            level, count = jp.busiest(item)
            size = len(json.dumps(jb.rater_view(item), separators=(",", ":")))
            rows.append(
                {
                    "junction": item["id"],
                    "tier": tier,
                    "why": why,
                    "group": jp.signature(item) if tier == "3" else "",
                    "area": item.get("area") or "",
                    "state": item.get("state") or "",
                    "busiest_level": level,
                    "busiest_count": count,
                    "opus": "yes" if jp.complex_kind(item) else "",
                    "input_tokens": round(size / jb.CHARS_PER_TOKEN),
                    "_key": jp.sort_key(item),
                }
            )
        rows.sort(key=lambda r: (jp.TIERS.index(r["tier"]), r["_key"]))
        group_ids: dict[str, str] = {}
        for row in rows:
            if row["group"]:
                first = row["group"] not in group_ids
                group_ids.setdefault(row["group"], f"Q{len(group_ids) + 1:05d}")
                row["signature"], row["group"] = row["group"], group_ids[row["group"]]
                row["rate"] = "yes" if first else ""
            else:
                row["signature"] = ""
                row["rate"] = "yes" if row["tier"] in ("1", "2") else ""
        columns = [
            "rank", "junction", "tier", "why", "rate", "group", "signature", "area", "state",
            "busiest_level", "busiest_count", "opus", "input_tokens",
        ]  # fmt: skip
        with open(folder / "priority.tsv", "w", encoding="utf-8", newline="") as out:
            writer = csv.DictWriter(out, columns, delimiter="\t", extrasaction="ignore")
            writer.writeheader()
            for rank, row in enumerate(rows, 1):
                writer.writerow(row | {"rank": rank})
        self._summary(rows)

    def _summary(self, rows: list[dict]) -> None:
        by_tier = Counter(r["tier"] for r in rows)
        sent = Counter(r["tier"] for r in rows if r["rate"])
        self.stdout.write(f"{len(rows):,} junctions ranked into priority.tsv")
        for tier in jp.TIERS:
            self.stdout.write(f"  tier {tier}: {by_tier[tier]:,} junctions, {sent[tier]:,} to rate")
        places: dict[str, Counter] = defaultdict(Counter)
        for r in rows:
            places[f"{r['area'] or '-'} / {r['state'] or '-'}"][r["tier"]] += 1
        self.stdout.write("By area / state (tiers 1, 2, 3, skip):")
        for place, n in sorted(places.items()):
            self.stdout.write(f"  {place}: " + ", ".join(f"{n[t]:,}" for t in jp.TIERS))
        self.stdout.write(
            f"Estimated first pass through Message Batches (input from the records' size at "
            f"{jb.CHARS_PER_TOKEN} characters a token; output "
            f"{jb.OUT_TOKENS[('first', jb.SONNET)]} tokens a junction on Sonnet, "
            f"{jb.OUT_TOKENS[('first', jb.OPUS)]} on Opus: both "
            "measured on the 2026-12-19 canary; reviews not included):"
        )
        for tier in ("1", "2", "3"):
            chosen = [r for r in rows if r["tier"] == tier and r["rate"]]
            usd = sum(
                _usd(jb.OPUS if r["opus"] else jb.SONNET, r["input_tokens"], 1) for r in chosen
            )
            inp = sum(r["input_tokens"] for r in chosen)
            out = sum(jb.OUT_TOKENS[("first", jb.OPUS if r["opus"] else jb.SONNET)] for r in chosen)
            self.stdout.write(
                f"  tier {tier}: {len(chosen):,} junctions, about {inp + out:,} tokens, ${usd:,.2f}"
            )
