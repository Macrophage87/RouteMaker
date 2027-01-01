"""Plan's and the cards' server words in Spanish (`routemaker.lang.es`, `lang_es_plan`)."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from routemaker import lang
from routemaker.lang_es import ES
from routemaker.lang_es_plan import ES_PLAN

SRC = Path(__file__).resolve().parents[1] / "src"
_PLACE = re.compile(r"\{(\w+)\}")


def passed() -> set[str]:
    """Every phrase the code passes to `lang.es` as written: es("...") or lang.es("...")."""
    found = set()
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "es(" not in text:
            continue
        for node in ast.walk(ast.parse(text)):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            name = node.func.attr if isinstance(node.func, ast.Attribute) else None
            on = node.func.value if name else None
            if name == "es" and isinstance(on, ast.Name) and on.id == "lang":
                first = node.args[0]
                branches = [first.body, first.orelse] if isinstance(first, ast.IfExp) else [first]
                found |= {b.value for b in branches if isinstance(b, ast.Constant)}
    return found


def test_every_phrase_passed_has_its_spanish():
    assert sorted(p for p in passed() if p not in ES_PLAN and p not in ES) == []


@pytest.mark.parametrize("english", sorted(ES_PLAN))
def test_the_places_are_kept(english):
    assert sorted(_PLACE.findall(ES_PLAN[english])) == sorted(_PLACE.findall(english))


def test_only_spanish_reads_it(monkeypatch):
    monkeypatch.setitem(ES_PLAN, "Test road, {n} lanes", "Vía de prueba, {n} carriles")
    with lang.speaking("es"):
        assert lang.es("Test road, {n} lanes", n=2) == "Vía de prueba, 2 carriles"
    for code in ("en", "fr"):
        with lang.speaking(code):
            assert lang.es("Test road, {n} lanes", n=2) == "Test road, 2 lanes"
