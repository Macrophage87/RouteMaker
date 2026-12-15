"""crosswalk_rerate_ids: crosswalk-only junctions rated calm across a road at level 3 or more."""

import gzip
import importlib.util
import json
from pathlib import Path

_PATH = Path(__file__).resolve().parents[1] / "scripts" / "analysis" / "crosswalk_rerate_ids.py"
_SPEC = importlib.util.spec_from_file_location("crosswalk_rerate_ids", _PATH)
cri = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(cri)

HEADER = "junction,state,county,kind,control_tagged,names,status,group,movement,stress,delay_s\n"
# Synthetic junctions: (id, control, cross stress, left stress, busiest road's level).
JUNCTIONS = [
    ("j1", "crosswalk only", "1.5", "3", "3"),  # calm cross over LTS 3: selected
    ("j2", "crosswalk only", "3", "2", "Avoid"),  # calm left only, road Avoid: selected
    ("j3", "crosswalk only", "2.5", "3.5", "4"),  # nothing calm: out
    ("j4", "crosswalk only", "1.5", "", "2.5"),  # calm, but a quiet road: out
    ("j5", "stop", "1.5", "2", "3.5"),  # not a crosswalk: out by default
    ("j6", "signal", "1", "1.5", "4"),  # signal: out
    ("j7", "crosswalk only", "", "", "3"),  # cannot be made: out
]


def write_run(tmp_path: Path) -> tuple[Path, Path]:
    ratings = tmp_path / "junctions-stress-delay.csv.gz"
    export = tmp_path / "junctions-all.jsonl.gz"
    with gzip.open(ratings, "wt") as csv_out, gzip.open(export, "wt") as json_out:
        csv_out.write(HEADER)
        for junction, control, cross, left, level in JUNCTIONS:
            for movement, stress in (("cross", cross), ("left", left), ("along", "1")):
                csv_out.write(
                    f'{junction},MD,Test,minor x major,{control},"A St / B Rd",rated individually,'
                    f",{movement},{stress},10\n"
                )
            busy = {"osm_way": 1, "class": "secondary", "level": level, "lanes": 2}
            quiet = {"osm_way": 2, "class": "residential", "level": 1.5, "lanes": 1}
            item = {"id": junction, "control": control, "legs": [{"arms": [busy]}, quiet]}
            json_out.write(json.dumps(item) + "\n")
    return ratings, export


def run(tmp_path: Path, capsys, *extra: str) -> tuple[int, str]:
    ratings, export = write_run(tmp_path)
    code = cri.main(
        ["--ratings", str(ratings), "--export", str(export), "--out", str(tmp_path / "out"), *extra]
    )
    return code, capsys.readouterr().out.strip().splitlines()[-1]


def test_selects_calm_crosswalk_crossings_of_busy_roads(tmp_path, capsys):
    code, last = run(tmp_path, capsys)
    assert code == 0
    assert last == f"PASSED: 2 junctions selected, written to {tmp_path / 'out'}"
    assert (tmp_path / "out" / "ids.txt").read_text() == "j1\nj2\n"
    tsv = (tmp_path / "out" / "ids.tsv").read_text().splitlines()
    assert tsv[0].split("\t")[0] == "junction"
    assert tsv[1].split("\t") == ["j1", "crosswalk only", "1.5", "3", "3", "A St / B Rd"]
    assert tsv[2].split("\t")[:5] == ["j2", "crosswalk only", "3", "2", "5"]


def test_controls_widen_the_selection(tmp_path, capsys):
    code, _ = run(tmp_path, capsys, "--controls", "crosswalk only,stop")
    assert code == 0
    assert (tmp_path / "out" / "ids.txt").read_text() == "j1\nj2\nj5\n"


def test_a_missing_input_fails_before_writing(tmp_path, capsys):
    code = cri.main(["--ratings", str(tmp_path / "none.csv.gz"), "--out", str(tmp_path / "out")])
    assert code == 1
    assert capsys.readouterr().out.startswith("FAILED: ")
    assert not (tmp_path / "out").exists()
