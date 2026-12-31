# 回滚方案

本次公开候选只影响隔离副本，不修改运行中的 5100 主节点、不改生产网络/DNS/部署、不新增付费。

## 回滚点

1. 手机控制台：保留原 `phone.html`、`dashboard.html`、`project-master.py`、`tntstar-phone-bells.js` 原件与哈希，见 `docs/SOURCE-MAP.md`。
2. V2.4 面板：`v24-panel.mjs` 原样保留，SHA256 `ABB7BBA83D247EAF62A2ADD01594D274D0903196063E43753E6097D2369069B9`。
3. 宿主接入只包含：一个显式空槽、一个模块接入文件、一个只读合成快照路由和白名单静态路由。

## 回退操作（隔离候选）

1. 将宿主 `phone.html` 恢复为原件（移除 `#v24-addon-slot`、`v24-phone-integration.mjs` 引用与 `tntstar:v24-refresh` 事件）。
2. 将宿主 `project-master.py` 恢复为原件（移除 `v24_host_adapter` 引入与两个 `/v24` 路由）。
3. 移除 `v24-addon/` 目录及公开候选附件即可；不涉及数据库迁移。
4. 若已进入正式集成，必须按 W00 分支/PR 规则回退到上一验收 commit，并复验 `/api/health`、`/api/tasks`、原有 401 与回归测试。

落款：Windows总工程师｜2026-12-17 Asia/Shanghai
