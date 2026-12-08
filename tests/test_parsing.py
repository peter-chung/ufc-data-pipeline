"""HTML parsing helpers, against small fixtures shaped like ufcstats' pages."""

from bs4 import BeautifulSoup

from scrapers.ufcstats.parsing import (
    absolute_url,
    extract_id_from_href,
    fight_row_link,
    fight_rows,
    parse_fight_metadata,
    parse_label_value_box,
    parse_stacked_cell,
)


def soup(html: str):
    return BeautifulSoup(html, "lxml")


def test_parse_stacked_cell_reads_both_fighters():
    td = soup("<td><p> 11 of 31 </p><p>8 of 36</p></td>").td

    assert parse_stacked_cell(td) == ("11 of 31", "8 of 36")


def test_parse_stacked_cell_pads_missing_and_blank_values():
    assert parse_stacked_cell(soup("<td><p>0</p></td>").td) == ("0", None)
    assert parse_stacked_cell(soup("<td><p></p><p>--</p></td>").td) == (None, "--")


def test_parse_label_value_box_skips_items_without_a_label():
    box = soup(
        """<ul>
             <li><i>Height:</i> 6' 4"</li>
             <li><i>STANCE:</i>Orthodox</li>
             <li>no label here</li>
           </ul>"""
    ).ul

    assert parse_label_value_box(box) == {"Height": "6' 4\"", "STANCE": "Orthodox"}


def test_extract_id_from_href_ignores_a_trailing_slash():
    assert extract_id_from_href("http://ufcstats.com/fighter-details/009341ed974bad72/") == "009341ed974bad72"
    assert extract_id_from_href("http://ufcstats.com/fight-details/7de3df8199eafe71") == "7de3df8199eafe71"


def test_parse_fight_metadata_reads_inline_and_trailing_values():
    # "Details:" has its value after the label's container, not inside it.
    content = soup(
        """<div>
             <p class="b-fight-details__text">
               <i class="b-fight-details__text-item_first">
                 <i class="b-fight-details__label">Method:</i>
                 <i style="font-style: normal">KO/TKO</i>
               </i>
               <i class="b-fight-details__text-item">
                 <i class="b-fight-details__label">Round:</i> 2
               </i>
               <i class="b-fight-details__text-item">
                 <i class="b-fight-details__label">Time:</i> 4:58
               </i>
             </p>
             <p class="b-fight-details__text">
               <i class="b-fight-details__text-item">
                 <i class="b-fight-details__label">Details:</i>
               </i>
               Punch to Head At Distance
             </p>
           </div>"""
    ).div

    assert parse_fight_metadata(content) == {
        "Method": "KO/TKO",
        "Round": "2",
        "Time": "4:58",
        "Details": "Punch to Head At Distance",
    }


def test_absolute_url_resolves_ufcstats_relative_links():
    # Since late November 2026 ufcstats links relatively.
    assert absolute_url("/event-details/a1bf037613180253") == "http://ufcstats.com/event-details/a1bf037613180253"
    assert absolute_url("http://ufcstats.com/fight-details/87d2") == "http://ufcstats.com/fight-details/87d2"
    assert absolute_url(None) is None


def test_fight_rows_accept_the_new_and_old_link_attributes():
    table = soup(
        """<table>
             <tr><th>Fighter</th></tr>
             <tr data-href="/fight-details/new1"><td>a</td></tr>
             <tr data-link="http://ufcstats.com/fight-details/old1"><td>b</td></tr>
           </table>"""
    ).table

    rows = fight_rows(table)

    assert [fight_row_link(row) for row in rows] == [
        "/fight-details/new1",
        "http://ufcstats.com/fight-details/old1",
    ]
