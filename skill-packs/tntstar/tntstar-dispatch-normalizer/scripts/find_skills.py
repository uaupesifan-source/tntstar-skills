#!/usr/bin/env python3
"""Search relevant local and repository skills without model API calls."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path


DEFAULT_LOCAL = Path(os.environ.get("TNTSTAR_SKILLS_DIR", Path.home() / ".codex" / "skills"))
_repo_default = (
    Path(r"<PRIVATE_NODE_ROOT>\github-repos\uaupesifan-source-tntstar-skills-7d093ed")
    if os.name == "nt"
    else Path.home() / ".tntstar" / "tntstar-skills"
)
DEFAULT_REPO = Path(os.environ.get("TNTSTAR_REPO_DIR", _repo_default))


def parse_frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---"):
        return {}
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}
    result: dict[str, str] = {}
    for line in parts[1].splitlines():
        match = re.match(r"^(name|description):\s*(.*)$", line.strip())
        if match:
            result[match.group(1)] = match.group(2).strip().strip('"').strip("'")
    return result


def score_document(path: Path, query_terms: list[str], body_limit: int = 30000) -> tuple[int, str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")[:body_limit]
    except OSError:
        return 0, ""
    meta = parse_frontmatter(text)
    name = meta.get("name", path.parent.name)
    description = meta.get("description", "")
    haystack = f"{name}\n{description}\n{text}".lower()
    score = 0
    for term in query_terms:
        needle = term.strip().lower()
        if not needle:
            continue
        score += haystack.count(needle)
        if needle in name.lower():
            score += 8
        if needle in description.lower():
            score += 4
    if any("tntstar" in term for term in query_terms) and "tntstar" not in haystack:
        score -= 25
    return score, description


def scan(root: Path, source: str, query_terms: list[str], limit: int) -> list[dict]:
    if not root.exists():
        return []
    results: list[dict] = []
    for skill_file in root.rglob("SKILL.md"):
        score, description = score_document(skill_file, query_terms)
        if score <= 0:
            continue
        try:
            digest = hashlib.sha256(skill_file.read_bytes()).hexdigest()
        except OSError:
            digest = "UNKNOWN"
        results.append(
            {
                "name": skill_file.parent.name,
                "source": source,
                "path": str(skill_file),
                "description": description,
                "score": score,
                "sha256": digest,
            }
        )
    return sorted(results, key=lambda item: (-item["score"], item["name"]))[:limit]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", action="append", required=True)
    parser.add_argument("--local-root", default=str(DEFAULT_LOCAL))
    parser.add_argument("--repo-root", default=str(DEFAULT_REPO))
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()

    terms: list[str] = []
    for query in args.query:
        terms.append(query.strip())
        terms.extend(part for part in query.split() if part.strip())

    local = scan(Path(args.local_root), "local", terms, args.limit)
    repo = scan(Path(args.repo_root), "repo", terms, args.limit)
    output = {
        "ok": True,
        "queries": args.query,
        "terms": terms,
        "local_root": args.local_root,
        "repo_root": args.repo_root,
        "repo_root_exists": Path(args.repo_root).exists(),
        "local_matches": local,
        "repo_matches": repo,
        "matches": sorted(local + repo, key=lambda item: (-item["score"], item["name"])),
        "no_matching_skill": not (local or repo),
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
