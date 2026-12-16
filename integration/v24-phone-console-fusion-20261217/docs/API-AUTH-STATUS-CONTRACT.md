# 现有 API、鉴权与状态契约摘要

## 手机控制台现有只读接口

`project-master.py` 为 Flask 主节点。`phone.html` 当前读取以下同源接口：

- `GET /health`：进程版本、磁盘/进程一致性、告警信息
- `GET /state/unified`：项目、子任务、节点与 Worker 的单一状态源
- `GET /agent-pending`、`GET /agent-inbox?for=win|mac|legal|design&after=0`：待办与消息桥
- `GET /owner-feed?limit=60|80`：老板视角对话+回执时间线
- `GET /workers`、`GET /project-status`：节点与项目进度
- `GET /muse-status`：Muse 只读状态卡
- `GET /client-bridge/status`：客户端桥状态
- `GET /approval-sandbox`：L1/L2/L3 审批视图

## 现有鉴权口径

- 宿主服务通过环境变量 `COORD_TOKEN` 控制写接口鉴权；写请求以 `X-Coord-Token` 为标准头，兼容 `X-Auth-Token`。
- `phone.html` 从 `?token=` / `?tok=` 或本地 storage 读取令牌，并在请求头写入 `X-Coord-Token`。
- 手机控制台原本依赖 Tailnet/内网可达性；本次公开候选未新增公网暴露，也未自行扩大权限。
- 新增的只读 `/api/v24/host-snapshot` 在 `COORD_TOKEN` 设置时要求 `X-Coord-Token`、`X-Auth-Token` 或 `X-Console-Token` 匹配，否则返回 `401`。
- `/v24-addon/<path>` 只允许 `v24-panel.mjs` 与 `v24-phone-integration.mjs`，其它路径（含 `server.py`、`demo-snapshot.json`、目录穿越）返回 `404`。

## 任务状态契约

- 现有 W00 v1.0.1 基线状态机：`RECEIVED → CLAIMED → STARTED → RESULT_READY → ARTIFACT_VERIFIED → DONE`，旁路包括 `DRAFT / REVIEW_PENDING / AUTHORIZED / BLOCKED / CANCELLED`。
- RC1 测试面板只接受 `mode=ISOLATED_TEST_ONLY`、`approval_entry=MAIN-GROK`、合成角色/任务/会议/预算字段；其 `projectRC1` 会剥离私有字段，且拒绝重复 ID、错误模式、超预算与伪造审批。
- RC1 的预算字段为整数分，测试上限 `2000` 分；本候选只用于合成联调，不代表真实费用或真实审批。

## V2.4 增量接入边界

- 宿主必须提供**显式空元素**作为挂载点；本候选为 `#v24-addon-slot`。
- 面板只读；刷新只能由宿主事件 `visibilitychange` 或 `tntstar:v24-refresh` 触发。
- 原 DOM、原导航、原按钮、原登录、原铃声和客户端 IPC 全部保留。
- 真实数据接入前，必须先解决：身份/RBAC、任务与会议权威源映射、预算与熔断口径、审计防篡改、租约/取消令牌、备份恢复与三端实机验收；这些在本次均标记为 `BLOCKED/UNKNOWN`，不写成完成。
