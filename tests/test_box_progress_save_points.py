"""Every save point of the rebuild (`pipeline.checkpoint.SAVE_POINTS`) moved to another box by
scripts/cloud/box_progress.py: a job there with the run's key ends with the staging tables and
extracts of a rebuild nobody interrupted. The toy city and `finish` are
tests/test_rebuild_save_points.py's; the moving is tests/test_box_progress_postgis.py's.
"""

from __future__ import annotations

import functools

import pytest

pytest.importorskip("pipeline.context_store", reason="the rebuild has no earlier save points")

import test_box_progress_postgis as moving  # noqa: E402
import test_rebuild_save_points as points  # noqa: E402

pytestmark = moving.pytestmark
cloud = moving.cloud
env = points.env
states = points.states
stages_run = points.stages_run


@pytest.fixture
def uninterrupted(env, monkeypatch):
    """`points.uninterrupted`'s answer, for the first box as `moving.Box` lays it out."""
    first = moving.Box(*env)
    monkeypatch.setattr(points, "attempt", functools.partial(moving.attempt, run_key=moving.RUN))
    whole = points.attempt(first, skip=points.THROUGH_CLASSIFICATION)
    assert whole.error is None, whole.error
    answer = points.staging_tables(), points.extracts(first)
    points.checkpoint.reset_checkpoints(first.work)
    for variant in points.Variant:
        (first.work / f"{variant.value}.osm.pbf").unlink()
    return first, answer


def finishes_on_another_box(cloud, first, answer, kept, tmp_path, monkeypatch) -> None:
    assert cloud("push", first, "i-0a") == moving.box_progress.SENT
    second = moving.another_box(first, tmp_path / "second")
    moving.fresh_database()
    assert cloud("restore", second, "i-0b") == 0
    another_job = functools.partial(moving.attempt, run_key=moving.RUN, job_id=31)
    monkeypatch.setattr(points, "attempt", another_job)
    points.finish(second, answer, kept)


@pytest.mark.parametrize("stage", points.KEPT_AFTER, ids=lambda stage: stage.value)
def test_each_save_point_is_finished_on_another_box(
    uninterrupted, cloud, tmp_path, monkeypatch, stage
) -> None:
    first, answer = uninterrupted
    points.reclaimed_after(first, monkeypatch, stage)
    kept = points.KEPT_AFTER[stage]
    finishes_on_another_box(cloud, first, answer, kept, tmp_path, monkeypatch)


def test_the_derive_steps_already_done_are_not_done_again_on_another_box(
    uninterrupted, cloud, tmp_path, monkeypatch, stages_run
) -> None:
    first, answer = uninterrupted
    step = len(points.DERIVE) // 2
    owner, name = points.DERIVE[step]
    with monkeypatch.context() as patch:

        def dies(*args, **kwargs):
            raise points.Reclaimed

        patch.setattr(owner, name, dies)
        with pytest.raises(points.Reclaimed):
            points.attempt(first, skip=points.THROUGH_CLASSIFICATION)
    stages_run.clear()
    finishes_on_another_box(cloud, first, answer, points.SEGMENTS, tmp_path, monkeypatch)
    assert stages_run == points.DERIVE_NAMES[step:]
