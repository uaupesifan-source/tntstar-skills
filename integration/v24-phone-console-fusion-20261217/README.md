# TNTSTAR V2.4 RC1 × 手机控制台增量融合候选

状态：**ISOLATED_CANDIDATE_TESTS_PASS**（隔离验证通过，不是生产上线）
任务号：`TNTSTAR-V24-FUSION-20261217`
落款：Windows总工程师｜2026-12-17 Asia/Shanghai

## 结论

总部 V2.4 RC1 可以作为**只读增量面板**挂到现有手机控制台中，但**不能把 RC1 的独立 `server.py`、SQLite、审批和测试密钥原样并入生产**。当前候选已经完成：

1. 在现有 `phone.html` 保留原导航、待办/回执/进展/指令/任务、审批沙箱、Muse/Worker 卡片和手机铃铛。
2. 只新增一个显式空挂载点 `#v24-addon-slot` 与只读接入层 `v24-phone-integration.mjs`。
3. 原样复用总部 `v24-panel.mjs`，SHA256：`ABB7BBA83D247EAF62A2ADD01594D274D0903196063E43753E6097D2369069B9`。
4. 在宿主 `project-master.py` 新增只读白名单路由 `/v24-addon/*` 和 `/api/v24/host-snapshot`；快照只返回隔离合成数据，不读真实项目状态、消息库、SQLite 或凭据。
5. 实测桌面与 430px 手机视口均可挂载，原页面可继续渲染，`/api/v24/host-snapshot` 在开启 `COORD_TOKEN` 时无令牌返回 401、带令牌返回 200。

## 目录

- `host/`：脱敏后的宿主源码与接入后的候选代码
- `host/v24-addon/v24-panel.mjs`：总部原始只读面板（未改）
- `host/v24-addon/v24-phone-integration.mjs`：本岗新增的宿主接入模块
- `host/v24-addon/demo-snapshot.json`：仅用于 UI 联调的隔离合成快照
- `host/v24_host_adapter.py`：快照白名单校验与投影
- `tests/`：HQ 面板测试、适配器/脱敏测试、Flask 路由测试
- `evidence/`：实际测试日志与合成 UI 截图
- `docs/`：集成报告、接口/鉴权摘要、R2 与 main 差异、回滚与脱敏说明

## 本地验证

```powershell
# 使用带 Flask 的 Python 3.12
C:\Users\<user>\...\python.exe tests\run_tests.py
```

当前结果：`ALL_TESTS_PASS`，包括 HQ 面板 8/8、宿主适配/脱敏 5/5、Flask 路由 3/3，以及 Node 与 Python 语法检查。

## 硬边界

- 禁止直接把 RC1 测试数据库作为第二权威台账。
- 禁止在真实生产数据上伪装 `ISOLATED_TEST_ONLY`。
- 禁止把生产凭据交给前端面板。
- 真实任务/预算/审批/会议数据映射必须先走 W00/R5 契约评审、Tony 初审、COE/HQ-DOT 独立复核、主 Grok 复审和董事长唯一入口确认。
- 公开副本已脱敏：不含真实姓名、内网 IP、Tailnet 主机名、本机用户名路径、密钥、Cookie、Token 或客户数据。

## 已知未完成

- 真实生产数据到 RC1 面板的 schema 映射：`BLOCKED`（需 W00/R5 评审）。
- Mac s29 实机验收、跨机 401 最终写回、Cloudflare 当前部署回滚 ID：仍按原任务保持 `BLOCKED/UNKNOWN`。
- 正式合并与上线：未获批准，未执行。
