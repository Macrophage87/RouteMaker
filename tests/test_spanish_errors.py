"""Every refusal a rider can be shown has its Spanish (the owner, 2026-12-31).

The API says its refusals in English, and the app reads some of those words, so they travel in
English and the app swaps them where it shows them (frontend/src/lib/serverSaid.ts), from its own
catalog (frontend/src/i18n/es.ts). A new refusal needs its line there; its `{places}` match whatever
the server filled in."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "src" / "core"
_ROW = re.compile(r'^  ("(?:[^"\\]|\\.)*"):\s*"', re.MULTILINE)
_PLACE = re.compile(r"\{\w*\}")

# Their words are a call's own: `_error(404, "...")`.
REFUSES = {"_error", "_stress_error", "_report311_refused", "_transit_refusal"}
# Helpers whose refusals api.py passes on as they are.
HELPERS = [
    "accounts", "bike_loop", "garmin", "garmin_courses", "junction_suggestions", "map_match",
    "mass_hazards", "reach", "ride_presence", "run_plan", "shared_routes",
    "signed_out_suggestions", "suggestions", "wahoo", "wahoo_routes",
]  # fmt: skip

# --- What needs no Spanish ---
# Reviewers' and admins' tools, and what the app never asks as a page: by the function that says it.
NOT_RIDERS = re.compile(
    r"^(stress_edit_|stress_suggestion_(review|approve|delete)|mass_hazard_(approve|delete)|"
    r"junction_suggestion_(approve|delete)|reviewed_closure_|closure_report_|review(_|$)|_sealed$|"
    r"offline_|usage_count|corridor_ways|gaps_near|_open$|tokens_from$|exchange$|user_id$)"
)
# A request the app never makes, told to whoever wrote it by hand: it names a field or a form.
MALFORMED = re.compile(
    r"\b[a-z]+_[a-z_0-9]+\b|\bobject\b|expected form|true or false|application/json|JSON|"
    r"Content-Length|NUL|the body is|\blon\b|longitude|is one of|unknown operator|"
    r"distinct indices|precision 6|^follow |^not an action|invalid request|has no reach|"
    r"^(Not a setting|Not part of|Not a (saved|kind|sealed)|Only an opened GPX|FIT file)|"
    r"^(this server has no|say which spot|level is a|description is text|text is \{|minutes are|"
    r"carrying |assist |An assistant only|A new version replaces|no matched shape)|"
    r"south less than north|north of its south|offline network|loop's triangles|"
    r"the line must be inside|"
    # The guards of the reviewers' and admins' tools.
    r"^(Only an instance admin|Only a RouteMaker reviewer|Sign in to (review|\{))"
)


def catalog() -> list[str]:
    text = (ROOT / "frontend" / "src" / "i18n" / "es.ts").read_text(encoding="utf-8")
    return [json.loads(key) for key in _ROW.findall(text)]


KEYS = catalog()
EXACT = {_PLACE.sub("{}", key) for key in KEYS}
# As serverSaid's own: a phrase needs a few fixed letters to claim a sentence.
PATTERNS = [
    re.compile("(.+?)".join(re.escape(part) for part in _PLACE.split(key)), re.DOTALL)
    for key in KEYS
    if "{" in key and len(re.sub(r"[^A-Za-z]", "", _PLACE.sub("", key))) >= 8
]


def has_spanish(said: str) -> bool:
    return said in EXACT or any(p.fullmatch(said) for p in PATTERNS)


def texts(node: ast.AST | None, names: dict[str, list[str]]) -> list[str]:
    """The sentences an expression can be, each place in them as "{}"."""
    if isinstance(node, ast.Constant):
        return [node.value] if isinstance(node.value, str) else []
    if isinstance(node, ast.JoinedStr):
        return ["".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)]
    if isinstance(node, ast.Tuple):  # (status, "...")
        return [text for part in node.elts for text in texts(part, names)]
    if isinstance(node, ast.IfExp):
        return texts(node.body, names) + texts(node.orelse, names)
    if isinstance(node, ast.Name):
        return names.get(node.id, [])
    return []


def assigned(body: ast.AST, names: dict[str, list[str]]) -> dict[str, list[str]]:
    found = dict(names)
    for node in ast.walk(body):
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            found[node.targets[0].id] = texts(node.value, names)
    # What is added to one is a sentence of its own ("... on this preset." and why).
    for node in ast.walk(body):
        if isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
            more = [text.strip() for text in texts(node.value, names)]
            found[node.target.id] = found.get(node.target.id, []) + more
    return found


def refusals(path: Path, helper: bool) -> set[tuple[str, str]]:
    """(function, sentence) for each refusal a module words."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    top: dict[str, list[str]] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            top[node.targets[0].id] = texts(node.value, {})
    found = set()
    for function in ast.walk(tree):
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        names = assigned(function, top)
        for node in ast.walk(function):
            said: list[ast.AST | None] = []
            if isinstance(node, ast.Dict):
                keys = [getattr(key, "value", None) for key in node.keys]
                said = [
                    v for k, v in zip(keys, node.values, strict=True) if k in ("error", "message")
                ]
            elif isinstance(node, ast.Call) and getattr(node.func, "id", "") in REFUSES:
                said = list(node.args)
            elif isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
                called = ast.unparse(node.exc.func)
                if helper or called == "ValueError":
                    said = list(node.exc.args)
            elif helper and isinstance(node, ast.Return) and function.name.endswith("_problem"):
                said = [node.value]
            for value in said:
                found |= {(function.name, text) for text in texts(value, names) if " " in text}
    return found


def missing(path: Path, helper: bool) -> list[str]:
    return sorted(
        {
            text
            for function, text in refusals(path, helper)
            if not NOT_RIDERS.match(function)
            and not MALFORMED.search(text)
            and not has_spanish(text)
        }
    )


def test_the_apis_refusals():
    assert missing(CORE / "api.py", helper=False) == []


@pytest.mark.parametrize("name", HELPERS)
def test_the_helpers_refusals(name):
    assert missing(CORE / f"{name}.py", helper=True) == []


def test_the_scan_reads_them():
    found = {text for _, text in refusals(CORE / "api.py", helper=False)}
    assert "The router is not answering; try again shortly." in found
    assert "the box is a refusal nobody wrote" not in found
    assert len(found) > 100
    assert not has_spanish("the box is a refusal nobody wrote")


def test_every_bike_rule_has_its_spanish():
    # core.transit _rule_said: "Metro: use the elevators ...", "None weekdays" as "no bikes ...".
    systems = json.loads((CORE / "transitdata" / "systems.json").read_text(encoding="utf-8"))
    rules = {s["bike"]["rule"] for s in systems["systems"] if s.get("bike", {}).get("rule")}
    rules |= {f"No bikes{rule[4:]}" for rule in rules if rule.startswith("None ")}
    assert sorted(rule for rule in rules if not has_spanish(rule)) == []
