"""Junction ratings through the Claude API (core.junction_batch, core.junction_priority; the
owner, 2026-12-19). The client is a stand-in: nothing here reaches the network."""

from __future__ import annotations

import csv
import gzip
import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.contrib.gis.geos import Point
from django.core.management import CommandError, call_command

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
        # A driveway across a sidewalk rated 4 is quiet: a path is not a busy road (the
        # 2026-12-20 list put 39,682 of these in tier 1).
        ([[arm(1, "service", 1.5)], [arm(2, "footway", 4.0)], [arm(3, "footway", 4.0)]], {}, "3"),
        # Nor is a sidewalk drawn in the same leg as a calm road.
        ([[arm(1, "residential", 1.5), arm(4, "footway", 4.0)], [arm(2, "residential", 1.0)]],
         {}, "3"),
    ],
)  # fmt: skip
def test_tiers(legs, flags, tier):
    assert jp.tier_of(item(legs=legs, **flags))[0] == tier


def test_quiet_junctions_alike_share_a_signature_and_unlike_ones_do_not():
    quiet = [[arm(1, "residential", 1.5, speed_mph=25)], [arm(2, "residential", 1.0)]]
    other = [[arm(1, "residential", 2.0, speed_mph=25)], [arm(2, "residential", 1.0)]]
    assert jp.signature(item("j1", quiet)) == jp.signature(item("j2", quiet))
    assert jp.signature(item("j1", quiet)) != jp.signature(item("j3", other))


def test_quiet_junctions_with_unlike_traffic_do_not_share_a_signature():
    def sig(count):
        return jp.signature(item(legs=[[arm(1, aadt=count)], [arm(2)]]))

    assert len({sig(None), sig(800), sig(2_000), sig(21_000)}) == 4
    assert sig(1_200) == sig(2_900)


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


def test_requests_go_to_the_5_6_models_with_a_shape_they_take():
    # The owner, 2026-12-22: "Make sure the script now works with the latest models".
    assert (jb.SONNET, jb.OPUS) == ("claude-sonnet-5-6", "claude-opus-5-6")
    for pass_ in jb.PASSES:
        request = jb.params(jb.OPUS, pass_, [item("j1")])
        # On 5.6 thinking disabled, between_tools or with a budget is a 400, and forced
        # tool_choice too: neither is sent. Effort defaults to medium there, so it is set.
        assert "thinking" not in request and "tool_choice" not in request
        assert "tools" not in request and "temperature" not in request
        assert request["output_config"]["effort"] == jb.EFFORT[pass_]
    assert jb.EFFORT == {"first": "medium", "review": "medium", "tiebreak": "high"}


def test_the_5_6_and_5_5_models_are_priced():
    from types import SimpleNamespace

    use = usage(inp=1_000_000, out=0)
    use.cache_read_input_tokens = 0
    assert jb.cost(jb.SONNET, use, batch=False) == pytest.approx(2.0)
    assert jb.cost(jb.OPUS, use, batch=False) == pytest.approx(4.0)
    assert jb.cost(jb.OPUS, use) == pytest.approx(2.0)  # batch: half
    for older, newer in ((jb.SONNET_55, jb.SONNET), (jb.OPUS_55, jb.OPUS)):
        assert jb.PRICES[older] == jb.PRICES[newer]
        assert jb.answered_by(SimpleNamespace(model=older), jb.SONNET) == older
    assert jb.answered_by(SimpleNamespace(model="claude-sonnet-5-6"), jb.OPUS) == jb.SONNET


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
    assert params["betas"] == ["server-side-fallback-2026-07-01"]
    assert params["model"] == jb.SONNET and "thinking" not in params


@db
def test_an_answer_off_the_schema_is_discarded_and_asked_again(tmp_path):
    # 5.6: structured output can stop with schema_enforcement_failed (HTTP 200); its text is
    # not kept, even where it parses, and each junction gets one try counted.
    folder = _folder(tmp_path, [item("j1"), item("j2")])
    client = Client()
    jb.submit(client, folder, jb.asks(jb.candidates(folder, "first", jb.state(), {}), "first"))
    client.replies = {"r00000": message([answer("j1"), answer("j2")], stop=jb.SCHEMA_FAILED)}
    done = jb.collect(client, folder)
    assert (done.accepted, done.failed, done.schema_failed) == (0, 2, 1)
    assert "1 answers off the schema discarded" in done.line()
    assert jb.read_answers(folder) == {} and done.usd > 0
    found = jb.state()
    assert found["tries"] == {"first:j1": 1, "first:j2": 1}
    again = jb.candidates(folder, "first", found, {})
    assert [i["id"] for _, i, _ in again] == ["j1", "j2"]


