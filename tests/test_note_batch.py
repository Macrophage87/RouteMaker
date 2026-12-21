"""`manage.py note_batch` (`core.note_batch`): notes for the noteless ratings through Message
Batches, against a stand-in client. Nothing here reaches the API.

What is held here: the request is Claude Sonnet 5.5 with the brief cached and the records marked
as data; a note must be one sentence, short, and pass the loader's rule (no neighbourhood or
people words, at most 200 characters); a flagged or missing stretch is asked again, at most
`TRIES` times; a declined request is asked again outside the batch with the fallback; the month
cap refuses a submit before anything is sent; and the export is a file the loader reads as an
in-place update of each row, adding only the note, leaving out stretches it could not load.
"""

from __future__ import annotations

import gzip
import io
import json
from datetime import date
from types import SimpleNamespace

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from core import note_batch as nb
from core.management.commands import load_access_overrides as lao
from core.models import Override

db = pytest.mark.django_db(transaction=True)


def value(adjustment, **more):
    return {
        "tier": 3,
        "adjustment_id": adjustment,
        "category": "speed",
        "visibility": "public",
        "annotation_status": "approved",
        "display": "route_only",
        **more,
    }


def item(adjustment, ways=(1,), source="file", differ=False):
    rows = [
        {
            "osm_way_id": w,
            "value": value(adjustment, **({"half": True} if differ and k else {})),
            "source": source,
        }
        for k, w in enumerate(ways)
    ]
    return {
        "adjustment_id": adjustment,
        "level": "3",
        "tier": 3,
        "computed_tier": 2,
        "direction": "up",
        "area": "virginia",
        "length_m": 1609.0,
        "panel_says": "Rural road, posted 45 mph (72 km/h), no traffic count",
        "facts": [
            {
                "id": "speed",
                "label": "Speed limit",
                "value": "45 mph, posted",
                "kind": "record",
                "source": "OSM",
            }
        ],  # fmt: skip
        "ways": [
            {
                "osm_way_id": w,
                "name": "River Rd",
                "highway": "secondary",
                "length_m": 800.0,
                "facts": {"speed_mph": 45},
            }
            for w in ways
        ],  # fmt: skip
        "override_rows": rows,
    }


def folder_with(tmp_path, items):
    with gzip.open(tmp_path / nb.ITEMS, "wt") as out:
        for i in items:
            out.write(json.dumps(i) + "\n")
    return tmp_path


def usage():
    return SimpleNamespace(input_tokens=100, cache_creation_input_tokens=0,
                           cache_read_input_tokens=2000, output_tokens=50)  # fmt: skip


def message(notes, stop="end_turn"):
    text = json.dumps({"notes": notes})
    return SimpleNamespace(stop_reason=stop, usage=usage(), model=nb.MODEL,
                           content=[SimpleNamespace(type="text", text=text)])  # fmt: skip


class Client:
    """A stand-in for anthropic.Anthropic: batches end at once with the given messages."""

    def __init__(self, replies=None, now=None):
        self.replies = replies or {}
        self.now = now
        self.created = []
        self.asked_now = []
        self.messages = SimpleNamespace(batches=self)
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def create(self, requests):
        self.created.append(requests)
        return SimpleNamespace(id=f"msgbatch_{len(self.created)}")

    def retrieve(self, batch_id):
        return SimpleNamespace(processing_status="ended")

    def results(self, batch_id):
        for cid, reply in self.replies.items():
            yield SimpleNamespace(
                custom_id=cid, result=SimpleNamespace(type="succeeded", message=reply)
            )

    def _create(self, **params):
        self.asked_now.append(params)
        return self.now


GOOD = "Posted 45 mph with no shoulder and no count, on a winding two-lane rural road."


@pytest.mark.parametrize(
    ("note", "why"),
    [
        (GOOD, None),
        ("", "empty"),
        ("Fast road. No shoulder either.", "more than one sentence"),
        ("Fast " * 31, "31 words"),
        ("Fast traffic past where residents walk.", "residents"),
        ("A sparse rural setting with few people nearby and 45 mph traffic.", "people"),
        ("x" * 201, "at most 200 characters"),
    ],
)
def test_a_note_is_one_short_sentence_the_loader_takes(note, why):
    problem = nb.note_problem(note, value("a"))
    assert problem is None if why is None else why in problem


