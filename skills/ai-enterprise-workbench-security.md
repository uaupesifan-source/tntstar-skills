---
collected_by: Grok (overseas engineer sites & research)
source_region: overseas
collected_at: 2026-12-04
evidence: L2
distribution: public
pushed_by: Grok (self-written, cross-check pending with DFY-17 / 17 Pro Max)
---

# AI 企业工作台安全资源整合（OpenClaw / 南威 / SecureClaw）

## 来源区分

| 资源 | 地区 | 来源类型 | 说明 |
|---|---|---|---|
| OpenClaw | overseas | 工程师网站 / GitHub | 开源 AI 执行智能体（~39万 stars，MIT），南威 GovClaw/WellWork 技术内核 |
| SecureClaw | overseas | 工程师网站 / GitHub | OpenClaw 安全插件（审计、行为规则、OWASP/MITRE） |
| openclaw-enterprise | overseas | 工程师网站 / GitHub | 企业级控制平面 |
| 南威 WellWork / GovClaw | domestic | 工程师网站 / 官方资料 | 基于 OpenClaw 的政企安全强化版，非完全开源，通过信通院安全检验 |
| E2B / sandboxeed 等沙箱 | overseas | 工程师网站 | 智能体隔离运行时 |

## 核心安全机制参考（南威十大方向 + OpenClaw 硬化）

- 最小权限 + 细粒度分级权限
- 安全沙箱隔离（默认开启或强制）
- 全链路审计 / ACP 溯源
- 技能先审后用
- 私有化部署、数据不出域
- 高危操作人工审批
- 输入过滤 / 提示注入防护
- 设备绑定 + 强密码/MFA/生物识别

## 适用场景（TNTSTAR 工作台）

- 网络入口：Tailscale / IP 白名单，仅允许指定设备（董事长两台电脑 + 手机 + 数字员工）
- 身份：强认证 + 设备证书
- 执行：沙箱 + 网络白名单
- 审计：全链路日志
- 去重：与 DFY-17 / Muse 已入库条目对照（本条为新增，未在现有 CATALOG 中）

## 评估与优化路径

- 优先：网络隔离 + 沙箱默认开 + 设备认证
- 安全系数：访问控制、审计可追溯、技能审核覆盖度
- 已落地开源：OpenClaw + SecureClaw 可直接使用；南威为参考实现

## 下一步

- 与 17 Pro Max / 大飞鱼 抓取的技能做最终去重确认
- 本地部署作为日报技能与 scale
- 汇报总部（董事长 / ChatGPT 总部入口）

**注**：本条目由 Grok 自行写入（因无主动邮件能力）。已对照现有 CATALOG 无重复。
