"""Formatting the Tableau tables for the Google Sheet (no network)."""

import datetime as dt

from tableau.update_sheet import cell, chunks, header, main


def test_header_reads_as_plain_english():
    assert header("event_date") == "Event Date"
    assert header("fight_id") == "Fight ID"
    assert header("model_red_win_probability") == "Model Red Win Probability"
    assert header("red_sig_strikes_landed") == "Red Sig Strikes Landed"


def test_cell_converts_dates_to_sheets_serials():
    # Sheets counts days from 1899-12-30; 2026-12-05 is day 46361.
    assert cell(dt.date(2026, 12, 5)) == 46361
    assert cell(dt.date(1899, 12, 31)) == 1


def test_cell_keeps_other_values_and_blanks_missing_ones():
    assert cell(None) == ""
    assert cell(True) is True
    assert cell(25.0) == 25.0
    assert cell("1e10abcdef") == "1e10abcdef"  # written RAW, so it stays text
    assert cell(dt.datetime(2026, 12, 3, 12, 5)) == "2026-12-03T12:05:00"


def test_chunks_cover_every_row_once_with_their_offsets():
    rows = list(range(10))

    pieces = list(chunks(rows, size=4))

    assert [start for start, _ in pieces] == [0, 4, 8]
    assert [row for _, piece in pieces for row in piece] == rows


def test_without_a_sheet_id_it_skips(monkeypatch, capsys):
    monkeypatch.delenv("TABLEAU_SHEET_ID", raising=False)

    assert main([]) == 0
    assert "skipping" in capsys.readouterr().out