@db
def test_a_declined_request_asked_again_off_the_schema_is_asked_again_later(tmp_path):
    folder = _folder(tmp_path, [item("j1")])
    client = Client(now=message([answer("j1")], stop=jb.SCHEMA_FAILED))
    jb.submit(client, folder, jb.asks(jb.candidates(folder, "first", jb.state(), {}), "first"))
    client.replies = {"r00000": message([], stop="refusal")}
    done = jb.collect(client, folder)
    assert (done.refused, done.accepted, done.schema_failed) == (1, 0, 1)
    assert jb.read_answers(folder) == {} and jb.state()["tries"] == {"first:j1": 1}


@db
def test_a_declined_request_whose_second_ask_fails_counts_as_a_try(tmp_path):
    folder = _folder(tmp_path, [item("j1")])
    client = Client()
    client.beta.messages.create = lambda **params: (_ for _ in ()).throw(ValueError("down"))
    jb.submit(client, folder, jb.asks(jb.candidates(folder, "first", jb.state(), {}), "first"))
    client.replies = {"r00000": message([], stop="refusal")}
    assert jb.collect(client, folder).failed == 1
    assert jb.state()["tries"] == {"first:j1": 1}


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

    assert jb.answered_by(SimpleNamespace(model="claude-opus-5-6"), jb.SONNET) == jb.OPUS
    assert jb.answered_by(SimpleNamespace(model=None), jb.SONNET) == jb.SONNET
    assert jb.answered_by(SimpleNamespace(model="some-other-model"), jb.SONNET) == jb.SONNET


# --- One client a run: `run`, the token file and the quiet windows (the canary, 2026-12-19) ------


class Clock:
    """A stand-in clock: `sleep` moves it on, so nothing really waits."""

    def __init__(self, at="2026-12-20T10:00:00+00:00"):
        from datetime import datetime

        self.at = datetime.fromisoformat(at)
        self.slept = []
        self.on_sleep = None

    def now(self):
        return self.at

    def sleep(self, seconds):
        from datetime import timedelta

        self.slept.append(seconds)
        self.at += timedelta(seconds=seconds)
        if self.on_sleep:
            self.on_sleep()


class RunClient:
    """A stand-in that answers each request by its pass: j1 high at first (so reviewed), lower at
    review (so tie-broken); j3 left out of its first answer (so asked again); the first batch
    still running at its first look."""

    def __init__(self):
        self.messages = SimpleNamespace(batches=self)
        self.batches_made = {}
        self.looks = 0

    def create(self, requests):
        batch_id = f"msgbatch_{len(self.batches_made) + 1}"
        self.batches_made[batch_id] = requests
        return SimpleNamespace(id=batch_id)

    def retrieve(self, batch_id):
        self.looks += 1
        return SimpleNamespace(processing_status="in_progress" if self.looks == 1 else "ended")

    def results(self, batch_id):
        first_round = batch_id == "msgbatch_1"
        for request in self.batches_made[batch_id]:
            params = request["params"]
            task = params["system"][1]["text"]
            ids = [json.loads(line)["id"] for line in params["messages"][0]["content"].split("\n")
                   if line.startswith("{") and '"legs"' in line]  # fmt: skip
            if jb.TASKS["tiebreak"] in task:
                stress = {"j1": 3.5}
            elif jb.TASKS["review"] in task:
                stress = {"j1": 3.0}
            else:
                stress = {"j1": 4.5, "j2": 2.0, "j3": 2.5}
            rows = [answer(j, stress[j]) for j in ids if not (first_round and j == "j3")]
            result = SimpleNamespace(type="succeeded", message=message(rows))
            yield SimpleNamespace(custom_id=request["custom_id"], result=result)


