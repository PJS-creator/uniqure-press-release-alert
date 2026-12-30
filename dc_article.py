"""Capture only the specified author's article. Nothing here prints page data."""
import re
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from dc_listing import TARGET, VIEW, post_id


def article_text(html, url, no):
    if post_id(url) != no:
        raise ValueError("Unexpected article URL")
    soup = BeautifulSoup(html, "html.parser")
    header = soup.select_one(".gallview_head")
    body = soup.select_one(".write_div")
    if not header or not body:
        raise ValueError("No article")
    writer = header.select_one(".gall_writer")
    title = header.select_one(".title_subject")
    date = header.select_one(".gall_date")
    if not writer or not title or not date:
        raise ValueError("Missing article metadata")
    nick = writer.get("data-nick", "").strip()
    if not nick and writer.select_one(".nickname"):
        nick = writer.select_one(".nickname").get_text(strip=True)
    if nick != TARGET:
        raise ValueError("Author mismatch")
    subject = title.get_text(" ", strip=True)
    written = (date.get("title") or date.get_text(strip=True)).strip()
    if not subject or not written:
        raise ValueError("Empty title or date")
    for node in body.select("script, style, noscript, iframe, form, button, .appending, .advert"):
        node.decompose()
    for node in body.select("br"):
        node.replace_with("\n")
    for node in body.select("p, div, li, blockquote, tr, h1, h2, h3"):
        node.insert_before("\n")
        node.insert_after("\n")
    for node in body.select("a[href]"):
        href = urljoin(url, node.get("href", ""))
        if urlsplit(href).scheme in ("https", "http") and href != node.get_text(strip=True):
            node.insert_after(" (" + href + ")")
    for node in body.select("img"):
        src = node.get("data-original") or node.get("data-src") or node.get("src")
        if src:
            link = urljoin(url, src)
            if urlsplit(link).scheme in ("https", "http"):
                node.replace_with("\n[이미지] " + link + "\n")
    text = "\n".join(line.strip() for line in body.get_text().splitlines())
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        raise ValueError("Missing article text")
    saved = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return (f"글 번호 {no}\n작성자 {TARGET}\n제목 {subject}\n작성 시각 {written}\n"
            f"원문 {VIEW}{no}\n저장 시각(UTC) {saved}\n\n본문\n{text}\n")
