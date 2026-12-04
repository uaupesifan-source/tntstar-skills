---
collected_by: Grok (main)
source_region: overseas
collected_at: 2026-12-04
evidence: L3
distribution: public
---

# 日常工程师网站资源侦察技能（daily-engineer-resource-scout）

## 目的
每日对海外工程师网站（GitHub、开源社区、开发者论坛等）做轻量巡检，拉取与 TNTSTAR AI 企业工作台、安全、智能体、本地运维相关的新动态与可用资源，经去重后写入本仓库。

## 执行节奏（每日固定动作）

1. 检查目标站点最新动态（优先 GitHub Trending / 相关 topic、已知高相关仓库更新、工程师社区）
2. 筛选与工作台安全、智能体沙箱、访问控制、审计、本地技能相关的内容
3. 对照 CATALOG.md + skills/ + archive/considered.md 做去重
4. 通过入库三闸（现在真没有 → 能上一层次 → 可验证）的才写入
5. 一条资源一个文件，带署名头，同步更新 CATALOG.md
6. 不过闸的进 archive/considered.md
7. 产出简要清单，供日报汇总使用（不单独每次发邮件）

## 硬规则

- 去重最终判定以 DFY-17（17 Pro Max）为准，我只做初筛与写入
- 不注册、不绑卡、不实名、不付费
- 公开仓库不放密钥/名录/信件/客户隐私
- 日报中固定加「今日工程师网站侦察」段：入库 X 条 / 看过不收 Y 条 / 待 DFY-17 核对
- 邮件通知只在必要时出草稿，由董事长手动发送；不做每任务一封邮件

## 目标范围（可调整）

- GitHub Trending / topics: ai-agent, security, sandbox, openclaw, workflow
- 已知相关仓库更新（OpenClaw 系、安全插件、沙箱工具）
- 其他工程师网站公开动态（按需增加）

## 与现有流程关系

补充 github-ingest 闭环的「海外侦察」环节，写入后仍按原规则交 DFY-17 最终去重与总部确认。

**注**：本技能为 Grok 本地固化技能，从 2026-12-04 起执行。