@db
def test_run_does_every_pass_with_one_client(tmp_path):
    folder = _folder(tmp_path, [item("j1"), item("j2"), item("j3"), item("j4")])
    clock, made = Clock(), []

    def make():
        made.append(RunClient())
        return made[-1]

    caller = jb.Caller(make, now=clock.now, sleep=clock.sleep, windows=[])
    total = jb.run(caller, folder, limit=3, poll_s=300)
    assert len(made) == 1 and caller.clients == 1
    # First pass (j1-j3; j4 past the limit), j3 again, the review of j1, its tie-break.
    passes = [
        [r["params"]["system"][1]["text"] for r in reqs] for reqs in made[0].batches_made.values()
    ]
    assert len(passes) == 4
    assert jb.TASKS["review"] in passes[2][0] and jb.TASKS["tiebreak"] in passes[3][0]
    answers = jb.read_answers(folder)
    assert sorted(answers) == ["j1", "j2", "j3"]
    assert jb.final(answers["j1"])["pass"] == "tiebreak"
    assert jb.final(answers["j1"])["answer"]["cross"]["stress"] == 3.5
    assert total.accepted == 5 and total.failed == 1 and total.usd > 0
    # The batch still running at the first look was waited on, a poll at a time (no real sleep).
    assert clock.slept.count(300) == 5
    assert all(b["collected"] for b in jb.state()["batches"].values())


def _auth_error():
    import anthropic
    import httpx2

    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages/batches")
    return anthropic.AuthenticationError(
        "Authentication failed", response=httpx2.Response(401, request=request), body=None
    )


def test_a_401_waits_for_the_token_file_to_change_then_asks_again_with_a_new_client(tmp_path):

    import anthropic

    token = tmp_path / "token"
    token.write_text("x")  # its content is never read
    os.utime(token, ns=(1, 1))
    clock = Clock()
    clients = []

    def make():
        n = len(clients)

        def create(requests):
            if n == 0:
                raise _auth_error()
            return SimpleNamespace(id="msgbatch_ok")

        clients.append(SimpleNamespace(messages=SimpleNamespace(
            batches=SimpleNamespace(create=create))))  # fmt: skip
        return clients[-1]

    # The refresher rewrites the file on the fourth look.
    clock.on_sleep = lambda: len(clock.slept) == 4 and os.utime(token, ns=(2, 2))
    caller = jb.Caller(make, token_file=token, now=clock.now, sleep=clock.sleep, windows=[])
    got = caller.call(lambda c: c.messages.batches.create(requests=[]))
    assert got.id == "msgbatch_ok" and caller.clients == 2
    assert clock.slept == [jb.TOKEN_LOOK_S] * 4
    # The token exchange's own 401 counts too.
    assert jb.auth_failed(anthropic.WorkloadIdentityError("no", status_code=401))
    assert not jb.auth_failed(anthropic.WorkloadIdentityError("no", status_code=500))

    # Bounded: a file never rewritten gives up after AUTH_TRIES new clients.
    def failing():
        def create(requests):
            raise _auth_error()

        return SimpleNamespace(messages=SimpleNamespace(batches=SimpleNamespace(create=create)))

    clock.on_sleep = None
    caller = jb.Caller(failing, token_file=token, now=clock.now, sleep=clock.sleep, windows=[])
    with pytest.raises(anthropic.AuthenticationError):
        caller.call(lambda c: c.messages.batches.create(requests=[]))
    assert caller.clients == jb.AUTH_TRIES + 1
    # With an API key (no token file) a 401 is raised at once.
    caller = jb.Caller(failing, now=clock.now, sleep=clock.sleep, windows=[])
    with pytest.raises(anthropic.AuthenticationError):
        caller.call(lambda c: c.messages.batches.create(requests=[]))
    assert caller.clients == 1


def test_calls_wait_out_the_closure_and_rerate_agents_windows():
    from datetime import datetime

    # Derived from config.procrastinate: the closure agent at :23, the re-rate agent at 07:41.
    assert sorted(jb.quiet_windows()) == [(23, None, 3), (41, 7, 14)]

    def until(hhmm):
        found = jb.quiet_until(datetime.fromisoformat(f"2026-12-20T{hhmm}:00+00:00"))
        return found and f"{found:%H:%M}"

    assert until("10:12") is None and until("10:26") is None
    assert until("10:13") == "10:26" and until("10:25") == "10:26"
    assert until("07:31") == "07:55" and until("07:54") == "07:55" and until("07:55") is None
    assert until("07:30") is None
    clock = Clock("2026-12-20T10:15:00+00:00")
    seen = []
    caller = jb.Caller(lambda: object(), now=clock.now, sleep=clock.sleep)
    caller.call(lambda c: seen.append(clock.now()))
    assert seen[0] == datetime.fromisoformat("2026-12-20T10:26:00+00:00")
    assert clock.slept == [11 * 60]


