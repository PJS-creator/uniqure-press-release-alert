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


def capture_ids(scan, indexed, state, now):
    """Prioritize freshly listed matches. Old unavailable posts back off."""
    done = state.get("alert_issues", {})
    new = {int(k) for k in scan["posts"] if k not in done}
    new.update(int(k) for k in indexed if k not in done and int(k) > scan["highest"])
    retry = sorted((v["next_at"], int(k)) for k, v in state.get("pending_archive", {}).items()
                   if v["next_at"] <= now and int(k) not in new)
    return (sorted(new, reverse=True) + [n for _, n in retry])[:6]


def get_article(page, no):
    from dc_article import article_text

    page.goto(f"{VIEW}{no}", wait_until="domcontentloaded", timeout=15000)
    page.locator(".gallview_head .title_subject").first.wait_for(state="attached", timeout=12000)
    page.locator(".write_div").first.wait_for(state="attached", timeout=10000)
    return article_text(page.content(), page.url, no)


def browser_scan(state, indexed, test_article=False):
    from playwright.sync_api import TimeoutError as BrowserTimeout, sync_playwright
    from time import time

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=False)
        try:
            page = browser.new_page()

            def fetch(url):
                started = monotonic()
                response = page.goto(url, wait_until="domcontentloaded", timeout=25000)
                # Normal rendering only. No interaction with access challenges.
                try:
                    page.locator("table.gall_list tbody tr[data-no] td.gall_writer").first.wait_for(
                        state="attached", timeout=30000 if url == LIST else 15000
                    )
                except BrowserTimeout:
                    status = response.status if response else 0
                    raise ValueError(f"No listing after page load (initial HTTP {status})") from None
                if not page.url.startswith(LIST):
                    raise ValueError("Unexpected listing redirect")
                print(f"Listing rendered in {monotonic() - started:.1f}s")
                return page.content()

            scan = read_window(fetch, state["scanned_through"])
            captured, attempted = {}, []
            if test_article:
                # Read-only smoke test of a historical already-notified article.
                try:
                    get_article(page, 6831)
                    print("Historical article extraction verified; body discarded")
                except Exception:
                    print("::warning::Historical article unavailable; no data retained")
            else:
                for no in capture_ids(scan, indexed, state, time()):
                    attempted.append(no)
                    try:
                        captured[str(no)] = get_article(page, no)
                    except Exception:
                        print(f"::warning::Private capture deferred for article {no}")
            scan["attempted"] = attempted
            return scan, captured
        finally:
            browser.close()


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    state = json.loads(Path("state_dcinside_ha.json").read_text(encoding="utf-8"))
    feed = json.loads((directory / "feed.json").read_text(encoding="utf-8"))
    try:
        scan, captured = browser_scan(state, feed[0] if feed else {}, "--sample" in sys.argv)
        print(f"Listing rows={scan['count']} pages={scan['pages']} "
              f"highest={scan['highest']} new matches={len(scan['posts'])}")
    except Exception as exc:
        message = str(exc) if type(exc) is ValueError else type(exc).__name__
        print(f"::warning::Listing unavailable ({message}). Checking Google Alerts.")
        scan, captured = None, {}
    (directory / "listing.json").write_text(json.dumps(scan), encoding="utf-8")
    (directory / "captured.json").write_text(json.dumps(captured, ensure_ascii=False), encoding="utf-8")
