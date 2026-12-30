"""Publish minimal GitHub notifications; keep private snapshots separate."""
import argparse
import json
import os
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from time import time

from dc_listing import TARGET as NICK, VIEW as BOARD

REPO = "PJS-creator/uniqure-press-release-alert"
OWNER = REPO.split("/")[0]
STATE = Path("state_dcinside_ha.json")
BOT = "github-actions[bot]"


@dataclass(frozen=True)
class Post:
    no: int
    title: str

    @property
    def marker(self):
        return f"<!-- dcinside-ha-{self.no} -->"

    def payload(self):
        # Public notifications must not contain the title or article text.
        return {
            "title": f"[DCInside] {NICK} 새 글 {self.no}번",
            "body": (
                f"{self.marker}\n유니큐어 미니갤에서 {NICK} 님의 새 글을 찾았습니다.\n\n"
                f"[{self.no}번 글 읽기]({BOARD}{self.no})\n\n@{OWNER}"
            ),
            "assignees": [OWNER],
        }


def github(path, payload=None, paginate=False):
    cmd = ["gh", "api", f"repos/{REPO}/{path}"]
    if paginate:
        cmd += ["--paginate", "--slurp"]
    if payload is not None:
        cmd += ["--method", "POST", "--input", "-"]
    result = subprocess.run(
        cmd, input=json.dumps(payload) if payload is not None else None,
        capture_output=True, encoding="utf-8", timeout=45,
    )
    if result.returncode:
        status = re.search(r"HTTP \d{3}", result.stderr)
        raise RuntimeError(f"GitHub {path.split('?')[0]} failed: " +
                           (status[0] if status else "check gh authentication or network"))
    return json.loads(result.stdout) if result.stdout.strip() else None


def check_receipt(issue, post):
    if (issue["user"]["login"] != BOT or "pull_request" in issue
            or not (issue.get("body") or "").startswith(post.marker + "\n")
            or BOARD + str(post.no) not in issue["body"]
            or OWNER not in {u["login"] for u in issue["assignees"]}):
        raise RuntimeError(f"Issue readback failed for post {post.no}")


def deliver(post):
    # A previous run may have created the issue but failed before saving state.
    pages = github("issues?state=all&creator=github-actions%5Bbot%5D&per_page=100", paginate=True)
    for page in pages:
        for item in page:
            if (item.get("body") or "").startswith(post.marker + "\n") and "pull_request" not in item:
                check_receipt(item, post)
                return item["number"]
    created = github("issues", post.payload())
    receipt = github(f"issues/{int(created['number'])}")
    check_receipt(receipt, post)
    return receipt["number"]


def read_state(path):
    state = json.loads(path.read_text(encoding="utf-8"))
    if not state.get("initialized") or any(
        type(state.get(k)) is not int or state[k] <= 0
        for k in ("last_seen_no", "scanned_through")
    ):
        raise ValueError("No valid previous checkpoint")
    return state


def report(message, warning=False):
    print(("::warning::" if warning else "") + message)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as output:
            output.write(f"- {message}\n")


def process(scan, feed, path=STATE, publish=False, saved=()):
    state = read_state(path)
    checkpoint = state["scanned_through"]
    done = state.get("alert_issues", {})
    if scan is None and feed is None:
        raise RuntimeError("Both listing and Google Alerts failed. Checkpoint retained.")

    # Only a complete overlapping scan can advance the listing checkpoint.
    # Index results can be delayed, appear out of order or reference other authors.
    through = checkpoint
    matches = {}
    if scan is not None:
        through = scan["highest"]
        if through < checkpoint or scan["count"] < 1:
            raise ValueError("Incomplete listing")
        matches = {int(k): v for k, v in scan["posts"].items() if checkpoint < int(k) <= through}
        report(f"목록 확인 완료 · {scan['count']}개 · 최신 글 {through}번")
    else:
        report(f"RSS만 확인 · 게시판 조회 불가 · 목록 확인 기록 {checkpoint}번 유지. "
               "검색 반영이 늦거나 빠질 수 있습니다.", warning=True)
    if feed is not None:
        indexed, uncertain = feed
        matches.update({int(k): v for k, v in indexed.items() if int(k) > through})
        pending = [n for n in uncertain if n > through and str(n) not in done and n not in matches]
        if pending:
            report(f"RSS에서 작성자 확인이 필요한 글 {len(pending)}개 · 발송 보류", warning=True)
    candidates = [Post(n, matches[n]) for n in sorted(matches) if str(n) not in done]
    report(f"ㅎㅇ 새 글 후보 {len(candidates)}개 · " + ("운영 실행" if publish else "발송 없는 테스트"))
    if not publish:
        return candidates
    retries = {k: v.copy() for k, v in state.get("pending_archive", {}).items()}
    for post in candidates:
        number = deliver(post)
        if post.no not in saved:
            retries.setdefault(str(post.no), {"attempts": 0, "next_at": 0})
        done[str(post.no)] = number
        state["last_seen_no"] = max(state["last_seen_no"], post.no)
        state["updated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        report(f"글 {post.no}번 · GitHub 이슈 #{number} 생성 및 담당자 확인 완료")

    # Retain receipts for feed-only deliveries until the scan catches up.
    for no in saved:
        retries.pop(str(no), None)
    for no in (scan or {}).get("attempted", []):
        item = retries.get(str(no))
        if item is not None:
            item["attempts"] += 1
            delay = min(86400, 600 * 2 ** min(8, item["attempts"] - 1))
            item["next_at"] = int(time()) + delay
    if saved:
        report(f"비공개 보관 파일 {len(saved)}개 검증 완료")
    if retries:
        report(f"본문 저장 대기 {len(retries)}건 · 목록 확인 후 재시도", warning=True)
    if through != checkpoint or candidates or retries != state.get("pending_archive", {}):
        state["pending_archive"] = retries
        state["scanned_through"] = through
        state["alert_issues"] = {k: v for k, v in done.items() if int(k) > through}
        path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if read_state(path) != state:
            raise RuntimeError("State readback mismatch")
    return candidates


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    if args.publish and (os.getenv("GITHUB_REPOSITORY") != REPO
                         or os.getenv("GITHUB_REF") != "refs/heads/main"
                         or not os.getenv("GH_TOKEN")):
        raise RuntimeError("Publishing requires the production Actions context")
    scan = json.loads((args.directory / "listing.json").read_text(encoding="utf-8"))
    feed = json.loads((args.directory / "feed.json").read_text(encoding="utf-8"))
    saved = []
    if args.publish:
        saved = json.loads((args.directory / "saved.json").read_text(encoding="utf-8"))
    if not args.publish:
        github(f"assignees/{OWNER}")
        github("issues?state=all&per_page=1")
        print("Verified issue read access and assignee eligibility; no writes")
    process(scan, feed, publish=args.publish, saved=saved)


if __name__ == "__main__":
    main()
