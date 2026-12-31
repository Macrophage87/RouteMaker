"""The re-rate agent's questions, sent through the Message Batches API at half price.

The owner, 2026-12-27: "Also do a batch submission". The questions, model and effort are the ones
asked one at a time before; only the way they are sent changed (`core.rerate_agent`).

`ask_all` asks one question of every road of a job: the first road directly, so the brief is in the
prompt cache (kept an hour) when the batch reads it, and the rest as one batch, looked at every
`POLL_S`. A road the batch's model declined is asked again directly, where the server-side fallback
can answer (a batch cannot carry one). So is one whose batch expired (24 hours) or was stopped
before it was asked: sent in another batch, 146 roads came back unasked night after night and no
new road was taken (2026-12-30 and 31). The job is plain data the caller saves after each step, so a
run that ends before its batch does goes on with it the next night.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable

from .junction_batch import Caller

log = logging.getLogger(__name__)

POLL_S = 30  # our default, unmeasured
DISCOUNT = 0.5  # a batch's price, of the list price (Anthropic's docs, 2026-12)


class Unreachable(Exception):
    """The service cannot be reached now, whichever road is asked about."""


def answer_of(message) -> dict:
    if message.stop_reason != "end_turn":
        raise ValueError(f"the answer stopped ({message.stop_reason})")
    # The last text: where one model declined and another went on, the answer is the second's.
    text = [b.text for b in message.content if b.type == "text"][-1]
    if "\\u0000" in text:
        raise ValueError("a character Postgres cannot keep")
    return json.loads(text)


def ask_now(caller: Caller, params: dict):
    return caller.call(
        lambda client: client.beta.messages.create(
            betas=["server-side-fallback-2026-07-01"], fallbacks="default", **params
        )
    )


def ask_all(
    job: dict,
    stage: str,
    params_of: Callable[[dict], dict],
    caller: Caller,
    *,
    spend,
    save: Callable[[], None],
    late: Callable[[], bool],
    sleep: Callable[[float], None],
    failed: Callable[[dict, Exception], None],
) -> bool:
    """Put each road's answer to `stage` in `road[stage]`; True once every road of `job` has one.
    A road that gets none leaves the job (`failed`). False when it is `late`, the batch still
    running or roads still to ask: `job` then holds where to go on. `Unreachable` when the service
    is: the job keeps what was answered."""

    def keep(road: dict, message, batched: bool) -> None:
        road["usd"] = road.get("usd", 0.0) + spend.add(message.usage, batched)
        if batched and message.stop_reason == "refusal":
            road["direct"] = stage
            return
        try:
            road[stage] = answer_of(message)
        except (ValueError, IndexError) as error:
            drop(road, error)

    def drop(road: dict, error: Exception) -> None:
        job["roads"].remove(road)
        failed(road, error)

    while True:
        todo = [road for road in job["roads"] if stage not in road]
        if job.get("batch"):
            batch, by_key = job["batch"], {road["key"]: road for road in todo}
            try:
                if not _ended(batch["id"], caller, late, sleep):
                    return False
                # Read whole inside the call, so a refused sign-in part-way starts it over.
                results = caller.call(lambda c, b=batch["id"]: list(c.messages.batches.results(b)))
            except Exception as error:
                if not _gone(error):
                    raise Unreachable(type(error).__name__) from error  # read later
                log.info("re-rate agent: batch %s lost (%s)", batch["id"], type(error).__name__)
                results = []
            job["batch"] = None
            for result in results:
                road = by_key.pop(batch["keys"][int(result.custom_id[1:])], None)
                if road is None:
                    continue
                if result.result.type == "succeeded":
                    keep(road, result.result.message, batched=True)
                elif result.result.type == "errored":
                    drop(road, RuntimeError("the batch request errored"))
                else:  # expired or canceled: not asked, not billed
                    road["direct"] = stage
                    job["unasked"] = job.get("unasked", 0) + 1
            for road in by_key.values():
                drop(road, RuntimeError("no answer in the batch"))
            save()
            continue
        if not todo:
            return True
        if late():
            return False
        # Directly: the first of all, and those a batch did not answer.
        road = next((r for r in todo if r.get("direct") == stage), None)
        if road is None and job.get("first") != stage:
            road, job["first"] = todo[0], stage
        try:
            if road is not None:
                keep(road, ask_now(caller, params_of(road)), batched=False)
            else:
                sent = [{"custom_id": f"r{n}", "params": params_of(r)} for n, r in enumerate(todo)]
                batch = caller.call(lambda c, s=sent: c.messages.batches.create(requests=s))
                job["batch"] = {"id": batch.id, "keys": [r["key"] for r in todo]}
        except Exception as error:
            # A batch that is not taken is no road's own failure: the answers so far are kept.
            if road is None or service_down(error):
                raise Unreachable(f"{type(error).__name__}: {error}"[:300]) from error
            drop(road, error)
        save()


def stop(batch: str, caller: Caller) -> None:
    """Ends a batch still out from the night before: what it answered is kept."""
    try:
        caller.call(lambda c: c.messages.batches.cancel(batch))
    except Exception as error:  # noqa: BLE001 - ended already, or looked at again below
        log.info("re-rate agent: batch %s not stopped (%s)", batch, type(error).__name__)


def _ended(batch: str, caller: Caller, late, sleep) -> bool:
    while True:
        try:
            got = caller.call(lambda c: c.messages.batches.retrieve(batch))
            if got.processing_status == "ended":
                return True
        except Exception as error:
            if _gone(error) or late():
                raise
        if late():
            return False
        sleep(POLL_S)


def _gone(error: Exception) -> bool:
    """Whether the service no longer has the batch or its results (kept 29 days)."""
    import anthropic

    # The SDK's own plain error: the batch has no results to read.
    no_results = type(error) is anthropic.AnthropicError
    return no_results or getattr(error, "status_code", None) == 404


def service_down(error: Exception) -> bool:
    """Whether an ask failed for want of the service (no connection, a refused sign-in, no credit,
    a rate limit, a server error), which any other road's would have too."""
    import anthropic

    if isinstance(error, anthropic.APITimeoutError):
        return False  # may be this road's own: a long answer
    status = getattr(error, "status_code", None) or 0
    return (
        isinstance(
            error,
            (ConnectionError, anthropic.APIConnectionError, anthropic.WorkloadIdentityError),
        )
        or status in (401, 402, 403, 429)
        or status >= 500
    )
