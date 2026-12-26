# 总台账（CATALOG）

**本仓库唯一总清单。** 一条资源一个文件；新增必须同时在文件与本表登记，否则不算入库。

对账：`python3 tools/catalog_check.py` → 不一致或重复直接报出。

## 按类目统计

| 类目 | 国内 | 海外 | 未定 | 合计 |
|---|---|---|---|---|
| editing 剪辑 | 1 | 5 | 0 | 6 |
| architecture 架构 | 2 | 0 | 0 | 2 |
| infra 基础设施 | 2 | 1 | 0 | 3 |
| skills 技能 | 7 | 3 | 3 | 13 |
| data 数据 | 0 | 0 | 0 | 0 |
| **合计** | **12** | **9** | **3** | **24** |

> 「未定」栏为 2026-12-08 新增：3 份技能系外部推入、来源未经核实，地区只能记 UNKNOWN，不得推算成国内或海外。

## 全部条目

| 类目 | 条目 | 地区 | 等级 | 状态 | 归属 |
|---|---|---|---|---|---|
| editing | ffmpeg 滤镜链 | 国内 | L3 | 已有待固化 | DFY-17 |
| editing | awesome-chatgpt-prompts 提示词库 | 海外 | L1 | 可用待筛 | DFY-17 |
| editing | auto-editor | 海外 | L1 | 待验证 | DFY-17 |
| editing | whisper.cpp | 海外 | L1 | 待验证 | DFY-17 |
| editing | ffmpeg-python | 海外 | L1 | 待验证 | DFY-17 |
| editing | Muse Video 提示词库 muse-video-prompts（Muse 专用） | 海外 | L1 | 可用待筛 | 资源大佬 |
| architecture | 公开仓库作分发点 | 国内 | L3 | 已落地 | DFY-17 |
| architecture | 署名与取证规则 | 国内 | L3 | 已落地 | DFY-17 |
| infra | 腾讯云 EdgeOne Makers | 国内 | L2 | 采纳待实名 | DFY-17 |
| infra | 阿里魔搭 Notebook | 国内 | L2 | 保留（仅研发） | DFY-17 |
| infra | Oracle Always Free | 海外 | L2 | 保留（可回收） | MUSE-01 |
| skills | 本地运维 | 国内 | L3 | 可用 | DFY-17 |
| skills | 国内资源侦察 | 国内 | L3 | 可用 | DFY-17 |
| skills | 内容生产线（仅线 A） | 国内 | L3 | 可用 | DFY-17 |
| skills | 资源入库闭环 github-ingest | 国内 | L3 | 可用 | DFY-17 |
| skills | 邮件链路核验 mail-channel-check | 国内 | L3 | 已固化（2026-12-08 入库） | DFY-17 |
| skills | TNTSTAR 网站工作台使用 tntstar-workbench | 国内 | L3 | 可用（2026-12-25 入库，脱敏） | DFY-17 |
| skills | 分工与成本纪律 role-split-cost | 国内 | L3 | 已落地（2026-12-26 入库，脱敏） | DFY-17 |
| skills | AI 企业工作台安全资源 | 海外 | L2 | 新增待去重确认 | Grok |
| skills | 日常工程师网站资源侦察 | 海外 | L3 | 已固化本地技能 | Grok |
| skills | 免费沙箱只读校验 SOP | 海外 | L3 | 已固化（2026-12-08 入库） | DFY-17 |
| skills | 第一性原理顾问 first-principles-advisor | UNKNOWN（外部推入、来源未核） | UNKNOWN | 未认证（外部推入、来源未核） | UNKNOWN |
| skills | 输入规范化 input-normalize | UNKNOWN（外部推入、来源未核） | UNKNOWN | 未认证（外部推入、来源未核） | UNKNOWN |
| skills | 开源优先审查 open-source-first-review | UNKNOWN（外部推入、来源未核） | UNKNOWN | 未认证（外部推入、来源未核） | UNKNOWN |

## 看过但不收

见 `archive/considered.md`（7 条）。
