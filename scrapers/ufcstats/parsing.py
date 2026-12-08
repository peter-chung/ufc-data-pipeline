from urllib.parse import urljoin

from bs4.element import Tag

UFCSTATS_BASE_URL = "http://ufcstats.com/"


def main(): ...


def parse_stacked_cell(td: Tag) -> tuple[str | None, str | None]:
    paragraphs = td.find_all("p")
    values = [p.get_text(strip=True) or None for p in paragraphs]
    while len(values) < 2:
        values.append(None)

    return values[0], values[1]


def parse_label_value_box(box: Tag) -> dict[str, str]:
    result = {}
    list_items = box.find_all("li")
    for item in list_items:
        label_tag = item.find("i")
        if label_tag is None:
            continue
        label = label_tag.get_text(strip=True).rstrip(":")
        value = item.get_text().replace(label_tag.get_text(), "", 1).strip()
        result[label] = value

    return result


def absolute_url(href: str | None) -> str | None:
    """ufcstats links as full URLs. Since late November 2026 its pages link
    relatively ("/event-details/<id>"), which the browser can't navigate to
    on its own; full URLs pass through unchanged."""
    return urljoin(UFCSTATS_BASE_URL, href) if href else href


def fight_row_link(row: Tag) -> str | None:
    """A fight table row's link to its fight page. ufcstats renamed the
    attribute from data-link to data-href; either works."""
    return row.get("data-href") or row.get("data-link")


def fight_rows(table: Tag) -> list[Tag]:
    """The rows of a fight table that link to a fight (not the header)."""
    return [row for row in table.find_all("tr") if fight_row_link(row)]


def extract_id_from_href(href: str) -> str:
    path_segments = href.rstrip("/").split("/")

    return path_segments[-1]


def parse_fight_metadata(content: Tag) -> dict[str, str]:
    result = {}
    label_tags = content.find_all("i", class_="b-fight-details__label")

    for label_tag in label_tags:
        item = label_tag.parent
        label = label_tag.get_text(strip=True).rstrip(":")
        value = item.get_text().replace(label_tag.get_text(), "", 1).strip()

        if not value:
            value = item.parent.get_text().replace(item.get_text(), "", 1).strip()

        result[label] = value

    return result


if __name__ == "__main__":
    main()
