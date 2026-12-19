"""Junction ratings through the Claude API (core.junction_batch, core.junction_priority; the
owner, 2026-12-19). The client is a stand-in: nothing here reaches the network."""

from __future__ import annotations

import csv
import gzip
import io
import json
from contextlib import redirect_stdout
from types import SimpleNamespace

import pytest
from django.contrib.gis.geos import Point
from django.core.management import call_command

from core import junction_batch as jb
from core import junction_priority as jp
from core.models import BikeshareFeedCache, JunctionRater

db = pytest.mark.django_db(transaction=True)


def arm(way, cls="residential", level=1.5, bikes=True, aadt=None, **more):
    return {"osm_way": way, "class": cls, "level": level, "open_to_bikes": bikes, "aadt": aadt,
            "name": f"road {way}", "bearing": 0, **more}  # fmt: skip


def item(junction="j1", legs=None, **flags):
    legs = legs or [[arm(1, "primary", 3.5, aadt=20000)], [arm(2)]]
    return {
        "id": junction,
        "lon": -77.0,
        "lat": 39.0,
        "osm_nodes": [int(junction[1:])],
        "state": "VA",
        "flags": flags,
        "control": {"traffic_signals": False, "node_tags": None},
        "legs": [
            {"leg": f"leg {k}", "divided": False, "arms": arms} for k, arms in enumerate(legs)
        ],
        "gap_wait_s": 30,
    }


# --- Priority ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("legs", "flags", "tier"),
    [
        ([[arm(1, "primary", 4.0)], [arm(2, "secondary", 4.5)]], {}, "skip"),
        ([[arm(1, "footway", 1.0)], [arm(2, "path", 1.0)]], {}, "skip"),
        ([[arm(1, "primary", 3.5)], [arm(2, "residential", 1.5)]], {}, "1"),
        # A calm path meeting two hard roads is ridden: not the 4+ skip.
        ([[arm(1, "primary", 4.0)], [arm(2, "primary", 4.5)], [arm(3, "path", 1.0)]], {}, "1"),
        ([[arm(1, "primary", 3.0)], [arm(2, "secondary", 3.5)]], {}, "2"),
        ([[arm(1, "primary", 4.0)], [arm(2, "primary", 4.0)]], {"slip_or_link_leg": True}, "skip"),
        ([[arm(1, "primary", 3.0)], [arm(2, "motorway_link", None, bikes=False)]],
         {"ramp_meets_surface": True}, "1"),
        ([[arm(1, "residential", 2.0)], [arm(2, "residential", 1.5)]], {}, "3"),
    ],
)  # fmt: skip
def test_tiers(legs, flags, tier):
    assert jp.tier_of(item(legs=legs, **flags))[0] == tier


def test_quiet_junctions_alike_share_a_signature_and_unlike_ones_do_not():
    quiet = [[arm(1, "residential", 1.5, speed_mph=25)], [arm(2, "residential", 1.0)]]
    other = [[arm(1, "residential", 2.0, speed_mph=25)], [arm(2, "residential", 1.0)]]
    assert jp.signature(item("j1", quiet)) == jp.signature(item("j2", quiet))
    assert jp.signature(item("j1", quiet)) != jp.signature(item("j3", other))


def test_the_busiest_road_comes_first_within_a_tier():
    busy = item("j1", [[arm(1, "primary", 3.5, aadt=30000)], [arm(2)]])
    less = item("j2", [[arm(1, "primary", 3.5, aadt=9000)], [arm(2)]])
    worst = item("j3", [[arm(1, "primary", 4.0, aadt=5000)], [arm(2)]])
    order = sorted([less, busy, worst], key=jp.sort_key)
    assert [i["id"] for i in order] == ["j3", "j1", "j2"]


def _folder(tmp_path, items):
    with gzip.open(tmp_path / "items.jsonl.gz", "wt") as out:
        for i in items:
            out.write(json.dumps(i) + "\n")
    with open(tmp_path / "junction-nodes.tsv", "w") as out:
        out.write("junction\tnode\tlon\tlat\n")
        for i in items:
            for n in i["osm_nodes"]:
                out.write(f"{i['id']}\t{n}\t-77.0\t39.0\n")
    return tmp_path