def test_the_estimate_uses_the_canarys_measured_tokens():
    sonnet = jb.Ask(jb.SONNET, "first", [item("j1"), item("j2")])
    opus = jb.Ask(jb.OPUS, "first", [item("j3")])
    review = jb.Ask(jb.OPUS, "review", [item("j4")], {"j4": [answer("j4", 4.5)]})
    tiebreak = jb.Ask(jb.OPUS, "tiebreak", [item("j5")], {"j5": [answer("j5"), answer("j5")]})
    total, shares = jb.estimate([sonnet, opus, review, tiebreak])
    assert total.output_tokens == 2 * 113 + 278 + 428 + 514
    assert jb.CHARS_PER_TOKEN == 2.2
    p = sonnet.params()
    brief = len(p["system"][0]["text"])
    rest = len(p["system"][1]["text"]) + len(p["messages"][0]["content"])
    assert jb.estimate([sonnet])[0].input_tokens == int(brief / 2.2 + rest / 2.2)
    assert len(shares) == 4 and all(s > 0 for s in shares)


def test_the_token_file_is_watched_only_where_workload_identity_is_used(monkeypatch):
    from core.management.commands import junction_batch as command

    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ANTHROPIC_FEDERATION_RULE_ID", "fdrl_x")
    monkeypatch.setenv("ANTHROPIC_ORGANIZATION_ID", "org_x")
    monkeypatch.setenv("ANTHROPIC_IDENTITY_TOKEN_FILE", "/run/anthropic-wif/token")
    assert str(command._caller(print).token_file) == "/run/anthropic-wif/token"
    # A credential the SDK puts first: a 401 is raised at once, not waited on.
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "x")
    assert command._caller(print).token_file is None


# --- The running total and interactive ratings (the owner, 2026-12-20) --------------------------


def _ranked(tmp_path, n=6):
    """A folder of `n` tier-1 junctions j1..jn, ranked in that order."""
    folder = _folder(tmp_path, [item(f"j{k}") for k in range(1, n + 1)])
    with redirect_stdout(io.StringIO()):
        call_command("junction_priority", "--dir", str(folder), stdout=io.StringIO())
    assert [r["junction"] for r in jb.read_priority(folder)] == [f"j{k}" for k in range(1, n + 1)]
    return folder


@db
def test_each_collected_batch_adds_a_ledger_line(tmp_path):
    folder = _folder(tmp_path, [item("j1"), item("j2"), item("j9", ramp_meets_surface=True)])
    client = Client()
    (batch_id,) = jb.submit(client, folder, jb.asks(jb.candidates(folder, "first", jb.state(), {}),
                                                    "first"))  # fmt: skip
    client.replies = {"r00000": message([answer("j1"), answer("j2")]), "r00001": "errored"}
    jb.collect(client, folder)
    (line,) = jb.read_ledger(folder)
    assert (line["method"], line["pass"], line["junctions"]) == ("api", "first", "2")
    assert line["model"] == f"{jb.OPUS}+{jb.SONNET}" and line["note"] == f"batch {batch_id}"
    assert float(line["usd"]) == pytest.approx(jb.state()["spent_usd"], abs=1e-4)
    # Collecting again (nothing out) adds nothing; the file is only appended to.
    jb.collect(client, folder)
    assert len(jb.read_ledger(folder)) == 1


@db
def test_a_ledger_begun_late_starts_with_the_batches_already_collected_here(tmp_path):
    folder = _folder(tmp_path, [item("j1")])
    client = Client()
    jb.submit(client, folder, jb.asks(jb.candidates(folder, "first", jb.state(), {}), "first"))
    client.replies = {"r00000": message([answer("j1")])}
    jb.collect(client, folder)
    (folder / jb.LEDGER).unlink()
    jb.ensure_ledger(folder, jb.state())
    (line,) = jb.read_ledger(folder)
    assert line["junctions"] == "1" and "from the state" in line["note"]


@db
def test_take_hands_out_the_end_of_the_order_and_the_api_skips_it(tmp_path):
    folder = _ranked(tmp_path)
    out = tmp_path / "slice-01.jsonl.gz"
    assert jb.take(folder, jb.state(), 2, out) == ["j6", "j5"]
    with gzip.open(out, "rt") as f:
        sent = [json.loads(line) for line in f]
    assert [s["id"] for s in sent] == ["j6", "j5"] and "lon" not in sent[0]
    assert {r["slice"] for r in jb.read_taken(folder).values()} == {"slice-01.jsonl.gz"}
    # The API's first pass skips them; a second take skips them and anything out in a batch.
    chosen = jb.candidates(folder, "first", jb.state(), {})
    assert [i["id"] for _, i, _ in chosen] == ["j1", "j2", "j3", "j4"]
    jb.submit(Client(), folder, jb.asks(chosen[3:], "first"))  # j4 out in a batch
    assert jb.take(folder, jb.state(), 2, tmp_path / "slice-02.jsonl") == ["j3", "j2"]
    assert jb.release(folder, "slice-01.jsonl.gz") == 2
    assert sorted(jb.read_taken(folder)) == ["j2", "j3"]


