#!/usr/bin/env python3
"""Compare or pull deployable TNTSTAR skills with zero model API calls.

Adapted from DFY-17's zero-model skill_sync.py and generalized through
TNTSTAR_SKILLS_DIR and TNTSTAR_REPO_DIR.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import urllib.request
from pathlib import Path


REPO = os.environ.get("TNTSTAR_SKILLS_REPO", "uaupesifan-source/tntstar-skills")
BRANCH = os.environ.get("TNTSTAR_SKILLS_BRANCH", "main")
ROOT = Path(os.environ.get("TNTSTAR_SKILLS_DIR", Path.home() / ".codex" / "skills"))
DEST = ROOT / "_from_repo"
WATCH = ("skills/", "tools/")
EXTENSIONS = (".md", ".py", ".json", ".yaml", ".yml")


def api(url: str, raw: bool = False):
    request = urllib.request.Request(url)
    request.add_header("User-Agent", "tntstar-skill-sync")
    request.add_header(
        "Accept", "application/vnd.github.raw" if raw else "application/vnd.github+json"
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        data = response.read()
    return data if raw else json.loads(data)


def git_blob_sha(path: Path) -> str:
    data = path.read_bytes()
    digest = hashlib.sha1()
    digest.update(b"blob %d\0" % len(data))
    digest.update(data)
    return digest.hexdigest()


def normalize_name(name: str) -> str:
    value = name.lower().replace("_", "-")
    for prefix in ("tntstar-", "tnstar-"):
        if value.startswith(prefix):
            value = value[len(prefix) :]
    return value.replace(".md", "").replace(".py", "")


def drift(remote: dict[str, str]) -> list[dict]:
    rows: list[dict] = []
    local_dirs = {
        normalize_name(path.parent.name): path
        for path in ROOT.glob("*/SKILL.md")
        if path.is_file()
    }
    for path in sorted(remote):
        if not path.startswith("skills/") or path.count("/") != 1:
            continue
        local_path = local_dirs.get(normalize_name(Path(path).stem))
        if not local_path:
            continue
        remote_path = DEST / path
        if not remote_path.exists():
            remote_path = ROOT / path
        if not remote_path.exists():
            continue
        remote_size = remote_path.stat().st_size
        local_size = local_path.stat().st_size
        rows.append(
            {
                "repo_path": path,
                "repo_bytes": remote_size,
                "local_path": str(local_path),
                "local_bytes": local_size,
                "ratio": round(local_size / remote_size, 1) if remote_size else 0,
            }
        )
    return rows


def main() -> int:
    pull = "--pull" in sys.argv
    as_json = "--json" in sys.argv
    try:
        tree = api(
            f"https://api.github.com/repos/{REPO}/git/trees/{BRANCH}?recursive=1"
        )
    except Exception as exc:
        print(f"ERROR: repository tree failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    remote: dict[str, str] = {}
    for item in tree.get("tree", []):
        path = item.get("path", "")
        if (
            item.get("type") == "blob"
            and path.startswith(WATCH)
            and path.endswith(EXTENSIONS)
        ):
            remote[path] = item["sha"]

    same: list[str] = []
    different: list[str] = []
    missing: list[str] = []
    for path, expected_sha in sorted(remote.items()):
        local_path = ROOT / path
        if not local_path.exists():
            missing.append(path)
        elif git_blob_sha(local_path) == expected_sha:
            same.append(path)
        else:
            different.append(path)

    local_only: list[str] = []
    for prefix in WATCH:
        base = ROOT / prefix.rstrip("/")
        if not base.exists():
            continue
        for local_path in base.rglob("*"):
            if not local_path.is_file() or not local_path.name.endswith(EXTENSIONS):
                continue
            relative = local_path.relative_to(ROOT).as_posix()
            if relative.startswith("_from_repo/"):
                continue
            if relative not in remote:
                local_only.append(relative)

    pulled: list[str] = []
    pull_errors: list[str] = []
    if pull:
        for path in missing:
            try:
                content = api(
                    f"https://api.github.com/repos/{REPO}/contents/{path}?ref={BRANCH}",
                    raw=True,
                )
                target = DEST / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
                pulled.append(path)
            except Exception as exc:
                pull_errors.append(f"{path}: {type(exc).__name__}")

    result = {
        "repo": REPO,
        "branch": BRANCH,
        "local_root": str(ROOT),
        "same": same,
        "different": different,
        "missing_locally": missing,
        "local_only": local_only,
        "pulled": pulled,
        "pull_errors": pull_errors,
        "drift": drift(remote) if "--drift" in sys.argv else [],
        "model_api_calls": 0,
    }
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(
            f"{REPO}@{BRANCH}: same={len(same)} different={len(different)} "
            f"missing={len(missing)} local_only={len(local_only)}"
        )
        for row in result["drift"]:
            print(
                f"drift {row['repo_path']} {row['repo_bytes']}B -> "
                f"{row['local_path']} {row['local_bytes']}B x{row['ratio']}"
            )
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
