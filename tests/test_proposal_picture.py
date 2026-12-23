"""The picture of a proposed change (core.proposal_picture): a PNG with the change, each trip
before and after, and the caveat."""

from __future__ import annotations

from core import proposal_picture


def test_it_draws_a_png() -> None:
    png = proposal_picture.draw(
        {
            "title": "What if: a protected lane on Q St",
            "subtitle": "The change rated LTS 1, every other street as today.",
            "change_line": [[-77.03, 38.911], [-77.01, 38.911]],
            "trips": [
                {
                    "label": "Dupont Circle to the MBT",
                    "today_line": [[-77.043, 38.909], [-77.02, 38.905], [-77.003, 38.912]],
                    "after_line": [[-77.043, 38.909], [-77.03, 38.911], [-77.003, 38.912]],
                    "words": "Today 3.0 mi, 0.8 busy mi. With the change 2.2 mi, 0.0 busy mi.",
                }
            ],
            "caveat": "Best case: the change is taken as LTS 1 end to end. " * 4,
        }
    )
    assert png is not None and png.startswith(b"\x89PNG")


def test_nothing_to_draw_without_the_change() -> None:
    assert proposal_picture.draw({"change_line": [], "trips": []}) is None


def test_a_phones_curly_quotes_and_accents_are_drawn_as_their_plain_letters() -> None:
    from core import route_picture, share_preview

    def drawn(words: str) -> bytes:
        canvas = route_picture.Canvas(400, 60)
        canvas.text(5, 40, words, small=False)
        return bytes(canvas.px)

    assert drawn("Ben\u2019s Caf\u00e9 \u2026") == drawn("Ben's Cafe ...")
    assert drawn("Ben\u2019s") != drawn("Ben?s")
    assert share_preview.text_width("Caf\u00e9 \u2013 \u2026") == share_preview.text_width(
        "Cafe - ..."
    )
