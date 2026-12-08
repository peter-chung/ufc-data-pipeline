"""Playwright browser lifecycle and page-navigation helpers.

Generic Chromium launch/close management (`new_browser`) plus the
ufcstats-specific wait strategy (`goto_ufcstats`), used by every
scraper module that needs a page.
"""

import random
import time
import traceback
from contextlib import contextmanager

from bs4 import BeautifulSoup

from scrapers.ufcstats.parsing import absolute_url
from playwright.sync_api import (
    Playwright,
)
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import (
    sync_playwright,
)

MAX_RETRY_ATTEMPTS = 3


def main():
    with sync_playwright() as playwright:
        with new_browser(playwright) as browser:
            url = "http://ufcstats.com/fighter-details/262d32ebda89efc4"
            page = browser.new_page()

            content = goto_ufcstats(page, url)
            print(content)


@contextmanager
def new_browser(playwright: Playwright, headless: bool = True):
    browser = playwright.chromium.launch(headless=headless)
    try:
        yield browser
    finally:
        browser.close()


def _wait_until_filled_in(page, timeout_ms):
    """Since late November 2026 ufcstats fills its list pages in after the
    table first appears: reading at that point got about 140 of 800+ events.
    Waiting for the network to go quiet gets the whole page. If it never
    does, read what's there rather than fail."""
    try:
        page.wait_for_load_state("networkidle", timeout=timeout_ms)
    except PlaywrightTimeoutError:
        print(f"Page never went network-idle, reading it as is: {page.url}")


def goto_ufcstats(page, url, wait_selector="table", timeout_ms=20000):
    # A relative link ("/event-details/...") can't be navigated to directly.
    url = absolute_url(url)
    last_error = None

    for _ in range(MAX_RETRY_ATTEMPTS):
        delay_in_seconds = random.uniform(1, 3)
        try:
            page.goto(url, wait_until="domcontentloaded")
            page.wait_for_selector(wait_selector, timeout=timeout_ms)
            _wait_until_filled_in(page, timeout_ms)
        except PlaywrightTimeoutError as e:
            print(e)
            last_error = e
            traceback.print_exc()
        else:
            return BeautifulSoup(page.content(), "lxml")
        finally:
            # rate limit
            time.sleep(delay_in_seconds)

    raise last_error


if __name__ == "__main__":
    main()
