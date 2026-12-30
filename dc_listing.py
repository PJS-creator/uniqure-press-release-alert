"""Read only the public uniQure listing. No saved sessions or sign-ins."""
import json
import sys
from pathlib import Path
from time import monotonic
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup

LIST = "https://gall.dcinside.com/mini/board/lists/?id=uniqure"
VIEW = "https://gall.dcinside.com/mini/board/view/?id=uniqure&no="
TARGET = "ㅎㅇ"


def post_id(url):
    parsed = urlsplit(url)
    query = parse_qs(parsed.query)
    if (parsed.scheme != "https" or parsed.netloc != "gall.dcinside.com"
            or parsed.path.rstrip("/") != "/mini/board/view"
            or query.get("id") != ["uniqure"] or len(query.get("no", [])) != 1):
        return None
    n = query["no"][0]
    return int(n) if n.isascii() and n.isdecimal() and len(n) <= 12 else None


def listing(html):
    rows = {}
    for row in BeautifulSoup(html, "html.parser").select("table.gall_list tbody tr[data-no]"):
        no = row.get("data-no", "")
        if not no.isdigit() or row.select_one("td.gall_tit .icon_notice"):
            continue
        subject = row.select_one("td.gall_subject")
        if subject and subject.get_text(strip=True) == "공지":
            continue
        byline = row.select_one("td.gall_writer")
        link = row.select_one("td.gall_tit a[href]")
        if not byline or not link or post_id(urljoin(LIST, link["href"])) != int(no):
            raise ValueError("Unexpected listing row")
        nick = byline.get("data-nick", "").strip()
        if not nick:
            nick = (byline.select_one(".nickname") or byline).get_text(strip=True)
        if not nick:
            raise ValueError("Missing author")
        rows[int(no)] = (nick, link.get_text(strip=True))
    if not rows:
        raise ValueError("No readable posts")
    return rows


def read_window(fetch, checkpoint):
    rows = {}
    for page in range(1, 6):
        chunk = listing(fetch(LIST if page == 1 else f"{LIST}&page={page}"))
        if not chunk.keys() - rows.keys():
            raise ValueError("Repeated listing page")
        rows.update(chunk)
        if min(chunk) <= checkpoint:
            if max(rows) < checkpoint:
                raise ValueError("Stale listing")
            return {"highest": max(rows), "count": len(rows), "pages": page,
                    "posts": {str(n): title for n, (nick, title) in rows.items()
                              if nick == TARGET and n > checkpoint}}
    raise ValueError("Listing gap exceeds five pages")


def browser_scan(checkpoint):
    from playwright.sync_api import TimeoutError as BrowserTimeout, sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=False)
        try:
            page = browser.new_page()

            def fetch(url):
                # Wait for the actual table, not DOMContentLoaded on an intermediate page.
                started = monotonic()
                response = page.goto(url, wait_until="commit", timeout=15000)
                # Let Chrome finish normal JavaScript navigation. No clicks,
                # cookie imports, CAPTCHA handling or custom browser identity.
                try:
                    page.locator("table.gall_list tbody tr[data-no] td.gall_writer").first.wait_for(
                        state="attached", timeout=45000 if url == LIST else 20000
                    )
                except BrowserTimeout:
                    status = response.status if response else 0
                    raise ValueError(f"No listing after page load (initial HTTP {status})") from None
                if not page.url.startswith(LIST):
                    raise ValueError("Unexpected listing redirect")
                print(f"Listing rendered in {monotonic() - started:.1f}s")
                return page.content()

            return read_window(fetch, checkpoint)
        finally:
            browser.close()


if __name__ == "__main__":
    checkpoint = json.loads(Path("state_dcinside_ha.json").read_text())["scanned_through"]
    try:
        scan = browser_scan(checkpoint)
        print(f"Listing rows={scan['count']} pages={scan['pages']} "
              f"highest={scan['highest']} new matches={len(scan['posts'])}")
    except Exception as exc:
        message = str(exc) if type(exc) is ValueError else type(exc).__name__
        print(f"::warning::Listing unavailable ({message}). Checking Google Alerts.")
        scan = None
    Path(sys.argv[1]).write_text(json.dumps(scan), encoding="utf-8")
