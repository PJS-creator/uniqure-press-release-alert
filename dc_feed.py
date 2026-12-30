"""Read the private Google Alerts Atom feed without following article links."""
import os
import re
import xml.etree.ElementTree as ET
from html import unescape
from urllib.parse import parse_qs, urlsplit

import requests
from bs4 import BeautifulSoup

from dc_listing import TARGET, post_id

ATOM = "{http://www.w3.org/2005/Atom}"
# A nickname in a headline, comment or body alone is not an author match.
BYLINE = re.compile(
    r"(?<![\w])" + re.escape(TARGET)
    + r"\s*(?:[;·|,]\s*)?(?:20)?\d{2}[.-]\d{1,2}[.-]\d{1,2}\.?\s+\d{1,2}:\d{2}"
)


def article_no(href):
    url = urlsplit(href)
    if url.netloc in ("www.google.com", "www.google.co.kr", "google.com") and url.path == "/url":
        params = parse_qs(url.query)
        href = (params.get("url") or params.get("q") or [""])[0]
    mobile = re.fullmatch(r"https://m\.dcinside\.com/mini/uniqure/([0-9]{1,12})(?:[?#].*)?", href)
    return int(mobile[1]) if mobile else post_id(href)


def plain(text):
    return " ".join(BeautifulSoup(text or "", "html.parser").get_text(" ", strip=True).split())


def parse_feed(data):
    root = ET.fromstring(data)
    if root.tag != ATOM + "feed" or not root.findtext(ATOM + "id"):
        raise ValueError("Unexpected feed format")
    posts, uncertain = {}, set()
    entries = root.findall(ATOM + "entry")
    for entry in entries:
        link = entry.find(ATOM + "link")
        if link is None:
            continue
        no = article_no(unescape(link.get("href", "")))
        if not no:
            continue
        text = plain(entry.findtext(ATOM + "content") or entry.findtext(ATOM + "summary"))
        title = plain(entry.findtext(ATOM + "title")).split(" - 유니큐어 갤러리")[0]
        if BYLINE.search(text) and title:
            posts[str(no)] = title
        else:
            uncertain.add(no)
    print(f"Google Alerts: valid Atom feed, entries={len(entries)} "
          f"byline matches={len(posts)} unverified={len(uncertain)}")
    return posts, uncertain


def load_feed():
    url = os.environ.get("DC_GOOGLE_ALERTS_FEED", "")
    if not re.fullmatch(r"https://www\.google\.com/alerts/feeds/[0-9]+/[0-9]+", url):
        raise ValueError("Missing or invalid feed configuration")
    try:
        response = requests.get(url, timeout=15, allow_redirects=False)
        if response.status_code != 200:
            raise ValueError(f"Feed HTTP {response.status_code}")
        return parse_feed(response.content)
    except requests.RequestException:
        raise ValueError("Feed request failed") from None
    except ET.ParseError:
        raise ValueError("Invalid Atom XML") from None


if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path

    try:
        posts, uncertain = load_feed()
        # Never persist private Google links, snippets or titles in the job output.
        feed = [dict.fromkeys(posts, ""), sorted(uncertain)]
    except Exception as exc:
        print(f"::warning::Google Alerts unavailable ({type(exc).__name__})")
        feed = None
    (Path(sys.argv[1]) / "feed.json").write_text(json.dumps(feed), encoding="utf-8")
