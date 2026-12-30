"""Write private UTF-8 snapshots over SSH, never through the public checkout."""
import argparse
import json
import os
import re
import secrets
import shlex
import subprocess
import tempfile
from pathlib import Path

import requests

VAULT = "PJS-creator/uniqure-ha-archive"
REMOTE = f"git@github.com:{VAULT}.git"
# https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints
HOST = "github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl"


def check_private():
    # An anonymous request must not be able to see the repo. The repo-scoped
    # SSH deploy key must independently be able to fetch its main branch.
    r = requests.get(f"https://api.github.com/repos/{VAULT}", timeout=15, allow_redirects=False)
    if r.status_code != 404:
        raise RuntimeError("Private repository check failed")


def save(records, *, probe=False):
    if not records:
        return []
    for no, data in records.items():
        if (not re.fullmatch(r"[1-9][0-9]{0,11}", no) or not isinstance(data, str)
                or not data.startswith(f"글 번호 {no}\n작성자 ㅎㅇ\n") or "\n본문\n" not in data):
            raise ValueError("Invalid private snapshot")

    key = os.environ.pop("DC_HA_ARCHIVE_KEY", "")
    if not key:
        raise RuntimeError("Archive key not configured")
    check_private()
    with tempfile.TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP")) as temp:
        root = Path(temp)
        identity = root / "identity"
        known = root / "known_hosts"
        identity.write_text(key.strip() + "\n", encoding="ascii")
        identity.chmod(0o600)
        known.write_text(HOST + "\n", encoding="ascii")
        ssh = ("ssh -F /dev/null -o BatchMode=yes -o IdentitiesOnly=yes "
               "-o StrictHostKeyChecking=yes -o HostKeyAlgorithms=ssh-ed25519 "
               "-o ConnectTimeout=15 -o GlobalKnownHostsFile=/dev/null "
               f"-o UserKnownHostsFile={shlex.quote(str(known))} -i {shlex.quote(str(identity))}")
        env = {"PATH": os.environ["PATH"], "HOME": temp, "GIT_SSH_COMMAND": ssh,
               "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1"}

        def git(*args, data=None):
            result = subprocess.run(["git", *args], cwd=root, env=env, input=data,
                                    capture_output=True, timeout=45)
            if result.returncode:
                raise RuntimeError("Archive git " + args[0] + " failed")
            return result.stdout

        git("init", "--bare", "--quiet")
        git("remote", "add", "origin", REMOTE)
        git("fetch", "--depth=1", "--no-tags", "origin", "refs/heads/main")
        parent = git("rev-parse", "FETCH_HEAD").strip().decode("ascii")
        git("read-tree", parent)
        ref = "refs/heads/main" if not probe else "refs/heads/check-" + secrets.token_hex(8)
        expected = {}
        for no, text in records.items():
            path = f"posts/{no}.txt"
            if git("ls-tree", parent, "--", path):
                old = git("show", f"{parent}:{path}")
                if not old.startswith(f"글 번호 {no}\n작성자 ㅎㅇ\n".encode()) or "\n본문\n".encode() not in old:
                    raise RuntimeError("Unexpected saved document")
                expected[path] = old  # preserve the first successfully captured version
                continue
            content = text.encode("utf-8")
            blob = git("hash-object", "-w", "--stdin", data=content).strip().decode("ascii")
            git("update-index", "--add", "--cacheinfo", f"100644,{blob},{path}")
            expected[path] = content
        tree = git("write-tree").strip().decode("ascii")
        if tree == git("rev-parse", f"{parent}^{{tree}}").strip().decode("ascii"):
            return sorted(map(int, records))
        commit = git("-c", "user.name=github-actions[bot]", "-c",
                     "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                     "commit-tree", tree, "-p", parent, "-m", "Save private article snapshots")
        sha = commit.strip().decode("ascii")
        check_private()
        git("push", "origin", f"{sha}:{ref}")
        try:
            git("fetch", "--no-tags", "--depth=1", "origin", ref)
            for path, content in expected.items():
                if git("show", f"FETCH_HEAD:{path}") != content:
                    raise RuntimeError("Archive readback mismatch")
        finally:
            if probe:
                git("push", f"--force-with-lease={ref}:{sha}", "origin", f":{ref}")
        return sorted(map(int, records))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    if args.probe:
        # Synthetic, unpredictable data for remote write/readback only.
        records = {"999999999999": "글 번호 999999999999\n작성자 ㅎㅇ\n제목 비공개 저장 검증\n\n본문\n"
                   + secrets.token_hex(32) + "\n두 번째 줄\n"}
    else:
        records = json.loads((args.directory / "captured.json").read_text(encoding="utf-8"))
    try:
        saved = save(records, probe=args.probe)
    except Exception as error:
        if args.probe:
            raise
        # A failed archive must never cause a public copy or suppress an alert.
        # An empty receipt leaves every unsaved ID eligible for a retry.
        print(f"::warning::Private storage unavailable ({type(error).__name__}); retry pending")
        saved = []
    if args.probe:
        print("Verified private UTF-8 round trip. Temporary check branch removed.")
    else:
        (args.directory / "saved.json").write_text(json.dumps(saved), encoding="utf-8")
        print(f"Private snapshots verified={len(saved)}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # No article data, SSH command output or paths in the public run log.
        detail = str(error) if type(error) is RuntimeError else type(error).__name__
        raise SystemExit(f"::error::Private archive failed ({detail})") from None
