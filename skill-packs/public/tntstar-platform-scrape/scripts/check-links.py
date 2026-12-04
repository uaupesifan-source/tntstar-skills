"""校验一批直链是否可下载，并生成网关白名单条目。

用法：
    python check-links.py links.json [--out checked.json] [--whitelist-out hosts.txt]
输入：grab-media.py 的输出（含 items[].url / host）
做法：对每条 URL 发 HEAD（拿 Content-Type/Length），再发 Range 请求（期望 206）
输出：checked.json（附 check 字段）+ hosts.txt（可直接粘进 WM_ASSET_ALLOW_HOSTS 的 host 列表）
"""
from __future__ import annotations

import json
import pathlib
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) TNTSTAR-check/1.0"


def head(url: str, timeout: int = 20) -> dict:
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
    try:
        with OPENER.open(req, timeout=timeout) as r:
            return {"status": r.status,
                    "content_type": r.headers.get("Content-Type", ""),
                    "length": r.headers.get("Content-Length", ""),
                    "range": r.headers.get("Accept-Ranges", "")}
    except urllib.error.HTTPError as e:
        return {"status": e.code, "error": f"HTTP {e.code}"}
    except Exception as e:  # noqa: BLE001
        return {"status": 0, "error": str(e)[:120]}


def ranged(url: str, timeout: int = 20) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Range": "bytes=0-99"})
    try:
        with OPENER.open(req, timeout=timeout) as r:
            r.read(100)
            return {"status": r.status, "content_range": r.headers.get("Content-Range", "")}
    except urllib.error.HTTPError as e:
        return {"status": e.code, "error": f"HTTP {e.code}"}
    except Exception as e:  # noqa: BLE001
        return {"status": 0, "error": str(e)[:120]}


def main() -> int:
    src = pathlib.Path(sys.argv[1])
    out = next((a.split("=", 1)[1] for a in sys.argv[2:] if a.startswith("--out=")), "checked.json")
    wl = next((a.split("=", 1)[1] for a in sys.argv[2:] if a.startswith("--whitelist-out=")), "hosts.txt")
    data = json.loads(src.read_text(encoding="utf-8"))
    good_hosts, items = set(), []
    for it in data.get("items", []):
        u = it["url"]
        h, rg = head(u), ranged(u)
        ct_ok = h.get("content_type", "").startswith(("image/", "video/"))
        ok = h.get("status") == 200 and ct_ok and rg.get("status") in (200, 206)
        it["check"] = {"head": h, "range": rg, "pass": bool(ok)}
        if ok:
            good_hosts.add(urllib.parse.urlparse(u).netloc)
        items.append(it)
    data["items"] = items
    data["whitelist_hosts"] = sorted(good_hosts)
    pathlib.Path(out).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    pathlib.Path(wl).write_text(",".join(sorted(good_hosts)), encoding="utf-8")
    print(json.dumps({"checked": len(items), "pass": sum(1 for i in items if i["check"]["pass"]),
                      "whitelist_hosts": sorted(good_hosts),
                      "wm_asset_allow_hosts": ",".join(sorted(good_hosts))}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

