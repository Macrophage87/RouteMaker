"""The Calm routes simulation (docs/OPERATIONS.md, "The Calm routes simulation").

100,000 trips from homes to jobs and homes are drawn from Census data for a set of counties and
ridden over our rated roads and rated crossings. It counts the trips with a calm way there, and
ranks the busy stretches and crossings whose fix would give the most trips one.

    area.py      the counties' outlines, the Census files the area needs
    names.py     street names and highway tags from the OSM extract
    load.py      homes, jobs, roads and rated crossings for the area
    build.py     the calm network and the fixes to try, once per reading of LTS 2.5
    trips.py     the trips, and what every fix does for them where LTS 2.5 is a barrier
    score.py     the same where LTS 2.5 is calm
    places.py    the fixes grouped into places, ranked
    detours.py   the calm way around each top place today
    report.py    ranked.csv, ranked.geojson, map.png
    summary.py   SUMMARY.md
    run.py       all of it, for one map or two

Every step runs as `python3 -I STEP.py ...` and reads downloaded data from other folders.
"""
