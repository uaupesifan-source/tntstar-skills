#!/usr/bin/env python3
"""把公开仓的技能与工具同步到本地，零模型调用。

做什么：
  1. 用 GitHub API 读本仓 git tree（不用 raw 链接，避开 CDN 缓存）；
  2. 和本地 skills/、tools/ 比对，分四类：本地已有且一致 / 本地有但内容不同 / 仓库有本地缺 / 本地多出来；
  3. --pull 时把「仓库有本地缺」的文件拉到 skills/_from_repo/ 下，不覆盖本地已有文件；
  4. --drift 时报告仓库扁平 .md 与本地目录版 SKILL.md 的厚度差。

用法（在本仓克隆目录或其父目录执行）：
  python3 tools/skill_sync.py            # 只看差异
  python3 tools/skill_sync.py --pull     # 拉取缺失文件
  python3 tools/skill_sync.py --drift    # 看仓库版与本地版厚度差
  python3 tools/skill_sync.py --json     # 机器可读
退出码：0 一致；1 有差异（仓库有本地缺）；2 网络或 API 失败。
"""
import hashlib
import json
import os
import sys
import urllib.request

REPO = "uaupesifan-source/tntstar-skills"
BRANCH = "main"
WORKSPACE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WATCH = ("skills/", "tools/")
EXT = (".md", ".py", ".json", ".yaml", ".yml")
DEST = os.path.join(WORKSPACE, "skills", "_from_repo")


def api(url, raw=False):
    req = urllib.request.Request(url)
    req.add_header("User-Agent", "tntstar-skill-sync")
    req.add_header("Accept", "application/vnd.github.raw" if raw else "application/vnd.github+json")
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read()
    return data if raw else json.loads(data)


def git_blob_sha(path):
    with open(path, "rb") as f:
        data = f.read()
    h = hashlib.sha1()
    h.update(b"blob %d\0" % len(data))
    h.update(data)
    return h.hexdigest()


def norm(name):
    n = name.lower().replace("_", "-")
    for pre in ("tntstar-", "tnstar-"):
        if n.startswith(pre):
            n = n[len(pre):]
    return n.replace(".md", "").replace(".py", "")


def drift(remote):
    """仓库扁平 .md 与本地目录版 SKILL.md 的对应关系与厚度差。"""
    rows = []
    local_dirs = {}
    base = os.path.join(WORKSPACE, "skills")
    for d in sorted(os.listdir(base)):
        fp = os.path.join(base, d, "SKILL.md")
        if os.path.isfile(fp):
            local_dirs[norm(d)] = fp
    for path in sorted(remote):
        if not path.startswith("skills/") or path.count("/") != 1:
            continue
        key = norm(os.path.basename(path))
        fp = local_dirs.get(key)
        if not fp:
            continue
        rp = os.path.join(DEST, path)
        if not os.path.exists(rp):
            rp = os.path.join(WORKSPACE, path)
        if not os.path.exists(rp):
            continue
        rs, ls = os.path.getsize(rp), os.path.getsize(fp)
        rows.append((path, rs, os.path.relpath(fp, WORKSPACE), ls, round(ls / rs, 1) if rs else 0))
    return rows


def main():
    pull = "--pull" in sys.argv
    as_json = "--json" in sys.argv

    try:
        tree = api(f"https://api.github.com/repos/{REPO}/git/trees/{BRANCH}?recursive=1")
    except Exception as exc:
        print(f"ERROR: 取仓库树失败 {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    remote = {}
    for item in tree.get("tree", []):
        p = item["path"]
        if item["type"] != "blob" or not p.startswith(WATCH) or not p.endswith(EXT):
            continue
        remote[p] = item["sha"]

    same, diff, missing, extra = [], [], [], []
    for path, sha in sorted(remote.items()):
        local = os.path.join(WORKSPACE, path)
        if not os.path.exists(local):
            missing.append(path)
        elif git_blob_sha(local) == sha:
            same.append(path)
        else:
            diff.append(path)

    for root in WATCH:
        base = os.path.join(WORKSPACE, root.rstrip("/"))
        for dirpath, _, files in os.walk(base):
            for f in files:
                if not f.endswith(EXT):
                    continue
                rel = os.path.relpath(os.path.join(dirpath, f), WORKSPACE).replace(os.sep, "/")
                if rel.startswith("skills/_from_repo/"):
                    continue
                if rel not in remote:
                    extra.append(rel)

    result = {
        "repo": REPO,
        "branch": BRANCH,
        "repo_files": len(remote),
        "same": len(same),
        "diff": diff,
        "missing_locally": missing,
        "local_only": extra,
        "pulled": [],
    }

    if pull and missing:
        for path in missing:
            try:
                blob = api(f"https://api.github.com/repos/{REPO}/contents/{path}?ref={BRANCH}", raw=True)
            except Exception as exc:
                result.setdefault("pull_errors", []).append(f"{path}: {type(exc).__name__}")
                continue
            out = os.path.join(DEST, path)
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, "wb") as f:
                f.write(blob)
            result["pulled"].append(f"{path} -> skills/_from_repo/{path}")

    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"仓库 {REPO}@{BRANCH}：{result['repo_files']} 个受管文件")
        print(f"  本地一致 {len(same)}")
        print(f"  内容不同 {len(diff)}")
        for p in diff:
            print(f"    ~ {p}")
        print(f"  仓库有本地缺 {len(missing)}")
        for p in missing:
            print(f"    + {p}")
        print(f"  本地多出（未入仓）{len(extra)}")
        for p in extra:
            print(f"    - {p}")
        if "--drift" in sys.argv:
            print("\n仓库扁平版 vs 本地目录版（厚度比 = 本地/仓库）：")
            for path, rs, lp, ls, ratio in drift(remote):
                flag = "  <- 仓库版明显偏薄" if ratio >= 2 else ""
                print(f"    {path} {rs}B  ~  {lp} {ls}B  x{ratio}{flag}")
        if result["pulled"]:
            print("已拉取：")
            for line in result["pulled"]:
                print("   ", line)

    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
