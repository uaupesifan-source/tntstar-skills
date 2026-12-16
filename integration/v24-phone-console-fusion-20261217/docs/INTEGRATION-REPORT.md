# 集成报告：现有手机控制台 × 总部 V2.4 RC1

## 1. 已完成

- 增加显式空挂载点 `#v24-addon-slot`，位置在现有 `ops-grid` 之后、原 `#view` 之前。
- 新增加载模块 `host/v24-addon/v24-phone-integration.mjs`，只做三件事：
  1. 读取同源 `/api/v24/host-snapshot`；
  2. 调用总部原 `mountRC1Panel` 挂载；
  3. 在宿主 `visibilitychange` 与 `tntstar:v24-refresh` 事件时刷新，卸载时 `dispose`。
- 宿主 `project-master.py` 新增两条只读路由：
  - `GET /v24-addon/<filename>`：严格白名单提供两个 `.mjs` 文件；
  - `GET /api/v24/host-snapshot`：只返回合成隔离快照；`COORD_TOKEN` 存在时要求令牌匹配。
- `demo-snapshot.json` 为纯合成数据（`TEST-DEMO-001`、`WIN-01`、`TEST_ONLINE`、20 元以内测试额度），不读取真实台账。
- 原 `phone.html` 的 `room-roster`、`tabbar`、审批沙箱、Muse/Worker 卡片、手机铃铛脚本均保留，并通过回归检查。

## 2. 为什么不能“把 RC1 server.py 直接融进去”

总部 RC1 的 `server.py` 是独立 `ThreadingHTTPServer` + 独立 SQLite + 测试角色密钥 + 测试审批/预算状态。直接并入会同时制造：

- 第二任务台账；
- 第二审批入口；
- 第二预算与失败计数；
- 第二套与现有 5100/Tailnet 脱节的身份认证。

这违反“不得建立第二权威台账、二次审批或独立生产壳”的硬门槛。正确方式是把 RC1 的**只读投影面板**保留为增量 UI，再等 W00/R5 明确真实数据映射和授权后，由现有权威源提供只读投影。

## 3. 已实测

- Node：HQ 面板测试 8/8 PASS。
- Python：宿主适配器与脱敏测试 5/5 PASS。
- Python：修补后的 Flask 路由测试 3/3 PASS。
- 浏览器（真实 Chromium）：
  - 桌面 1280×1400：原页面与 V24 面板同屏渲染，原 tabbar/铃铛/头像仍在。
  - 手机 430×932：无横向溢出，面板可挂载。
- 结果日志：`evidence/integration-tests.log`
- 合成截图：`evidence/ui-smoke-desktop.png`、`evidence/ui-smoke-mobile.png`、`evidence/ui-smoke-mobile-panel.png`

## 4. 仍需复审的缺口

- 真实数据 schema 映射：`BLOCKED`，需要 W00/R5 评审后新增只读投影合同。
- 角色最小权限过滤与生产身份：当前仅沿用宿主既有私网/令牌口径，未新增生产 RBAC。
- 真实预算/熔断/审批/会议/审计字段：不得把测试字段写成生产能力。
- Mac s29 实机验收、跨机 401 写回、官网 Cloudflare 当前部署回滚 ID：`UNKNOWN`。
- 正式合并、上线与费用变更：需要 Tony 初审 → COE/HQ-DOT 独立复核 → 主 Grok 复审 → 董事长唯一入口确认。

落款：Windows总工程师｜2026-12-17 Asia/Shanghai
