#!/usr/bin/env python3
"""Daily skill intelligence worker: inventory, provenance, local CATALOG parity.

Deterministic, stdlib-only, read-only on the repo (except stdout).
Usage: python3 tools/skill_intelligence_daily.py
Exit 0 on PASS; 1 on any check failure.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATEGORIES = ("editing", "architecture", "infra", "data", "skills")
EXPECTED_CATALOG_ROWS = 19
REQUIRED_SKILL_PATHS = (
    "skills/first-principles-advisor/SKILL.md",
    "skills/input-normalize/SKILL.md",
    "skills/open-source-first-review/SKILL.md",
)


def front_matter(text: str) -> dict[str, str]:
    m = re.match(r"^---\n(.*?)\n---", text, re.S)
    if not m:
        return {}
    out: dict[str, str] = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


def parse_catalog(text: str) -> list[dict[str, str]]:
    rows = []
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 6:
            continue
        if cells[0] in ("类目", "---") or set(cells[0]) <= set("-: "):
            continue
        if cells[0] not in CATEGORIES:
            continue
        rows.append(
            {
                "cat": cells[0],
                "entry": cells[1],
                "region": cells[2],
                "level": cells[3],
                "status": cells[4],
                "owner": cells[5],
            }
        )
    return rows


def norm(s: str) -> str:
    return re.sub(r"[\s`（）()、/,，。.\-—]", "", s).lower()


def iter_category_md(cat: str) -> list[str]:
    base = os.path.join(ROOT, cat)
    if not os.path.isdir(base):
        return []
    paths: list[str] = []
    for dirpath, _dirnames, filenames in os.walk(base):
        for name in filenames:
            if not name.endswith(".md"):
                continue
            if name in ("README.md", "INDEX.md"):
                continue
            rel = os.path.relpath(os.path.join(dirpath, name), ROOT)
            paths.append(rel.replace("\\", "/"))
    return sorted(paths)


def provenance_ok(path: str, fm: dict[str, str], problems: list[str]) -> None:
    cb = fm.get("collected_by", "")
    if not cb:
        problems.append("缺 collected_by：%s" % path)
        return
    if path not in REQUIRED_SKILL_PATHS:
        return
    sr = fm.get("source_region", "")
    if not sr:
        problems.append("DFY-17 对齐缺 source_region：%s" % path)
    ev = fm.get("evidence", "")
    if not ev or not re.match(r"^L[123]$", ev):
        problems.append("DFY-17 对齐缺 evidence L1/L2/L3：%s" % path)


def local_catalog_check(problems: list[str]) -> tuple[int, int]:
    catalog_path = os.path.join(ROOT, "CATALOG.md")
    with open(catalog_path, encoding="utf-8") as f:
        rows = parse_catalog(f.read())

    if len(rows) != EXPECTED_CATALOG_ROWS:
        problems.append(
            "台账总行数 %d，期望 %d" % (len(rows), EXPECTED_CATALOG_ROWS)
        )

    real: dict[str, list[str]] = {}
    for cat in CATEGORIES:
        for path in iter_category_md(cat):
            full = os.path.join(ROOT, path)
            with open(full, encoding="utf-8") as f:
                fm = front_matter(f.read())
            provenance_ok(path, fm, problems)
            real.setdefault(cat, []).append(path)

    for cat in CATEGORIES:
        n_file = len(real.get(cat, []))
        n_row = len([r for r in rows if r["cat"] == cat])
        flag = "OK" if n_file == n_row else "MISMATCH"
        print("[%s] %-13s files=%d catalog_rows=%d" % (flag, cat, n_file, n_row))
        if n_file != n_row:
            problems.append(
                "%s 目录文件 %d 份，台账 %d 行" % (cat, n_file, n_row)
            )

    seen: set[tuple[str, str]] = set()
    for r in rows:
        k = (r["cat"], norm(r["entry"]))
        if k in seen:
            problems.append("重复条目：%s / %s" % (r["cat"], r["entry"]))
        seen.add(k)

    domestic = len([r for r in rows if "国内" in r["region"]])
    overseas = len([r for r in rows if "海外" in r["region"]])
    print("\n台账总行数：%d" % len(rows))
    print("国内 %d 条 / 海外 %d 条" % (domestic, overseas))
    return len(rows), len(real.get("skills", []))


def inventory_skills(problems: list[str]) -> None:
    skill_paths = iter_category_md("skills")
    print("\n[inventory] skills/ 条目 %d" % len(skill_paths))
    for p in skill_paths:
        full = os.path.join(ROOT, p)
        with open(full, encoding="utf-8") as f:
            fm = front_matter(f.read())
        cb = fm.get("collected_by", "?")
        sr = fm.get("source_region", fm.get("region", "?"))
        print("  - %s | collected_by=%s | source_region=%s" % (p, cb, sr))
    for rp in REQUIRED_SKILL_PATHS:
        if not os.path.isfile(os.path.join(ROOT, rp)):
            problems.append("缺少技能文件：%s" % rp)


def run_catalog_check_subprocess() -> int:
    script = os.path.join(ROOT, "tools", "catalog_check.py")
    if not os.path.isfile(script):
        print("[catalog_check] script missing — skip remote API check")
        return 0
    print("\n[catalog_check] github API (main ref, informational)…")
    try:
        proc = subprocess.run(
            [sys.executable, script],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
    except OSError as e:
        print("  catalog_check launch failed: %s" % e)
        return 2
    tail = (proc.stdout or "")[-800:]
    if tail.strip():
        print(tail.strip())
    note = "PASS" if proc.returncode == 0 else "FAIL(exit %d)" % proc.returncode
    print("[catalog_check] %s" % note)
    return proc.returncode


def main() -> int:
    print("SKILL_INTELLIGENCE_DAILY root=%s" % ROOT)
    problems: list[str] = []

    local_catalog_check(problems)
    inventory_skills(problems)

    api_rc = run_catalog_check_subprocess()

    if problems:
        print("\n发现问题 %d 项：" % len(problems))
        for p in problems:
            print("  - " + p)
        print("\nSKILL_INTELLIGENCE_DAILY FAIL")
        return 1

    print("\nSKILL_INTELLIGENCE_DAILY PASS")
    print("(catalog_check API exit=%d — main 合并前可能仍为 MISMATCH)" % api_rc)
    return 0


if __name__ == "__main__":
    sys.exit(main())