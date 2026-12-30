"""Offline regression tests. Delivery is simulated; no network or repository writes."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import quote

import watch_dcinside_ha as watcher
from dc_feed import article_no, load_feed, parse_feed
from dc_listing import VIEW, listing, read_window


def row(no, nick, title="글 제목", kind="일반"):
    return (f'<tr data-no="{no}"><td class="gall_subject">{kind}</td>'
            f'<td class="gall_writer" data-nick="{nick}"></td>'
            f'<td class="gall_tit"><a href="{VIEW}{no}">{title}</a></td></tr>')


def page(*rows):
    return '<table class="gall_list"><tbody>' + "".join(rows) + "</tbody></table>"


def feed(no, snippet):
    url = "https://www.google.com/url?url=" + quote(VIEW + str(no), safe="")
    return parse_feed(f"""<feed xmlns="http://www.w3.org/2005/Atom">
        <id>demo</id><entry><link href="{url}"/><title>테스트 - 유니큐어 갤러리</title>
        <content type="html">{snippet}</content></entry></feed>""")


def receipt(no, number=123):
    return {"body": watcher.Post(no, "test").payload()["body"], "number": number,
            "assignees": [{"login": watcher.OWNER}], "user": {"login": watcher.BOT}}


class WatchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "state.json"
        self.initial = {"last_seen_no": 6831, "scanned_through": 8746, "initialized": True}
        self.path.write_text(json.dumps(self.initial))
        env = patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""})
        quiet = patch("builtins.print")
        quiet.start()
        self.addCleanup(quiet.stop)
        env.start()
        self.addCleanup(env.stop)
        mock = patch.object(watcher, "github", side_effect=AssertionError("unexpected API call"))
        self.api = mock.start()
        self.addCleanup(mock.stop)

    def test_full_flow_simulated_delivery_and_duplicate(self):
        html = page(row(8749, " ㅎㅇ ", "새 글 @someone"), row(8748, "브토", "ㅎㅇ"),
                    row(8747, "ㅎㅇ2"), row(8746, "ㅎㅇ"), row(2, "ㅎㅇ", kind="공지"))
        scan = read_window(lambda u: html, 8746)
        self.assertEqual(scan["posts"], {"8749": "새 글 @someone"})
        self.api.side_effect = [[[]], {"number": 123}, receipt(8749)]
        watcher.process(scan, feed(8749, "ㅎㅇ 2026.12.30 23:25:46"), self.path, True)
        self.assertEqual(self.api.call_count, 3)
        endpoint, payload = self.api.call_args_list[1].args
        self.assertEqual(endpoint, "issues")
        self.assertEqual(payload["assignees"], ["PJS-creator"])
        self.assertIn("@PJS-creator", payload["body"])
        self.assertIn(VIEW + "8749", payload["body"])
        self.assertNotIn("@someone", payload["title"])
        self.assertEqual(watcher.read_state(self.path)["last_seen_no"], 8749)
        self.assertEqual(watcher.process(scan, None, self.path, True), [])

    def test_no_match_advances_listing_only(self):
        scan = read_window(lambda u: page(row(8748, "다른사람"), row(8746, "ㅎㅇ")), 8746)
        watcher.process(scan, ({"8748": "잘못된 검색 결과"}, set()), self.path, True)
        state = watcher.read_state(self.path)
        self.assertEqual((state["last_seen_no"], state["scanned_through"]), (6831, 8748))

    def test_dry_run_has_no_side_effects(self):
        scan = read_window(lambda u: page(row(8747, "ㅎㅇ"), row(8746, "타인")), 8746)
        self.assertEqual(len(watcher.process(scan, None, self.path)), 1)
        self.assertEqual(watcher.read_state(self.path), self.initial)

    def test_pinned_posts_do_not_mask_a_gap(self):
        fetch = Mock(side_effect=[page(row(1, "타인", kind="공지"), row(8749, "타인")),
                                  page(row(8748, "ㅎㅇ"), row(8746, "타인"))])
        scan = read_window(fetch, 8746)
        self.assertEqual((scan["pages"], scan["highest"], list(scan["posts"])), (2, 8749, ["8748"]))

    def test_bad_page_and_repeated_page_rejected(self):
        with self.assertRaises(ValueError):
            listing("<title>Just a moment...</title>")
        with self.assertRaises(ValueError):
            read_window(lambda u: page(row(8749, "ㅎㅇ")), 8746)
        with self.assertRaises(ValueError):
            read_window(lambda u: page(row(8745, "ㅎㅇ")), 8746)
        with self.assertRaises(ValueError):
            listing(page(row(8747, "ㅎㅇ").replace("id=uniqure", "id=other")))

    def test_feed_cannot_forward_other_boards_or_ambiguous_text(self):
        self.assertIsNone(article_no("https://example.org/mini/board/view/?id=uniqure&no=8747"))
        self.assertIsNone(article_no(VIEW.replace("uniqure", "other") + "8747"))
        self.assertEqual(article_no("https://m.dcinside.com/mini/uniqure/8747"), 8747)
        self.assertEqual(feed(8747, "누가 ㅎㅇ 글 봤나요"), ({}, {8747}))
        self.assertEqual(feed(8747, "다른ㅎㅇ 2026.01.01 23:45"), ({}, {8747}))
        with self.assertRaises(ValueError):
            parse_feed("<html/>")

    def test_only_google_alerts_is_allowed_and_no_redirects(self):
        with patch.dict(os.environ, {"DC_GOOGLE_ALERTS_FEED": "https://example.org/feed"}):
            with self.assertRaises(ValueError):
                load_feed()
        with patch.dict(os.environ, {"DC_GOOGLE_ALERTS_FEED": "https://www.google.com/alerts/feeds/1/2"}):
            with patch("dc_feed.requests.get", return_value=Mock(status_code=302)) as get:
                with self.assertRaises(ValueError):
                    load_feed()
                self.assertFalse(get.call_args.kwargs["allow_redirects"])

    def test_rss_is_out_of_order_and_cannot_advance_listing(self):
        self.api.side_effect = [[[]], {"number": 123}, receipt(8749), [[]],
                                {"number": 124}, receipt(8748, 124)]
        late = feed(8749, "&lt;b&gt;ㅎㅇ&lt;/b&gt; 2026.12.30 23:00:00")
        watcher.process(None, late, self.path, True)
        self.assertEqual(watcher.process(None, late, self.path, True), [])
        watcher.process(None, feed(8748, "ㅎㅇ; 2026.12.30 22:00"), self.path, True)
        state = watcher.read_state(self.path)
        self.assertEqual(state["alert_issues"], {"8749": 123, "8748": 124})
        self.assertEqual((state["last_seen_no"], state["scanned_through"]), (8749, 8746))
        scan = read_window(lambda u: page(row(8749, "ㅎㅇ"), row(8748, "ㅎㅇ"), row(8746, "타인")), 8746)
        self.assertEqual(watcher.process(scan, late, self.path, True), [])
        self.assertEqual(watcher.read_state(self.path)["alert_issues"], {})

    def test_recover_receipt_after_state_push_failure(self):
        self.api.side_effect = [[[], [receipt(8748)]]]
        watcher.process(None, ({"8748": "글"}, set()), self.path, True)
        self.assertEqual(self.api.call_count, 1)
        self.assertEqual(watcher.read_state(self.path)["alert_issues"]["8748"], 123)

    def test_delivery_failure_and_missing_assignee_keep_state(self):
        for result in ([[], RuntimeError("API failed")],
                       [[[]], {"number": 123}, dict(receipt(8748), assignees=[])]):
            self.api.side_effect = result
            with self.assertRaises(RuntimeError):
                watcher.process(None, ({"8748": "글"}, set()), self.path, True)
            self.assertEqual(watcher.read_state(self.path), self.initial)

    def test_blocked_and_empty_feed_cannot_advance(self):
        empty = parse_feed('<feed xmlns="http://www.w3.org/2005/Atom"><id>demo</id></feed>')
        self.assertEqual(watcher.process(None, empty, self.path, True), [])
        with self.assertRaises(RuntimeError):
            watcher.process(None, None, self.path, True)
        self.assertEqual(watcher.read_state(self.path), self.initial)


if __name__ == "__main__":
    unittest.main()
