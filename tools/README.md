# 工具目录（tools）

| 工具 | 干什么 | 怎么跑 |
|---|---|---|
| `catalog_check.py` | 对账：目录实际条目 vs `CATALOG.md`，并查重复与缺署名 | `python3 tools/catalog_check.py` |
| `skill_sync.py` | 把本仓技能同步到本地并比对：按 git blob sha 判断一致/不同/缺失，可拉取、可看厚度差 | `python3 tools/skill_sync.py [--pull] [--drift] [--json]` |
| `skill_intelligence_daily.py` | 每日技能情报：本地台账对账、provenance 巡检、`skills/` 清单 | `python3 tools/skill_intelligence_daily.py` |

## 判定

- `catalog_check.py` 输出 `CATALOG_CHECK PASS`、退出码 0 → 一致；退出码 1 → 有差异或重复，逐条列出，按提示改。
- `skill_sync.py` 退出码 0 → 本地与仓库一致；1 → 仓库有文件本地缺（按提示 `--pull`）；2 → 网络或 API 失败。

## 规则

- 只用 Python 标准库，**不装依赖、不调模型**；
- 只读仓库，`--pull` 只写本地 `skills/_from_repo/`，不覆盖本地已有文件；
- 用 API 取值避开 CDN 缓存（raw 链接可能拿到旧版）。

## 什么时候跑

1. 每次新增或修改条目后；
2. 每日巡检时顺带一次；
3. 各岗位要把技能拉到本地部署时先跑 `skill_sync.py`；
4. 总部要求核对清单时。