@db
def test_take_from_the_top_hands_out_the_head_of_the_order(tmp_path):
    # The owner, 2026-12-22: tier 1 is rated in interactive sessions, from the top.
    folder = _ranked(tmp_path)
    assert jb.take(folder, jb.state(), 2, tmp_path / "s1.jsonl", from_top=True) == ["j1", "j2"]
    # Again from the top skips those; the default still starts at the end.
    assert jb.take(folder, jb.state(), 2, tmp_path / "s2.jsonl", from_top=True) == ["j3", "j4"]
    assert jb.take(folder, jb.state(), 1, tmp_path / "s3.jsonl") == ["j6"]
    chosen = jb.candidates(folder, "first", jb.state(), {})
    assert [i["id"] for _, i, _ in chosen] == ["j5"]
    out = io.StringIO()
    call_command("junction_batch", "take", "--dir", str(folder), "--limit", "1", "--from-top",
                 "--out", str(tmp_path / "s4.jsonl"), stdout=out)  # fmt: skip
    assert jb.read_taken(folder)["j5"]["slice"] == "s4.jsonl"
    assert "from the top of the priority order" in out.getvalue()


@db
def test_import_keeps_good_answers_and_says_why_it_refuses_the_rest(tmp_path):
    folder = _ranked(tmp_path, 4)
    jb.take(folder, jb.state(), 3, tmp_path / "slice-01.jsonl.gz")  # j4, j3, j2
    bad_move = answer("j3") | {"left": {"stress": 2.3, "delay_s": 5}}
    lines = [json.dumps(answer("j4")), json.dumps(bad_move), json.dumps(answer("j1")), "oops"]
    answers_file = tmp_path / "slice-01-answers.jsonl"
    answers_file.write_text("\n".join(lines) + "\n")
    done = jb.import_answers(folder, answers_file, jb.state(), note="spare usage")
    assert done.accepted == ["j4"]
    refused = dict(done.rejected)
    assert set(refused) == {"j3", "j1", "line 4"} and "half step" in refused["j3"]
    assert "not taken" in refused["j1"]
    row = jb.read_answers(folder)["j4"]["first"]
    assert row["model"] == "interactive" and row["batch"] == "slice-01.jsonl.gz"
    (line,) = jb.read_ledger(folder)
    assert (line["method"], line["junctions"], line["usd"]) == ("interactive", "1", "0.0000")
    assert "spare usage" in line["note"]
    assert sorted(jb.read_taken(folder)) == ["j2", "j3"]
    # A JSON array (the brief's own Output form) is read too; a second import of j4 is refused.
    answers_file.write_text(json.dumps([answer("j2") | {"confidence": "high"}, answer("j4")]))
    done = jb.import_answers(folder, answers_file, jb.state())
    assert done.accepted == ["j2"] and [j for j, _ in done.rejected] == ["j4"]
    # Interactive first answers go to review like any other.
    review = jb.candidates(folder, "review", jb.state(), jb.read_answers(folder))
    assert review == []  # level 2: nothing to review
    jb._write(folder, [{"id": "j4", "pass": "first", "model": "interactive", "batch": "s",
                        "answer": answer("j4", 4.5)}])  # fmt: skip
    review = jb.candidates(folder, "review", jb.state(), jb.read_answers(folder))
    assert [i["id"] for _, i, _ in review] == ["j4"]


