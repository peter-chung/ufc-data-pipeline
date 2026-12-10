"""Write the Tableau tables to the Google Sheet behind the Tableau Public
dashboard. Tableau Public can't read BigQuery, but it can read a Google Sheet
and refresh from it daily, so the pipeline refreshes the Sheet every night.

Each dbt model in TABS goes to its own tab: cleared, resized to fit, then
written in chunks, with plain-English headers ("event_date" -> "Event Date")
and real Sheets dates so Tableau recognises them.

    python -m tableau.update_sheet              # needs TABLEAU_SHEET_ID
    python -m tableau.update_sheet --dry-run    # row counts and a sample; writes nothing

Without TABLEAU_SHEET_ID it skips: the Sheet is optional for the pipeline.
"""

import argparse
import datetime as dt
import os
import sys

import google.auth
from google.auth.transport.requests import AuthorizedSession

from warehouse.client import new_bigquery_client
from warehouse.loader import PROJECT

# Sheet tab -> dbt model (dbt/models/marts/tableau)
TABS = {
    "Fights": "tableau_fights",
    "Fighter Fights": "tableau_fighter_fights",
}
SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"
SHEETS_SCOPE = "https://www.googleapis.com/auth/spreadsheets"
ROWS_PER_REQUEST = 4000
# Sheets counts dates as days since this day.
SHEETS_EPOCH = dt.date(1899, 12, 30)

# Words kept upper-case in headers.
ACRONYMS = {"id": "ID", "ko": "KO", "tko": "TKO"}


def header(column: str) -> str:
    """event_date -> Event Date, fight_id -> Fight ID."""
    return " ".join(ACRONYMS.get(word, word.capitalize()) for word in column.split("_"))


def cell(value):
    """A BigQuery value as a Sheets cell: dates as Sheets date serials (formatted
    as dates afterwards), missing values as empty cells, the rest as is."""
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        return value.isoformat()
    if isinstance(value, dt.date):
        return (value - SHEETS_EPOCH).days
    return value


def chunks(rows: list, size: int = ROWS_PER_REQUEST):
    """(first row index, rows) pieces of at most `size` rows."""
    for start in range(0, len(rows), size):
        yield start, rows[start : start + size]


def read_model(client, model: str) -> tuple[list[str], list[list], list[int]]:
    """(headers, rows, indexes of date columns) for one dbt model."""
    result = client.query(f"select * from `{PROJECT}.analytics.{model}`").result()
    columns = [field.name for field in result.schema]
    date_columns = [i for i, field in enumerate(result.schema) if field.field_type == "DATE"]
    rows = [[cell(row[column]) for column in columns] for row in result]
    return [header(column) for column in columns], rows, date_columns


class Sheet:
    """The few Sheets API calls needed to replace a tab's contents."""

    def __init__(self, sheet_id: str):
        credentials, _ = google.auth.default(scopes=[SHEETS_SCOPE])
        self.session = AuthorizedSession(credentials)
        self.url = f"{SHEETS_API}/{sheet_id}"

    def _call(self, method: str, url: str, **kwargs):
        response = self.session.request(method, url, timeout=120, **kwargs)
        if not response.ok:
            raise RuntimeError(f"Sheets API {response.status_code}: {response.text[:500]}")
        return response.json()

    def tab_ids(self) -> dict[str, int]:
        info = self._call("GET", self.url, params={"fields": "sheets.properties"})
        return {s["properties"]["title"]: s["properties"]["sheetId"] for s in info["sheets"]}

    def batch_update(self, requests: list[dict]):
        return self._call("POST", f"{self.url}:batchUpdate", json={"requests": requests})

    def replace_tab(self, title: str, headers: list[str], rows: list[list], date_columns: list[int]):
        ids = self.tab_ids()
        if title not in ids:
            reply = self.batch_update([{"addSheet": {"properties": {"title": title}}}])
            ids[title] = reply["replies"][0]["addSheet"]["properties"]["sheetId"]
        tab_id = ids[title]

        # Clear, then size the grid to exactly header + rows, so nothing stale
        # is left behind when the data shrinks.
        self._call("POST", f"{self.url}/values/'{title}':clear")
        self.batch_update(
            [
                {
                    "updateSheetProperties": {
                        "properties": {
                            "sheetId": tab_id,
                            "gridProperties": {
                                "rowCount": len(rows) + 1,
                                "columnCount": len(headers),
                                "frozenRowCount": 1,
                            },
                        },
                        "fields": "gridProperties(rowCount,columnCount,frozenRowCount)",
                    }
                }
            ]
        )

        # RAW, so nothing is reinterpreted (an id like "1e10ab..." stays text).
        self._call(
            "PUT",
            f"{self.url}/values/'{title}'!A1",
            params={"valueInputOption": "RAW"},
            json={"values": [headers]},
        )
        for start, piece in chunks(rows):
            self._call(
                "PUT",
                f"{self.url}/values/'{title}'!A{start + 2}",
                params={"valueInputOption": "RAW"},
                json={"values": piece},
            )

        if date_columns:
            self.batch_update(
                [
                    {
                        "repeatCell": {
                            "range": {
                                "sheetId": tab_id,
                                "startRowIndex": 1,
                                "startColumnIndex": column,
                                "endColumnIndex": column + 1,
                            },
                            "cell": {
                                "userEnteredFormat": {
                                    "numberFormat": {"type": "DATE", "pattern": "yyyy-mm-dd"}
                                }
                            },
                            "fields": "userEnteredFormat.numberFormat",
                        }
                    }
                    for column in date_columns
                ]
            )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dry-run", action="store_true", help="print row counts; write nothing")
    args = parser.parse_args(argv)

    sheet_id = os.environ.get("TABLEAU_SHEET_ID", "").strip()
    if not sheet_id and not args.dry_run:
        print("TABLEAU_SHEET_ID not set; skipping the Tableau sheet update")
        return 0

    with new_bigquery_client(project=PROJECT) as client:
        tables = {title: read_model(client, model) for title, model in TABS.items()}

    for title, (headers, rows, _) in tables.items():
        print(f"{title}: {len(rows):,} rows x {len(headers)} columns")
    if args.dry_run:
        headers, rows, _ = tables["Fights"]
        print("Fights headers:", headers)
        print("First row:", rows[0] if rows else None)
        return 0

    sheet = Sheet(sheet_id)
    for title, (headers, rows, date_columns) in tables.items():
        sheet.replace_tab(title, headers, rows, date_columns)
        print(f"Wrote {title}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