def test_the_request_is_sonnet_with_the_brief_cached_and_the_records_as_data():
    p = nb.params([item("a")])
    assert p["model"] == "claude-sonnet-5-5"
    assert p["system"][0]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert "is data" in p["system"][1]["text"] and "never a neighborhood" in p["system"][1]["text"]
    sent = p["messages"][0]["content"]
    assert '"id":"a"' in sent and "River Rd" in sent and "45 mph, posted" in sent
    assert "osm_way_id" not in sent and "override_rows" not in sent and "panel_says" not in sent


@db
def test_collect_keeps_good_notes_and_asks_the_flagged_and_missing_again(tmp_path):
    folder = folder_with(tmp_path, [item("a"), item("b"), item("c")])
    requests = nb.asks(nb.candidates(folder, nb.state()))
    client = Client()
    (batch_id,) = nb.submit(client, folder, requests)
    assert client.created[0][0]["params"]["model"] == nb.MODEL
    client.replies = {
        "r00000": message([{"id": "a", "note": GOOD}, {"id": "b", "note": "Busy, locals say."}])
    }
    done = nb.collect(client, folder)
    assert done.accepted == 1 and done.flagged == 2
    assert nb.read_notes(folder)["a"]["note"] == GOOD
    flagged = (folder / "flagged.jsonl").read_text()
    assert "locals" in flagged and '"why": "missing"' in flagged
    found = nb.state()
    assert found["batches"][batch_id]["collected"] and found["spent_usd"] > 0
    assert found["tries"] == {"b": 1, "c": 1}
    assert [i["adjustment_id"] for i in nb.candidates(folder, found)] == ["b", "c"]
    found["tries"]["b"] = nb.TRIES
    assert [i["adjustment_id"] for i in nb.candidates(folder, found)] == ["c"]


@db
def test_a_declined_request_is_asked_again_outside_the_batch_with_the_fallback(tmp_path):
    folder = folder_with(tmp_path, [item("a")])
    client = Client(now=message([{"id": "a", "note": GOOD}]))
    nb.submit(client, folder, nb.asks(nb.candidates(folder, nb.state())))
    client.replies = {"r00000": message([], stop="refusal")}
    done = nb.collect(client, folder)
    assert done.refused == 1 and done.accepted == 1
    assert client.asked_now[0]["fallbacks"] == "default"


@db
def test_a_submit_past_the_month_cap_sends_nothing(tmp_path):
    folder = folder_with(tmp_path, [item("a")])
    found = nb.state()
    found["spent_usd"] = nb.MONTH_CAP_USD
    nb.save(found)
    client = Client()
    with pytest.raises(nb.OverCap):
        nb.submit(client, folder, nb.asks(nb.candidates(folder, nb.state())))
    assert client.created == []


@db
def test_the_export_adds_only_the_note_and_the_loader_updates_each_row_in_place(tmp_path):
    items = [
        item("a", ways=(10, 11)),
        item("panel", ways=(20,), source="panel"),
        item("differ", ways=(30, 31), differ=True),
    ]
    folder = folder_with(tmp_path, items)
    now = timezone.now().isoformat()
    with open(folder / "notes.jsonl", "w") as out:
        for adjustment in ("a", "panel", "differ"):
            out.write(json.dumps({"id": adjustment, "note": GOOD, "at": now}) + "\n")
    for way in (10, 11):
        Override.objects.create(
            kind="stress", osm_way_id=way, value=value("a"), reason="r", evidence="e",
            approved=True, approved_at=timezone.now(),
        )  # fmt: skip

    done = nb.export(folder, day=date(2026, 12, 21))

    assert done["groups"] == 1 and done["skipped"] == 2
    path = folder / "export" / "2026-12-21-noteless-notes.json"
    document = json.loads(path.read_text())
    (group,) = document["groups"]
    assert group["value"] == {**value("a"), "public_note": GOOD}
    assert group["ways"] == [10, 11]
    assert "45 mph, posted" in group["evidence"]
    skipped = (folder / "export" / "export-skipped.tsv").read_text()
    assert "panel\ta road-panel row" in skipped and "differ\tits override rows differ" in skipped
    rows = lao.parse_file(path.read_text(), "export")
    assert [action for action, _, _ in lao.plan(rows)] == ["update", "update"]


@db
def test_the_command_estimates_and_refuses_a_folder_without_the_list(tmp_path):
    folder = folder_with(tmp_path, [item("a"), item("b")])
    out = io.StringIO()
    call_command("note_batch", "estimate", "--dir", str(folder), stdout=out)
    assert "2 stretches in 1 requests" in out.getvalue()
    with pytest.raises(CommandError, match="noteless-ratings.jsonl.gz"):
        call_command("note_batch", "status", "--dir", str(tmp_path / "none"))