@db
def test_status_gives_the_running_total_by_tier_and_method(tmp_path):
    quiet = [[arm(1, "residential", 1.5)], [arm(2, "residential", 1.0)]]
    folder = _folder(tmp_path, [item(f"j{k}") for k in range(1, 5)] +
                     [item("j8", quiet), item("j9", quiet)])  # fmt: skip
    with redirect_stdout(io.StringIO()):
        call_command("junction_priority", "--dir", str(folder), stdout=io.StringIO())
    client = Client()
    jb.submit(client, folder, jb.asks(jb.candidates(folder, "first", jb.state(), {}, limit=1),
                                      "first"))  # fmt: skip
    client.replies = {"r00000": message([answer("j1")])}
    jb.collect(client, folder)
    jb.take(folder, jb.state(), 2, tmp_path / "s.jsonl", tiers=("1",))  # j4, j3
    answers_file = tmp_path / "a.jsonl"
    answers_file.write_text(json.dumps(answer("j4")))
    jb.import_answers(folder, answers_file, jb.state())
    got = jb.totals(folder, jb.state())
    assert got["tiers"]["1"] == {"to rate": 4, "api": 1, "interactive": 1, "out": 0,
                                 "taken": 1, "left": 2}  # fmt: skip
    # The quiet pair is one group: one to rate.
    assert got["tiers"]["3"]["to rate"] == 1
    assert got["ledger"]["api"]["junctions"] == 1 and got["ledger"]["api"]["usd"] > 0
    assert got["ledger"]["interactive"] == {"lines": 1, "junctions": 1, "usd": 0.0}
    out = io.StringIO()
    call_command("junction_batch", "status", "--dir", str(folder), stdout=out)
    text = out.getvalue()
    assert "tier 1: 4 to rate; 1 by API, 1 interactive; 2 left (0 in batches out, 1 taken" in text
    assert "1 interactive answers in 1 import(s)" in text and "All time (ledger.tsv): $" in text


def test_the_interactive_instructions_carry_the_batch_task():
    path = jb.BRIEF.parent / "JUNCTION-INTERACTIVE.md"
    text = " ".join(path.read_text().split())
    assert " ".join(jb.OUTPUT.split()) in text
    assert "A fact left out of a record is not known, or not there" in text


@db
def test_take_import_and_release_from_the_command(tmp_path):
    folder = _ranked(tmp_path, 3)
    run = lambda *a: call_command("junction_batch", *a, "--dir", str(folder), stdout=io.StringIO())  # noqa: E731
    run("take", "--limit", "2", "--out", str(tmp_path / "s1.jsonl"))
    assert sorted(jb.read_taken(folder)) == ["j2", "j3"]
    with pytest.raises(CommandError):
        run("import", "--answers", str(folder / "answers.jsonl"))
    (tmp_path / "s1-answers.jsonl").write_text(json.dumps(answer("j3")))
    run("import", "--answers", str(tmp_path / "s1-answers.jsonl"))
    run("release", "--slice", "s1.jsonl")
    assert jb.read_taken(folder) == {}
    chosen = jb.candidates(folder, "first", jb.state(), jb.read_answers(folder))
    assert [i["id"] for _, i, _ in chosen] == ["j1", "j2"]


@db
def test_an_answer_already_kept_is_not_imported_twice(tmp_path):
    folder = _ranked(tmp_path, 3)
    jb.take(folder, jb.state(), 2, tmp_path / "s1.jsonl")  # j3, j2
    answers_file = tmp_path / "s1-answers.jsonl"
    answers_file.write_text(json.dumps(answer("j3")) + "\n" + json.dumps(answer("j2")))
    assert sorted(jb.import_answers(folder, answers_file, jb.state()).accepted) == ["j2", "j3"]
    ledger = jb.read_ledger(folder)
    # Taken again by hand (a slice re-added), the same file is refused whole.
    again = [{"junction": j, "at": "x", "slice": "s1.jsonl"} for j in ("j2", "j3")]
    jb._tsv_append(folder / jb.TAKEN, jb.TAKEN_COLUMNS, again)
    done = jb.import_answers(folder, answers_file, jb.state())
    assert done.accepted == []
    assert {why for _, why in done.rejected} == {"already answered, or in a batch out"}
    assert jb.read_ledger(folder) == ledger


@db
def test_a_junction_in_a_batch_out_is_not_imported(tmp_path):
    folder = _ranked(tmp_path, 2)
    chosen = jb.candidates(folder, "first", jb.state(), {}, limit=1)  # j1
    jb.submit(Client(), folder, jb.asks(chosen, "first"))
    jb._tsv_append(folder / jb.TAKEN, jb.TAKEN_COLUMNS,
                   [{"junction": "j1", "at": "x", "slice": "s1.jsonl"}])  # fmt: skip
    answers_file = tmp_path / "a.jsonl"
    answers_file.write_text(json.dumps(answer("j1")))
    done = jb.import_answers(folder, answers_file, jb.state())
    assert done.accepted == [] and dict(done.rejected)["j1"].startswith("already answered")