@db
def test_the_priority_list_skips_rated_junctions_whose_facts_held(tmp_path):
    quiet = [[arm(1, "residential", 1.5)], [arm(2, "residential", 1.0)]]
    folder = _folder(
        tmp_path,
        [item("j1"), item("j2"), item("j3", quiet), item("j4", quiet),
         item("j5", [[arm(1, "primary", 4.0)], [arm(2, "primary", 4.5)]])],
    )  # fmt: skip
    JunctionRater.objects.create(junction="jold", node=2, location=Point(-77, 39), cross_stress=2)
    with redirect_stdout(io.StringIO()):
        call_command("junction_priority", "--dir", str(folder), stdout=io.StringIO())
    rows = {r["junction"]: r for r in jb.read_priority(folder)}
    assert rows["j1"]["tier"] == "1" and rows["j1"]["rate"] == "yes"
    assert rows["j2"]["tier"] == "skip" and "facts unchanged" in rows["j2"]["why"]
    assert rows["j5"]["tier"] == "skip"
    # One representative a quiet group.
    assert rows["j3"]["group"] == rows["j4"]["group"]
    assert [rows["j3"]["rate"], rows["j4"]["rate"]].count("yes") == 1


# --- Requests ------------------------------------------------------------------------------------


def test_a_request_caches_the_brief_for_an_hour_and_asks_for_the_schema():
    request = jb.params(jb.SONNET, "first", [item("j1"), item("j2")])
    brief, task = request["system"]
    assert brief["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert "Rating junctions for a rider" in brief["text"]
    assert "cache_control" not in task and "data" in task["text"]
    assert request["output_config"]["format"]["schema"] == jb.SCHEMA
    content = request["messages"][0]["content"]
    assert content.startswith("<junctions>") and '"id":"j1"' in content
    # Places and way ids decide nothing and are not sent, nor facts that are null or false;
    # a bearing of 0 (due north) is kept.
    assert '"lon"' not in content and '"osm_way"' not in content
    assert '"node_tags"' not in content and '"bearing":0' in content


def test_complex_kinds_go_to_opus_and_requests_hold_one_model(tmp_path):
    folder = _folder(tmp_path, [item(f"j{k}") for k in range(1, 4)] +
                     [item("j9", ramp_meets_surface=True)])  # fmt: skip
    chosen = jb.candidates(folder, "first", {"batches": {}, "tries": {}}, {})
    requests = jb.asks(chosen, "first", per_request=2)
    assert [(r.model, r.ids) for r in requests] == [
        (jb.SONNET, ["j1", "j2"]), (jb.SONNET, ["j3"]), (jb.OPUS, ["j9"]),
    ]  # fmt: skip
    limited = jb.candidates(folder, "first", {"batches": {}, "tries": {}}, {}, limit=2)
    assert [i["id"] for _, i, _ in limited] == ["j1", "j2"]


def test_an_answer_is_checked_against_the_ids_sent():
    move = {"stress": 2.5, "delay_s": 20}
    text = json.dumps(
        {
            "junctions": [
                {"id": "j1", "cross": move, "left": None, "along": move, "why": "ok"},
                {"id": "j2", "cross": {"stress": 2.3, "delay_s": 5}, "left": None, "along": None,
                 "why": "not a half step"},
                {"id": "j7", "cross": move, "left": None, "along": None, "why": "not sent"},
                {"id": "j4", "cross": None, "left": None, "along": None, "why": "nothing"},
            ]
        }
    )  # fmt: skip
    good, again = jb.check(text, ["j1", "j2", "j3", "j4"])
    assert list(good) == ["j1"] and good["j1"]["left"] is None
    assert again == {"j2", "j3", "j4"}
    assert jb.check("not json", ["j1"]) == ({}, {"j1"})


# --- Batches, with a stand-in client ------------------------------------------------------------


def usage(inp=100, out=50):
    return SimpleNamespace(input_tokens=inp, cache_creation_input_tokens=0,
                           cache_read_input_tokens=2000, output_tokens=out)  # fmt: skip


def message(rows, stop="end_turn"):
    text = json.dumps({"junctions": rows})
    return SimpleNamespace(stop_reason=stop, usage=usage(),
                           content=[SimpleNamespace(type="text", text=text)])  # fmt: skip


def answer(junction, stress=2.0):
    move = {"stress": stress, "delay_s": 15}
    return {"id": junction, "cross": move, "left": move, "along": None, "why": "why"}


class Client:
    """A stand-in for anthropic.Anthropic: batches end at once with the given messages."""

    def __init__(self, replies=None, now=None):
        self.replies = replies or {}
        self.now = now
        self.created = []
        self.asked_now = []
        self.messages = SimpleNamespace(batches=self, count_tokens=None)
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def create(self, requests):
        self.created.append(requests)
        return SimpleNamespace(id=f"msgbatch_{len(self.created)}")

    def retrieve(self, batch_id):
        return SimpleNamespace(processing_status="ended")

    def results(self, batch_id):
        for cid, reply in self.replies.items():
            if reply == "errored":
                yield SimpleNamespace(custom_id=cid, result=SimpleNamespace(type="errored"))
            else:
                result = SimpleNamespace(type="succeeded", message=reply)
                yield SimpleNamespace(custom_id=cid, result=result)

    def _create(self, **params):
        self.asked_now.append(params)
        return self.now


@db
def test_submit_is_refused_past_the_month_cap_before_anything_is_sent(tmp_path):
    folder = _folder(tmp_path, [item("j1")])
    requests = jb.asks(jb.candidates(folder, "first", jb.state(), {}), "first")
    found = jb.state()
    found["spent_usd"] = 99.999  # one request is about $0.006
    jb.save(found)
    client = Client()
    with pytest.raises(jb.OverCap):
        jb.submit(client, folder, requests, cap=100.0)
    assert client.created == []


@db
def test_collect_keeps_good_answers_and_asks_only_the_missing_again(tmp_path):
    folder = _folder(tmp_path, [item(f"j{k}") for k in range(1, 5)])
    requests = jb.asks(jb.candidates(folder, "first", jb.state(), {}), "first", per_request=2)
    client = Client()
    (batch_id,) = jb.submit(client, folder, requests)
    assert client.created[0][0]["custom_id"] == "r00000"
    # The first request answers j1 only; the second errored.
    client.replies = {"r00000": message([answer("j1")]), "r00001": "errored"}
    done = jb.collect(client, folder)
    assert done.accepted == 1 and done.failed == 3
    answers = jb.read_answers(folder)
    assert list(answers) == ["j1"] and answers["j1"]["first"]["model"] == jb.SONNET
    found = jb.state()
    assert found["batches"][batch_id]["collected"] and found["spent_usd"] > 0
    assert found["tries"] == {"first:j2": 1, "first:j3": 1, "first:j4": 1}
    # The next submit asks only those three.
    again = jb.candidates(folder, "first", found, answers)
    assert [i["id"] for _, i, _ in again] == ["j2", "j3", "j4"]
    found["tries"]["first:j2"] = jb.TRIES
    assert [i["id"] for _, i, _ in jb.candidates(folder, "first", found, answers)] == ["j3", "j4"]


@db
def test_a_declined_request_is_asked_again_outside_the_batch_with_the_fallback(tmp_path):
    folder = _folder(tmp_path, [item("j1")])
    client = Client(now=message([answer("j1")]))
    jb.submit(client, folder, jb.asks(jb.candidates(folder, "first", jb.state(), {}), "first"))
    client.replies = {"r00000": message([], stop="refusal")}
    done = jb.collect(client, folder)
    assert done.refused == 1 and done.accepted == 1
    (params,) = client.asked_now
    assert params["fallbacks"] == "default" and params["betas"]


@db
def test_reviews_and_tie_breaks_follow_the_answers(tmp_path):
    hard = [[arm(1, "primary", 4.0)], [arm(2, "primary", 4.0)]]
    folder = _folder(tmp_path, [item("j1"), item("j2"), item("j3", hard + [[arm(3, "path", 4.0)]])])
    rows = []
    for junction, stress in (("j1", 4.5), ("j2", 3.0), ("j3", 5.0)):
        rows.append({"id": junction, "pass": "first", "model": jb.SONNET, "batch": "b",
                     "answer": answer(junction, stress) | {"why": "w"}})  # fmt: skip
    jb._write(folder, rows)
    answers = jb.read_answers(folder)
    review = jb.candidates(folder, "review", {"batches": {}, "tries": {}}, answers)
    # j3's rideable legs are all 4 or more: no review.
    assert [(m, i["id"]) for m, i, _ in review] == [(jb.OPUS, "j1")]
    jb._write(folder, [{"id": "j1", "pass": "review", "model": jb.OPUS, "batch": "b",
                        "answer": answer("j1", 3.0)}])  # fmt: skip
    tie = jb.candidates(folder, "tiebreak", {"batches": {}, "tries": {}}, jb.read_answers(folder))
    assert [i["id"] for _, i, _ in tie] == ["j1"] and len(tie[0][2]["j1"]) == 2


# --- The loader's files ---------------------------------------------------------------------------


@db
def test_export_merges_with_every_rating_already_loaded(tmp_path):
    quiet = [[arm(1, "residential", 1.5)], [arm(2, "residential", 1.0)]]
    folder = _folder(tmp_path, [item("j1"), item("j5"), item("j6", quiet), item("j7", quiet)])
    # j5 takes node 5, which an older junction held: that one is replaced, the other kept.
    JunctionRater.objects.create(junction="jold", node=5, location=Point(-77, 39), cross_stress=2)
    JunctionRater.objects.create(junction="jkeep", node=900, location=Point(-77.1, 39),
                                 cross_stress=3.5, cross_delay_s=40, control="signal")  # fmt: skip
    with redirect_stdout(io.StringIO()):
        call_command("junction_priority", "--dir", str(folder), stdout=io.StringIO())
    rep = next(r["junction"] for r in jb.read_priority(folder) if r["group"] and r["rate"])
    jb._write(
        folder,
        [{"id": j, "pass": "first", "model": jb.SONNET, "batch": "b", "answer": answer(j)}
         for j in ("j1", "j5", rep)],
    )  # fmt: skip
    counts = jb.export(folder, tmp_path / "export")
    assert counts == {"new junctions": 4, "kept junctions": 1, "replaced junctions": 1}
    with gzip.open(tmp_path / "export" / "junctions-stress-delay.csv.gz", "rt") as f:
        rows = list(csv.DictReader(f))
    junctions = {r["junction"] for r in rows}
    assert junctions == {"jkeep", "j1", "j5", "j6", "j7"}
    # The facts to store are the new junctions' only.
    with gzip.open(tmp_path / "export" / "items.jsonl.gz", "rt") as f:
        assert {json.loads(line)["id"] for line in f} == {"j1", "j5", "j6", "j7"}
    keep = [r for r in rows if r["junction"] == "jkeep"]
    assert [(r["movement"], r["stress"], r["control_tagged"]) for r in keep] == [
        ("cross", "3.5", "signal")
    ]
    # The group's other member carries its representative's rating.
    assert {
        r["stress"] for r in rows if r["junction"] in ("j6", "j7") and r["movement"] == "cross"
    } == {"2.0"}
    # The loader reads the files whole (dry: nothing written).
    out = io.StringIO()
    call_command(
        "load_junction_raters",
        str(tmp_path / "export" / "junctions-stress-delay.csv.gz"),
        str(tmp_path / "export" / "junction-nodes.tsv"),
        stdout=out,
    )
    assert out.getvalue().startswith("5 junctions at 5 nodes")
    assert JunctionRater.objects.count() == 2


@db
def test_the_canary_compares_with_the_pilot(tmp_path):
    folder = _folder(tmp_path, [item("j1"), item("j2")])
    jb._write(folder, [{"id": "j1", "pass": "first", "model": jb.SONNET, "batch": "b",
                        "answer": answer("j1", 2.0)},
                       {"id": "j2", "pass": "first", "model": jb.SONNET, "batch": "b",
                        "answer": answer("j2", 3.5)}])  # fmt: skip
    pilot = tmp_path / "pilot.csv"
    pilot.write_text(
        "pilot_id,junction_node_id,movement,model,stress\n"
        "J1,j1,cross,opus_high,2.5\nJ2,j2,cross,opus_high,2.5\nJ2,j2,cross,sonnet,3.5\n"
        "J1,j1,along,opus_high,1.0\n"
    )
    found = jb.compare(folder, pilot)
    assert found["cross"]["both rate"] == 2 and found["cross"]["within half a level"] == 0.5
    assert found["along"]["agree it exists"] == 0.0


@db
def test_the_state_is_one_row(tmp_path):
    found = jb.state()
    found["spent_usd"] = 3.0
    jb.save(found)
    jb.save(jb.state())
    assert BikeshareFeedCache.objects.filter(key=jb.KEY).count() == 1
    assert jb.state()["spent_usd"] == 3.0


def test_an_answer_is_priced_by_the_model_that_wrote_it():
    from types import SimpleNamespace

    from core import junction_batch as jb

    assert jb.answered_by(SimpleNamespace(model="claude-opus-5-5"), jb.SONNET) == jb.OPUS
    assert jb.answered_by(SimpleNamespace(model=None), jb.SONNET) == jb.SONNET
    assert jb.answered_by(SimpleNamespace(model="some-other-model"), jb.SONNET) == jb.SONNET
