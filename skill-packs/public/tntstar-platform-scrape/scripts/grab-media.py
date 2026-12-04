"""从页面里抓图片/视频直链（连本机已登录 Chrome，CDP 9222）。

用法：
    python grab-media.py <URL> [--out links.json]     # 打开 URL 后抓
    python grab-media.py --match=<url片段> [--out links.json]   # 抓本机已开着的标签页
只读 DOM，不点击、不提交。
"""
from __future__ import annotations

import json
import pathlib
import sys
import time
import urllib.request
from importlib import import_module

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))
# Vendored CDP helper first; deployments should ship the helper beside this script.
for cand in (HERE, HERE / "vendor"):
    if pathlib.Path(cand).exists():
        sys.path.append(str(cand))

PORT = 9222
NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))

JS = """
(()=>{const bad=/avatar|icon|logo|sprite|qrcode|emoji/i;
const out=[];
document.querySelectorAll('img,video,source').forEach(e=>{
  let u=e.currentSrc||e.src||e.getAttribute('data-src')||'';
  if(!u||u.startsWith('data:')||u.startsWith('blob:'))return;
  if(bad.test(e.className||'')||bad.test(u))return;
  const r=e.getBoundingClientRect();
  out.push({url:u,kind:(e.tagName==='IMG'?'image':'video'),
    w:Math.round(r.width),h:Math.round(r.height),
    srcset:e.getAttribute&&e.getAttribute('srcset')?String(e.getAttribute('srcset')).slice(0,300):null});
});
const vids=[];const html=document.documentElement.innerHTML;
const re=/(https?:\\/\\/[^"'\\s)]+\\.(?:mp4|m3u8|jpg|jpeg|png|webp)(?:\\?[^"'\\s)]*)?)/gi;
let m;while((m=re.exec(html))&&vids.length<80){vids.push(m[1]);}
return JSON.stringify({title:document.title,page:location.href,imgs:out,raw:vids});})()
"""


def http_json(path: str):
    with NO_PROXY.open(f"http://<REDACTED_IP>:{PORT}{path}", timeout=5) as r:
        return json.loads(r.read().decode("utf-8"))


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    match = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--match=")), None)
    out_path = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--out=")), "links.json")
    version = http_json("/json/version")
    ws = import_module("chrome-cdp-selftest").WS(version["webSocketDebuggerUrl"])
    targets = [t for t in http_json("/json/list") if t.get("type") == "page"]
    if match:
        tgt = next((t for t in targets if match in (t.get("url") or "")), None)
    else:
        tgt = next((t for t in targets if (t.get("url") or "").startswith(args[0].split("://")[0])), None) if args else None
    if not match and args:
        tgt = None  # 需要新开标签页
    if tgt is None and args:
        # 新版 Chrome 的 /json/new 只接受 PUT
        import urllib.parse as _up
        url = f"http://<REDACTED_IP>:{PORT}/json/new?{_up.quote(args[0], safe='')}"
        req = urllib.request.Request(url, method="PUT")
        with NO_PROXY.open(req, timeout=15) as r:
            tgt = json.loads(r.read().decode("utf-8"))
        time.sleep(4)
    if tgt is None:
        print(json.dumps({"error": "no target", "tip": "传 URL 或 --match=<片段>"}, ensure_ascii=False))
        return 2
    sid = ws.call("Target.attachToTarget", {"targetId": tgt["id"], "flatten": True})["result"]["sessionId"]

    def cmd(method, params=None):
        mid = ws.send({"method": method, "params": params or {}, "sessionId": sid})
        while True:
            msg = ws.recv()
            if msg.get("id") == mid:
                return msg.get("result", {})

    cmd("Runtime.enable")
    res = cmd("Runtime.evaluate", {"expression": JS, "returnByValue": True, "awaitPromise": True})
    data = json.loads((res.get("result") or {}).get("value") or "{}")
    seen, items = set(), []
    for it in data.get("imgs", []):
        u = it["url"]
        if u in seen:
            continue
        seen.add(u)
        host = urllib.parse.urlparse(u).netloc
        items.append({"host": host, "url": u, "kind": it["kind"],
                      "size": f'{it["w"]}x{it["h"]}',
                      "source_page": data.get("page"),
                      "captured_at": time.strftime("%Y-%m-%d %H:%M:%S")})
    pathlib.Path(out_path).write_text(json.dumps(
        {"page": data.get("page"), "title": data.get("title"),
         "hosts": sorted({i["host"] for i in items}), "items": items,
         "raw_urls": sorted(set(data.get("raw", [])))},
        ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"out": out_path, "items": len(items),
                      "hosts": sorted({i["host"] for i in items})}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    import urllib.parse  # noqa: E402  (grab-media 内部用到)
    raise SystemExit(main())

