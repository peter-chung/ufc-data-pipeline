"""Fight-page stat tables and corner order (no browser: the helpers take parsed HTML)."""

from bs4 import BeautifulSoup

import pytest

from scrapers.ufcstats.event_scraper import (
    _apply_stat_row,
    _iter_round_rows,
    _put_in_corner_order,
    check_scrape_succeeded,
)
from scrapers.ufcstats.models import Fight, FighterRef, FighterRoundStats

ROUND_HEAD = "b-fight-details__table-row b-fight-details__table-row_type_head"


def stat_row(sig_str_1: str, sig_str_2: str) -> str:
    return f"""<tr>
      <td>
        <p><a href="http://ufcstats.com/fighter-details/red1">Red</a></p>
        <p><a href="http://ufcstats.com/fighter-details/blue2">Blue</a></p>
      </td>
      <td><p>0</p><p>1</p></td>
      <td><p>{sig_str_1}</p><p>{sig_str_2}</p></td>
    </tr>"""


def test_iter_round_rows_reads_the_totals_table_as_round_none():
    table = BeautifulSoup(
        f"<table><thead><tr><th>Fighter</th></tr></thead><tbody>{stat_row('23 of 45', '48 of 94')}</tbody></table>",
        "lxml",
    ).table

    rows = list(_iter_round_rows(table))

    assert [round_number for round_number, _ in rows] == [None]


def test_iter_round_rows_numbers_each_round_from_its_marker():
    # Per-round tables: a normal header with an empty body, then a "Round N"
    # marker thead before each round's tbody.
    table = BeautifulSoup(
        f"""<table>
              <thead><tr><th>Fighter</th></tr></thead>
              <tbody></tbody>
              <thead class="{ROUND_HEAD}"><tr><th>Round 1</th></tr></thead>
              <tbody>{stat_row('11 of 25', '26 of 51')}</tbody>
              <thead class="{ROUND_HEAD}"><tr><th>Round 2</th></tr></thead>
              <tbody>{stat_row('12 of 20', '22 of 43')}</tbody>
            </table>""",
        "lxml",
    ).table

    rows = list(_iter_round_rows(table))

    assert [round_number for round_number, _ in rows] == [1, 2]


def test_iter_round_rows_reads_round_markers_that_are_tbodys():
    # ufcstats' markup since late November 2026: the "Round N" markers are
    # tbodys, holding a single header cell, not theads.
    table = BeautifulSoup(
        f"""<table>
              <thead class="b-fight-details__table-head_rnd"><tr><th>Fighter</th></tr></thead>
              <tbody class="b-fight-details__table-row_type_head"><tr><th colspan="10">Round 1</th></tr></tbody>
              <tbody>{stat_row('19 of 28', '7 of 20')}</tbody>
              <tbody class="b-fight-details__table-row_type_head"><tr><th colspan="10">Round 2</th></tr></tbody>
              <tbody>{stat_row('25 of 40', '15 of 31')}</tbody>
            </table>""",
        "lxml",
    ).table

    rows = list(_iter_round_rows(table))

    assert [round_number for round_number, _ in rows] == [1, 2]
    assert all(row.find("td") is not None for _, row in rows)


def test_check_scrape_succeeded_fails_only_when_every_event_failed():
    check_scrape_succeeded(scraped=7, attempted=8)  # one flaky page: fine
    check_scrape_succeeded(scraped=0, attempted=0)  # nothing to do: fine
    with pytest.raises(RuntimeError, match="All 8 event pages failed"):
        check_scrape_succeeded(scraped=0, attempted=8)


def test_apply_stat_row_assigns_each_value_to_its_fighter():
    row = BeautifulSoup(f"<table><tbody>{stat_row('11 of 25', '26 of 51')}</tbody></table>", "lxml").tr
    stats = {"red1": FighterRoundStats(round=1), "blue2": FighterRoundStats(round=1)}

    _apply_stat_row(row, ["knockdowns", "sig_str"], stats)

    assert (stats["red1"].knockdowns, stats["red1"].sig_str) == ("0", "11 of 25")
    assert (stats["blue2"].knockdowns, stats["blue2"].sig_str) == ("1", "26 of 51")


def persons(*fighter_ids: str):
    html = "".join(
        f'<div class="b-fight-details__person">'
        f'<a class="b-fight-details__person-link" href="http://ufcstats.com/fighter-details/{fid}">x</a>'
        f"</div>"
        for fid in fighter_ids
    )
    return BeautifulSoup(html, "lxml").find_all("div", class_="b-fight-details__person")


def fight(first: str, second: str) -> Fight:
    return Fight(id="f1", link="", fighter_1=FighterRef(first, first), fighter_2=FighterRef(second, second))


def test_put_in_corner_order_swaps_when_the_fight_page_lists_them_the_other_way():
    # The event page lists the winner first; the fight page lists red first.
    bout = fight("winner_blue", "loser_red")

    _put_in_corner_order(bout, persons("loser_red", "winner_blue"))

    assert (bout.fighter_1.id, bout.fighter_2.id) == ("loser_red", "winner_blue")


def test_put_in_corner_order_leaves_matching_or_unexpected_order_alone():
    bout = fight("red", "blue")
    _put_in_corner_order(bout, persons("red", "blue"))
    assert (bout.fighter_1.id, bout.fighter_2.id) == ("red", "blue")

    # A fight page naming someone else: don't guess.
    _put_in_corner_order(bout, persons("blue", "someone_else"))
    assert (bout.fighter_1.id, bout.fighter_2.id) == ("red", "blue")
