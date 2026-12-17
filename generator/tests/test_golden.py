"""Golden-file tests: the deck and workbook structure match the approved example pack's committed summaries.

Structure, not bytes: see tests/golden.py for what is compared and how to regenerate the goldens deliberately.
"""
import copy

import pytest

import golden


@pytest.fixture(scope="module")
def fresh(tmp_path_factory):
    deck, book = golden.render_fresh(str(tmp_path_factory.mktemp("golden")))
    return golden.deck_summary(deck), golden.workbook_summary(book)


def test_fresh_deck_matches_golden(fresh):
    assert not golden.differences(fresh[0], golden.load_golden(golden.DECK_GOLDEN))


def test_fresh_workbook_matches_golden(fresh):
    assert not golden.differences(fresh[1], golden.load_golden(golden.BOOK_GOLDEN))


def test_committed_example_pack_matches_golden():
    deck, book = golden.committed()
    assert not golden.differences(golden.deck_summary(deck), golden.load_golden(golden.DECK_GOLDEN))
    assert not golden.differences(golden.workbook_summary(book), golden.load_golden(golden.BOOK_GOLDEN))


def test_golden_records_the_expected_structure():
    deck, book = golden.load_golden(golden.DECK_GOLDEN), golden.load_golden(golden.BOOK_GOLDEN)
    assert deck["slide_count"] == len(deck["slides"]) == 14
    assert sum(len(s["charts"]) for s in deck["slides"]) == 4
    assert all(s["placeholders"][0]["type"] == "TITLE" and s["title"] for s in deck["slides"])
    assert len(book["tab_names"]) == 11 and book["formula_count"] == sum(len(t["formulas"]) for t in book["tabs"])


@pytest.mark.parametrize("change", ["layout", "title", "series", "formula", "tab"])
def test_a_structural_change_is_caught(fresh, change):
    deck, book = copy.deepcopy(fresh)
    if change == "layout":
        deck["slides"][3]["layout"] = "RJL Dark"
    elif change == "title":
        deck["slides"][3]["title"] += " (edited)"
    elif change == "series":
        next(s for s in deck["slides"] if s["charts"])["charts"][0]["series"].pop()
    elif change == "formula":
        tab = next(t for t in book["tabs"] if t["formulas"])
        k = next(iter(tab["formulas"]))
        tab["formulas"][k] = "=A1"
    else:
        book["tab_names"].pop()
    diff = golden.differences(deck, golden.load_golden(golden.DECK_GOLDEN)) + golden.differences(book, golden.load_golden(golden.BOOK_GOLDEN))
    assert diff
