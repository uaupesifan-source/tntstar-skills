#!/usr/bin/env python3
"""对账 tntstar-skills 仓库：目录实际条目 vs CATALOG.md 总台账。

用法：python3 tools/catalog_check.py
退出码：0 = 一致；1 = 有差异或重复。
只用标准库，不调模型，不写仓库（只读）。
"""
import json
import re
import sys
import urllib.request

OWNER = "uaupesifan-source"
REPO = "tntstar-skills"
BRANCH = "main"
CATEGORIES = ["editing", "architecture", "infra", "data", "skills"]
API = "https://api.github.com/repos/%s/%s" % (OWNER, REPO)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "tntstar-catalog-check"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8", "replace")


def list_files():
    tree = json.loads(get("%s/git/trees/%s?recursive=1" % (API, BRANCH)))
    out = []
    for item in tree.get("tree", []):
        p = item.get("path", "")
        if item.get("type") == "blob" and p.endswith(".md"):
            out.append(p)
    return out


def front_matter(text):
    m = re.match(r"^---\n(.*?)\n---", text, re.S)
    if not m:
        return {}
    d = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            d[k.strip()] = v.strip()
    return d


def parse_catalog(text):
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
        rows.append({"cat": cells[0], "entry": cells[1], "region": cells[2],
                     "level": cells[3], "status": cells[4], "owner": cells[5]})
    return rows


def norm(s):
    return re.sub(r"[\s`（）()、/,，。.\-—]", "", s).lower()


def raw(path):
    """读文件正文。用 API contents 端点，避开 raw CDN 缓存。"""
    import base64
    obj = json.loads(get("%s/contents/%s?ref=%s" % (API, path, BRANCH)))
    return base64.b64decode(obj["content"]).decode("utf-8", "replace")


def main():
    files = list_files()
    rows = parse_catalog(raw("CATALOG.md"))

    problems = []
    real = {}
    no_header = []
    for path in files:
        parts = path.split("/")
        if len(parts) < 2 or parts[0] not in CATEGORIES:
            continue
        cat, name = parts[0], parts[-1]
        if name in ("README.md", "INDEX.md"):
            continue
        text = raw(path)
        fm = front_matter(text)
        if not fm.get("collected_by"):
            no_header.append(path)
        real.setdefault(cat, []).append({"path": path, "fm": fm})

    # 1) 目录 vs 台账 条数
    for cat in CATEGORIES:
        n_file = len(real.get(cat, []))
        n_row = len([r for r in rows if r["cat"] == cat])
        flag = "OK" if n_file == n_row else "MISMATCH"
        if n_file != n_row:
            problems.append("%s 目录文件 %d 份，台账 %d 行（%s）" % (cat, n_file, n_row, flag))
        print("[%s] %-13s files=%d catalog_rows=%d" % (flag, cat, n_file, n_row))

    # 2) 重复条目（同类目内，规范化后同名）
    seen = {}
    for r in rows:
        k = (r["cat"], norm(r["entry"]))
        if k in seen:
            problems.append("重复条目：%s / %s" % (r["cat"], r["entry"]))
        seen[k] = True

    # 3) 无署名头
    for p in no_header:
        problems.append("缺署名头（未认证）：%s" % p)

    print("\n台账总行数：%d" % len(rows))
    print("国内 %d 条 / 海外 %d 条" % (
        len([r for r in rows if "国内" in r["region"]]),
        len([r for r in rows if "海外" in r["region"]])))

    if problems:
        print("\n发现问题 %d 项：" % len(problems))
        for p in problems:
            print("  - " + p)
        return 1
    print("\nCATALOG_CHECK PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
