# Windows R2 快照与私有仓 main/workbench 差异

基线：

- 私有仓：`uaupesifan-source/tntstar`
- `main` 基线：`083e374eecdb218c95e2e09c4a244283dfc5b968`
- `main/workbench/` 已入库基线：stdlib 工作台（W04/W08 合并后）
- Windows R2 快照：`evidence/win01-integration-20261214/03-v2322/windows-r2-snapshot/`
- R2 ZIP SHA256：`BE34793C0B3B8CA3F85327BE512EEF53C92984875A04E9B5B77270A84A8BD093`
- R2 快照测试：`10/10 PASS`，退出码 `0`

## 逐文件结论

| 文件 | 状态 | 说明 |
|---|---|---|
| `app.py` | 实体差异 | R2 多 29 行：新增 `deepseek_adapter` 引入、`GET /api/deepseek/budget`、`POST /api/deepseek/generate` 与审计写入 |
| `tests/test_workbench.py` | 实体差异 | R2 多 24 行：新增 `test_deepseek_generate_route` mock 路由测试 |
| `deepseek_adapter.py` | 仅 R2 有 | 9,013 B，R2 的 DeepSeek 预算/生成适配器 |
| `tests/test_deepseek_adapter.py` | 仅 R2 有 | 2,298 B，对应适配器测试 |
| `README.md` | 文本相同 | 字节哈希因换行符不同而不同 |
| `THREAT_MODEL.md` | 文本相同 | 字节哈希因换行符不同而不同 |
| `config/agents.seed.json` | 文本相同 | 字节哈希因换行符不同而不同 |
| `db.py` | 文本相同 | 字节哈希因换行符不同而不同 |
| `static/index.html` | 文本相同 | 字节哈希因换行符不同而不同 |
| `validate.py` | 文本相同 | 字节哈希因换行符不同而不同 |

## 结论

R2 快照是 Windows 侧带 DeepSeek 生成适配器的功能增强版，尚未合并回 `main/workbench/`。因此本任务不能把 R2 文件哈希说成与 `main` 同一 commit；后续合并需按 W00/R5 契约单独复审，不能用本面板替代 R2 的主节点职责。

落款：Windows总工程师｜2026-12-17 Asia/Shanghai
