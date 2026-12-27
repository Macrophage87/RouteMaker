"""Step 3: homes, jobs, roads and rated crossings of the area, as the later steps read them.

    load.py WORK MAP_DIR CENSUS_DIR

WORK holds area.py's files; MAP_DIR roads.csv, junctions.csv (sql.py) and names.json (names.py).

- Blocks: every 2020 Census block whose own point is in the region, with its homes and the jobs
  in it (LODES, all jobs). A block's jobs are in the file of the state it is in.
- Roads touching the region, and the rated crossings there. A road touching the zone (area.py)
  may be part of a fix (`in_area`).

Writes MAP_DIR/blocks.pkl, roads.pkl, junctions.pkl and load.json (what was read, and how much of
the region the map does not reach).
"""

from __future__ import annotations

import io
import json
import pickle
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import shapefile
import shapely
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from calm_routes import network as C  # noqa: E402 - needs the path above
from calm_routes.area import blocks_name, jobs_name  # noqa: E402

# A block with no road's middle this near is ground the map does not cover.
FAR_M = 600.0


def read_blocks(meta: dict, region, census: Path) -> pd.DataFrame:
    shapely.prepare(region)
    parts, jobs = [], []
    for st in meta["states"]:
        with zipfile.ZipFile(census / blocks_name(st)) as z:
            dbf = next(n for n in z.namelist() if n.endswith(".dbf"))
            reader = shapefile.Reader(dbf=io.BytesIO(z.read(dbf)))
        fields = [f[0] for f in reader.fields[1:]]
        ix = [
            fields.index(k) for k in ("GEOID20", "INTPTLON20", "INTPTLAT20", "POP20", "HOUSING20")
        ]
        rows = [
            (rec[ix[0]], float(rec[ix[1]]), float(rec[ix[2]]), int(rec[ix[3]]), int(rec[ix[4]]))
            for rec in reader.iterRecords()
        ]
        b = pd.DataFrame(rows, columns=["geoid", "lon", "lat", "pop", "homes"])
        b = b[shapely.contains_xy(region, b.lon.values, b.lat.values)]
        C.log("state", st, "blocks in the region", len(b))
        parts.append(b)
        jobs.append(
            pd.read_csv(
                census / jobs_name(st, meta["lodes_year"]),
                dtype={"w_geocode": str},
                usecols=["w_geocode", "C000"],
            )
        )
    blocks = pd.concat(parts, ignore_index=True)
    wac = pd.concat(jobs, ignore_index=True)
    blocks["jobs"] = (
        blocks.geoid.map(dict(zip(wac.w_geocode, wac.C000, strict=True))).fillna(0).astype(int)
    )
    blocks["county"] = blocks.geoid.str[:5]
    blocks["in_area"] = blocks.county.isin(meta["area"])
    return blocks


def _flag(column: pd.Series) -> np.ndarray:
    return column.fillna("").astype(str).str.lower().isin(["t", "true", "1"]).to_numpy()


def read_roads(path: Path, names: dict, clip, zone) -> pd.DataFrame:
    text = {c: "string" for c in ("rule", "facility", "map_class", "sidepath_name", "geom")}
    flags = ("closed", "walk_bike", "mtb_only")
    roads = pd.read_csv(
        path, dtype=text | dict.fromkeys(flags, "string"), keep_default_na=False, na_values=[""]
    )
    for c in flags:
        roads[c] = _flag(roads[c])
    for c in ("rule", "facility", "map_class", "sidepath_name"):
        roads[c] = roads[c].astype(object).where(roads[c].notna(), None)
    roads["geom"] = shapely.from_wkb([bytes.fromhex(g) for g in roads.geom])
    shapely.prepare(clip)
    shapely.prepare(zone)
    roads = roads[shapely.intersects(clip, roads.geom.to_numpy())].reset_index(drop=True)
    roads["in_area"] = shapely.intersects(zone, roads.geom.to_numpy())
    tags = [names.get(str(w)) or {} for w in roads.osm_way_id]
    roads["name"] = pd.Series([t.get("name") for t in tags], dtype=object)
    roads["highway"] = pd.Series([t.get("highway") for t in tags], dtype=object)
    return roads


def read_junctions(path: Path, clip) -> pd.DataFrame:
    J = pd.read_csv(
        path, dtype={"junction": str, "control": str}, keep_default_na=False, na_values=[""]
    )
    shapely.prepare(clip)
    J = J[shapely.contains_xy(clip, J.lon.values, J.lat.values)].reset_index(drop=True)
    # To a tenth, as the open data download gives them.
    for c in ("cross_lts", "cross_delay_s"):
        J[c] = [round(v, 1) for v in J[c].astype(float)]
    return J


def main(work: str, map_dir: str, census: str) -> int:
    t0 = time.time()
    work_, out = Path(work), Path(map_dir)
    meta = C.read_meta(work_)
    with (work_ / "area.pkl").open("rb") as f:
        A = pickle.load(f)
    blocks = read_blocks(meta, A["region"], Path(census))
    blocks.to_pickle(out / "blocks.pkl")
    names = json.loads((out / "names.json").read_text(encoding="utf-8"))
    roads = read_roads(out / "roads.csv", names, A["road_clip"], A["zone"])
    if roads.empty:
        print("the map has no roads in this area: it does not cover it", file=sys.stderr)
        return 1
    roads.to_pickle(out / "roads.pkl")
    J = read_junctions(out / "junctions.csv", A["junction_clip"])
    J.to_pickle(out / "junctions.pkl")

    mids = np.array([np.asarray(g.coords)[len(g.coords) // 2] for g in roads.geom])
    d, _ = cKDTree(C.line_m(mids)).query(np.c_[C.proj(blocks.lon.values, blocks.lat.values)])
    far = d > FAR_M
    stats = {
        "blocks": len(blocks),
        "blocks_in_area": int(blocks.in_area.sum()),
        "homes": int(blocks.homes.sum()),
        "jobs": int(blocks.jobs.sum()),
        "homes_in_area": int(blocks.homes[blocks.in_area].sum()),
        "jobs_in_area": int(blocks.jobs[blocks.in_area].sum()),
        "homes_far": int(blocks.homes[far].sum()),
        "jobs_far": int(blocks.jobs[far].sum()),
        "homes_far_in_area": int(blocks.homes[far & blocks.in_area].sum()),
        "segments": len(roads),
        "segments_in_zone": int(roads.in_area.sum()),
        "ways": int(roads.osm_way_id.nunique()),
        "ways_not_in_extract": int(
            (~pd.Series(roads.osm_way_id.unique()).astype(str).isin(names.keys())).sum()
        ),
        "junction_nodes": len(J),
        "junction_nodes_rated_to_cross": int(J.cross_lts.notna().sum()),
    }
    (out / "load.json").write_text(json.dumps(stats, indent=1) + "\n", encoding="utf-8")
    C.log(json.dumps(stats))
    C.log(roads.map_class.value_counts(dropna=False).to_string())
    C.log(roads.lts.value_counts().sort_index().to_string())
    C.log(J.control.value_counts().to_string())
    C.log("done", f"{time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("usage: load.py WORK MAP_DIR CENSUS_DIR")
    sys.exit(main(*sys.argv[1:]))