@db
def test_a_true_or_false_is_not_a_level_and_an_import_needs_a_why(tmp_path):
    assert not jb._move_ok({"stress": True, "delay_s": 5})
    assert not jb._move_ok({"stress": 2, "delay_s": False})
    assert jb._move_ok({"stress": 1, "delay_s": 0})
    folder = _ranked(tmp_path, 3)
    jb.take(folder, jb.state(), 3, tmp_path / "s1.jsonl")
    rows = [answer("j1") | {"why": ""}, answer("j2") | {"why": None}, answer("j3")]
    del rows[1]["why"]
    answers_file = tmp_path / "a.jsonl"
    answers_file.write_text("\n".join(json.dumps(r) for r in rows))
    done = jb.import_answers(folder, answers_file, jb.state())
    assert done.accepted == ["j3"]
    assert {j: "why" in w for j, w in done.rejected} == {"j1": True, "j2": True}


@db
def test_a_batch_of_another_work_folder_is_passed_over(tmp_path):
    (tmp_path / "here").mkdir()
    folder = _ranked(tmp_path / "here", 2)
    found = jb.state()
    found["batches"]["msgbatch_elsewhere"] = {
        "pass": "first", "collected": False, "junctions": 1, "estimate_usd": 0.1,
    }  # fmt: skip
    jb.save(found)
    assert jb.pending(jb.state(), folder)["first"] == set()
    assert jb.take(folder, jb.state(), 1, tmp_path / "s1.jsonl") == ["j2"]
    assert jb.totals(folder, jb.state())["tiers"]["1"]["taken"] == 1
    # Collecting here neither reads it nor waits on it.
    done = jb.collect(Client(), folder)
    assert (done.accepted, done.still_running) == (0, [])
    assert jb.state()["batches"]["msgbatch_elsewhere"]["collected"] is False


@db
def test_take_refuses_a_slice_name_in_use(tmp_path):
    folder = _ranked(tmp_path, 4)
    (tmp_path / "other").mkdir()
    jb.take(folder, jb.state(), 1, tmp_path / "s1.jsonl")  # j4
    with pytest.raises(ValueError, match="in use"):
        jb.take(folder, jb.state(), 1, tmp_path / "other" / "s1.jsonl")
    (tmp_path / "a.jsonl").write_text(json.dumps(answer("j4")))
    jb.import_answers(folder, tmp_path / "a.jsonl", jb.state())
    assert jb.read_taken(folder) == {}
    # Imported whole, the name is still in use by the answers.
    with pytest.raises(ValueError, match="in use"):
        jb.take(folder, jb.state(), 1, tmp_path / "other" / "s1.jsonl")
    run = lambda *a: call_command("junction_batch", *a, "--dir", str(folder), stdout=io.StringIO())  # noqa: E731
    with pytest.raises(CommandError, match="in use"):
        run("take", "--limit", "1", "--out", str(tmp_path / "other" / "s1.jsonl"))
    with pytest.raises(CommandError, match="not a folder"):
        run("take", "--limit", "1", "--out", str(tmp_path / "nowhere" / "s2.jsonl"))
    with pytest.raises(CommandError, match="not a file"):
        run("import", "--answers", str(tmp_path / "missing.jsonl"))


@db
def test_status_begins_the_ledger_where_there_is_none(tmp_path):
    folder = _ranked(tmp_path, 2)
    assert not (folder / jb.LEDGER).exists()
    out = io.StringIO()
    call_command("junction_batch", "status", "--dir", str(folder), stdout=out)
    assert (folder / jb.LEDGER).is_file()
    assert f"left counts any tried {jb.TRIES} times" in out.getvalue()


# --- priority.tsv read in pieces: the whole list does not fit the 512 MB worker -----------------

PRIORITY_COLUMNS = (
    "rank", "junction", "tier", "why", "rate", "group", "signature", "area", "state",
    "busiest_level", "busiest_count", "opus", "input_tokens",
)  # fmt: skip


