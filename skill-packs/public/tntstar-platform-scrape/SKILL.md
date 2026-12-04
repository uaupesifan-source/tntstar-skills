---
name: tntstar-platform-scrape
description: 从 AI 生成平台与内容平台（ChatGPT、豆包、万象、抖音、小红书等）的分享页/作品页里，提取图片与视频的**直链**并产出可校验的白名单条目。用于 TNTSTAR 素材台（小程序）解析源与 asset 白名单（WM_ASSET_ALLOW_HOSTS）。当需要"把某个平台页面里的原图/原片直链抓出来""给白名单加 host""核对某条直链是否可下载"时使用。
metadata:
  short-description: 平台图片/视频直链抓取（TNTSTAR 专用）
---

# TNTSTAR 平台直链抓取

把"用户在某个平台上看到的图/片"变成**一条可被服务端校验的直链**，供小程序 `direct` 路径下载。

## 硬规矩（先看这条，再动手）

1. **只处理用户本人拥有或已获授权的素材**。抓取≠绕过：不绕登录、不绕付费墙、不绕 DRM、不伪造 UA 去骗风控；命中验证码/风控就停手并如实报告。
2. **不猜、不编直链**。每条直链必须来自"页面实际渲染出的资源"或"平台公开 CDN 的确定性规则"，并记录**出处页面 + 抓取时间**。
3. **抓取结果不当事实用**。对外交付只给 `URL + host + 校验结果 + 出处 + 时间`，结论性判断交给需要它的人。
4. **一轮只做一件事**：先出候选清单 → 再校验 → 再给白名单条目。不要在没校验的情况下把 host 写进白名单。

## 输出契约（固定，别改字段名）

每条候选：

```json
{"host":"cdn.example.com","url":"https://…","kind":"image|video","content_type":"image/jpeg",
 "bytes":123456,"source_page":"https://…","captured_at":"2026-10-16 07:00:00","check":"HEAD 200 / range 206"}
```

## 三种抓法（按优先级）

1. **已登录浏览器直接读 DOM**（最稳，能覆盖需要登录态的页面）：
   `python scripts/grab-media.py <页面URL> [--out links.json]`
   它连本机 Chrome（CDP `<REDACTED_IP>:9222`），打开页面后收集 `img/video/source` 的 `src/currentSrc`，过滤掉 `data:`、`blob:`、头像/图标等噪声。
2. **页面已在本机开着**：直接对那个标签页取，不要另开：
   `python scripts/grab-media.py --match=<url片段>`
3. **平台 CDN 规则**：把已知规则写进 `references/hosts.md`，只用于把"页面里的相对路径"补成绝对直链，**不用于凭空构造**。

## 校验（必做，命令行示例）

```bash
curl -sSI "<直链>" | head -20            # 期望 200 且 Content-Type 是 image/* 或 video/*
curl -sS -r 0-99 -o /dev/null -w "%{http_code}\n" "<直链>"   # 期望 206（可断点续传）
```

校验通过后，把 **host（不带路径）** 交给网关白名单：服务端变量 `WM_ASSET_ALLOW_HOSTS`，多个用逗号分隔。

## 已知边界（先记住，省得踩）

- **直链常带时效签名**（`x-expires`/`sign`/`t=`），过期即 403 → 报文里要带 `captured_at`，并说明有效期。
- **同一平台多个 CDN 子域**，白名单要按实测 host 逐个加，别用通配。
- **图片被平台二次压缩**：要原图就用页面里 `srcset` 最大宽度那一档，而不是缩略图。
- 小程序侧只能下 **https**、且域名要已备案并加进「服务器域名」的 `downloadFile` 列表。

## 与项目其它部分的关系

- 上游：本技能产出直链与 host → 网关 `GET /api/parse/asset`（五道闸 + 签名）→ 小程序 `wx.downloadFile`。
- 白名单为空时网关 **fail-closed 全拒**（这是设计，不是 bug）。
- 素材合规口径见项目 `brand.json` 的 `product.compliance_line`：页面固定写"仅处理你本人拥有或已获授权的素材"。