def _priority(folder, rows):
    """priority.tsv of (junction, tier, rate, group) rows, as `junction_priority` writes it."""
    with open(folder / "priority.tsv", "w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, delimiter="\t")
        writer.writerow(PRIORITY_COLUMNS)
        for rank, (junction, tier, rate, group) in enumerate(rows, 1):
            sig = "none|legs2|residential+residential|L1.5|lanes1|<=25|twoway||" if group else ""
            writer.writerow([rank, junction, tier, "why", rate, group, sig, "dc-baltimore", "MD",
                             "3.5", 2, "", 600])  # fmt: skip
    return folder


def test_the_priority_order_keeps_only_the_rows_sent_to_the_raters(tmp_path):
    assert jb.priority_order(tmp_path) is None  # a canary's folder: no list
    assert list(jb.read_priority(tmp_path)) == []
    _priority(
        tmp_path,
        [("j1", "1", "yes", ""), ("j2", "2", "yes", ""), ("j3", "3", "yes", "Q00001"),
         ("j4", "3", "", "Q00001"), ("j5", "skip", "", ""), ("j6", "3", "yes", "Q00002")],
    )  # fmt: skip
    assert jb.priority_order(tmp_path) == [("1", "j1"), ("2", "j2"), ("3", "j3"), ("3", "j6")]
    assert jb._first_pass_order(tmp_path, {"1", "3"}) == ["j1", "j3", "j6"]
    assert [r["junction"] for r in jb.read_priority(tmp_path)] == [f"j{k}" for k in range(1, 7)]
    # A new list is read again, not the one kept from before.
    _priority(tmp_path, [("j9", "1", "yes", ""), ("j1", "skip", "", "")])
    assert jb.priority_order(tmp_path) == [("1", "j9")]


def test_quiet_members_holds_only_the_groups_asked_for(tmp_path):
    _priority(
        tmp_path,
        [("j1", "1", "yes", ""), ("j3", "3", "yes", "Q00001"), ("j4", "3", "", "Q00001"),
         ("j5", "3", "", "Q00001"), ("j6", "3", "yes", "Q00002"), ("j7", "3", "", "Q00002"),
         ("j8", "3", "", "Q00003")],
    )  # fmt: skip
    got = jb.quiet_members(tmp_path, {"j1", "j3"})
    assert got == {m: ("j3", "Q00001") for m in ("j3", "j4", "j5")}
    # A member answered on its own still points at its representative; a group with no
    # representative has none.
    assert jb.quiet_members(tmp_path, {"j7", "j8"}) == {"j7": ("j6", "Q00002")}


MEASURE = """
import json, os, resource, sys
from pathlib import Path
import django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.test_settings")
django.setup()
from core import junction_batch as jb


def peak_mb():
    # ru_maxrss survives fork and exec: the test's own peak would show. Linux resets the
    # high-water mark on a write of 5 to clear_refs; elsewhere getrusage, an upper bound.
    try:
        with open("/proc/self/status") as status:
            return next(int(x.split()[1]) for x in status if x.startswith("VmHWM")) / 1024
    except OSError:
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


try:
    with open("/proc/self/clear_refs", "w") as refs:
        refs.write("5")
except OSError:
    pass
folder = Path(sys.argv[1])
found = {"batches": {}, "tries": {}}
base = peak_mb()
jb.totals(folder, found)
for _ in range(2):
    jb.candidates(folder, "first", found, jb.read_answers(folder), limit=500)
print(json.dumps({"base_mb": base, "peak_mb": peak_mb()}))
"""


@pytest.mark.skipif(
    not os.environ.get("JUNCTION_MEMORY"), reason="slow: set JUNCTION_MEMORY=1 to measure"
)
def test_status_and_a_round_fit_the_worker_on_the_full_priority_list(tmp_path):
    """The 2026-12-20 list's shape: 812,148 rows, 101,067 sent to the raters. Before the
    readers streamed, status and a round peaked at ~900 MB; the beta worker has 512."""
    import random
    import subprocess
    import sys

    rnd = random.Random(1)
    rows, rated, groups, left = [], [], 0, 0
    for tier, n in (("1", 91368), ("2", 2076), ("3", 542385), ("skip", 176319)):
        for _ in range(n):
            junction = f"j{rnd.randrange(10**8, 10**10)}"
            rate, group = ("yes" if tier in ("1", "2") else ""), ""
            if tier == "3":
                if left == 0:
                    groups, left, rate = groups + 1, max(1, int(rnd.expovariate(1 / 62.8))), "yes"
                left -= 1
                group = f"Q{groups:05d}"
            rows.append((junction, tier, rate, group))
            if rate and len(rated) < 2000:
                rated.append(junction)
    _priority(tmp_path, rows)
    del rows
    with gzip.open(tmp_path / "items.jsonl.gz", "wt") as out:
        for junction in rated:
            out.write(json.dumps(item(junction)) + "\n")
    src = Path(jb.__file__).resolve().parents[1]
    env = os.environ | {"PYTHONPATH": str(src)}
    done = subprocess.run(
        [sys.executable, "-c", MEASURE, str(tmp_path)], env=env, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr
    got = json.loads(done.stdout.strip().splitlines()[-1])
    print(got)
    assert got["peak_mb"] - got["base_mb"] < 100
    assert got["peak_mb"] < 250
