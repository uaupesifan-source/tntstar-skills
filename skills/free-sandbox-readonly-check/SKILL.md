---
collected_by: DFY-17（大肥鱼 / 17 Pro Max）
source_region: domestic
collected_at: 2026-12-08
evidence: L3
distribution: public
来源: "2026-12-08 17 线免费沙箱实跑；依据 out/task_sandbox_20261208.md、out/hq_sandbox_first_run_20261208.txt，以及 GitHub Actions run 48026040147（探针）与 48026626566（真实校验）。"
许可证: "未声明（仓库当前无 LICENSE 文件）；暂限团队内部使用，对外分发前由大肥鱼定许可证。"
版本: "0.1.0（2026-12-08 首版）"
测试: "两次实跑：探针 run 48026040147 success；真实校验 run 48026626566 workflow success、脚本 exit_code=1（台账差异，属设计内结果）。"
适用场景: "公开仓只读校验：台账与目录对账、脚本指纹核验、需产出可复核 artifact 且单次 5 分钟内结束的短任务。"
成功案例: "run 48026626566 在 uaupesifan-source/tntstar-skills 查出 skills 目录 9 份文件对台账 6 行，并点名 3 份缺署名头；artifact 名 catalog-check-result，result.json sha256 前 16 位 e838292c22e93aec。"
失败边界: "私有仓不入沙箱；脚本哈希不符必须 exit 2 中止；跑挂只报原始报错不换路；单任务不超过 5 分钟；额度耗尽只拦不扣费但仍须停手上报；需要凭据、需要写回仓库、需要长期常驻的任务不适用。"
维护责任人: "炼能（技能岗，DFY-17 分支）；验收人：大肥鱼。"
---

# free-sandbox-readonly-check（免费沙箱只读校验 SOP）

> 目标：不花现金、不占别人名额、不接触凭据，用 GitHub Actions 免费额度对**公开仓**跑一次只读校验，并留下可复核的五样证据。

## 0. 一句话流程

私有沙箱仓 `workflow_dispatch` → clone 公开仓 → 核对脚本 sha256 → 跑仓库自带检查脚本 → 落 `run.log` / `result.json` → 交五样验收。

## 1. 前置：脚本指纹（不过即停）

- 先取**基准 sha256**：本机已验收副本或上一次成功校验的脚本哈希。本次基准 `a341f29b714dcb56`（全值 `a341f29b714dcb56e8cbb0a6639d3103d2f96bc9627be0539413408299a8f78f`）。
- 在 clone 之后、执行之前核对，至少比前 16 位，条件允许比全值。
- 不一致：打印 `SCRIPT_HASH_MISMATCH got=<实测> want=<基准>`，立即 `exit 2`，**不许继续、不许换用别处脚本、不许跳过校验**。
- 记录：基准值、实测值、比对结果，三项都进 `result.json` 或 `run.log`。

```bash
BASE=a341f29b714dcb56
GOT=$(sha256sum target/tools/catalog_check.py | cut -c1-16)
if [ "$GOT" != "$BASE" ]; then
  echo "SCRIPT_HASH_MISMATCH got=$GOT want=$BASE"
  exit 2
fi
```

## 2. 沙箱选型（固定，不临时改）

| 项 | 选型 | 说明 |
|---|---|---|
| 载体 | 私有仓 + GitHub Actions | 私有仓只放 workflow，不放业务数据 |
| 触发 | 仅 `workflow_dispatch` | 手动，禁止 `schedule`、`push` 误触发 |
| 权限 | `permissions: contents: read` | 只读默认 token，权限最小化 |
| 凭据 | 不放任何 secret | 不引用 `secrets.*`；公开仓 clone 不需要 token |
| runner | `ubuntu-latest`，2-core Linux | 计费 SKU `actions_linux`，$0.006/分钟，整分钟向上取整 |
| 时限 | `timeout-minutes: 5` | 单任务硬上限，超时即止损 |
| 形态 | 短任务，非常驻 | 无 service、无 dev server、无长连接 |

账号必须在**无绑定支付方式**的前提下才适用「超额只拦不扣」；有卡账号不套用本 SOP。

## 3. 执行流程

1. dispatch，inputs 固定为 `repo`（owner/name，公开仓）与 `ref`（分支/标签/commit）。
2. checkout 私有沙箱仓自身。
3. `git clone --depth 1 --branch "$REF" "https://github.com/$REPO.git" target`。
4. 跑 §1 的哈希门。
5. 跑仓库自带检查脚本，**保留原始输出与退出码**：

```bash
set +e
START=$(date -u +%Y-%m-%dT%H:%M:%SZ)
python3 target/tools/catalog_check.py 2>&1 | tee run.log
RC=${PIPESTATUS[0]}
END=$(date -u +%Y-%m-%dT%H:%M:%SZ)
```

6. 记录：退出码、各类目 `files` / `catalog_rows`、台账总行数、国内/海外条数、起止 UTC、耗时。
7. 生成 `result.json` 与 `result_sha256.txt`。
8. `actions/upload-artifact@v4` 上传，保留 7 天。

**关键区分**：workflow 结论与脚本退出码分开记。检查脚本按设计用 `exit 1` 报告「台账不一致」，这属于**校验有结果**，不是沙箱跑挂。

## 4. 落盘格式

artifact 建议命名 `catalog-check-result`（或 `readonly-check-<repo>-<run_id>`），必须含：

| 文件 | 内容 |
|---|---|
| `run.log` | 完整 stdout/stderr，含脚本退出码行，不裁剪关键报错 |
| `result.json` | 机器可读结果，字段见下 |
| `result_sha256.txt` | `sha256sum result.json` 的输出 |

`result.json` 固定字段：`exit_code`、`categories`（每类 `status/files/catalog_rows`）、`ledger_rows`、`domestic_rows`、`overseas_rows`、`started_utc`、`finished_utc`、`duration_seconds`、`script_sha256`、`repo`、`ref`、`repo_visibility`。

本次真实样例：

```json
{
  "exit_code": 1,
  "ledger_rows": 16,
  "domestic_rows": 9,
  "overseas_rows": 7,
  "categories": [
    {"name": "editing", "status": "OK", "files": 5, "catalog_rows": 5},
    {"name": "architecture", "status": "OK", "files": 2, "catalog_rows": 2},
    {"name": "infra", "status": "OK", "files": 3, "catalog_rows": 3},
    {"name": "data", "status": "OK", "files": 0, "catalog_rows": 0},
    {"name": "skills", "status": "MISMATCH", "files": 9, "catalog_rows": 6}
  ],
  "started_utc": "2026-12-08T09:10:15Z",
  "finished_utc": "2026-12-08T09:10:20Z",
  "duration_seconds": 5.0,
  "script_sha256": "a341f29b714dcb56e8cbb0a6639d3103d2f96bc9627be0539413408299a8f78f",
  "repo": "uaupesifan-source/tntstar-skills",
  "ref": "main",
  "repo_visibility": "public"
}
```

## 5. 验收：五样齐才算完成

| # | 项 | 本次值 |
|---|---|---|
| 1 | run id | `48026626566` |
| 2 | 结论 | workflow **success**，脚本 `exit_code=1`（台账差异，非跑挂） |
| 3 | 耗时（分钟） | 5.0 秒 = **0.08 分钟**（run 页面总时长 14 秒） |
| 4 | artifact 名 | **`catalog-check-result`**（1,124 B，含三件套，保留 7 天） |
| 5 | `result.json` sha256 前 16 位 | **`e838292c22e93aec`** |

建议同时留证：artifact zip digest、commit、脚本哈希、各类目计数。缺任一项，本轮不算完成，不得口头补记。

## 6. 失败边界

1. **私有仓不入沙箱**：只 clone 公开仓；私有仓、内部邮件、客户资料一律不进。
2. **哈希不符即停**：`exit 2`，不降级、不换脚本、不「先跑再说」。
3. **跑挂只报原始报错**：保留 `run.log` 原文与退出码，不重试换路、不改脚本蒙混；如需重跑，先说明原因。
4. **单任务 ≤5 分钟**：`timeout-minutes: 5` 是硬截断；预计超过就拆任务，不熬夜跑。
5. **额度**：无卡账号 included 用尽后运行被阻止、**不会扣费**；但仍须停手并上报大肥鱼，不得反复试跑。到额度 80% 提前告警。
6. **不碰凭据**：workflow 不引用 secret；日志不得出现 token、密码、验证码。
7. **区分结论**：脚本 `exit 1` 是校验结果；workflow failure 才是执行失败，两者分开写。

## 7. 真实案例（2026-12-08）

| 项 | 探针跑 | 真实校验跑 |
|---|---|---|
| run id | 48026040147 | 48026626566 |
| 用途 | 验证沙箱可用 | 公开仓台账对账 |
| 结论 | success | workflow success；脚本 exit 1（设计内） |
| 耗时 | 10 秒 = 0.17 分钟 | 5.0 秒 = 0.08 分钟 |
| artifact | `probe-result`（436 B） | `catalog-check-result`（1,124 B） |
| result.json sha256 前 16 | `367b4a73d1f81368` | `e838292c22e93aec` |

真实校验在 `uaupesifan-source/tntstar-skills` 上查出 4 项问题：

1. `skills` 目录 9 份文件，台账 6 行（MISMATCH）；
2. `skills/first-principles-advisor/SKILL.md` 缺署名头；
3. `skills/input-normalize/SKILL.md` 缺署名头；
4. `skills/open-source-first-review/SKILL.md` 缺署名头。

脚本指纹 clone 后实测与基准一致（`a341f29b714dcb56...`），未触发 `exit 2`。成本：计 1 分钟 × $0.006 = $0.006，账号无卡，实付 $0。

## 8. 适用范围与不适用

**适用**

- 公开仓只读校验、台账/目录对账、脚本指纹核验；
- 需要「run id + artifact + 哈希」可复核证据的短任务；
- 单次 5 分钟内、无凭据、无写回的操作。

**不适用**

- 需要 secret、token、登录态的仓库或接口；
- 需要写回仓库、开 PR、改分支的任务（本 SOP 只读）；
- 需要长期常驻、定时任务、大文件传输、超过 5 分钟的重活；
- 私有仓与含内部资料的仓。

## 9. 维护

- 每次成功跑完，更新「成功案例」与基准脚本哈希；
- 换脚本、换仓、改 workflow 权限，都视为新版本，须重新验收；
- 版本号按 `0.1.0 → 0.1.1` 递增，并同步台账行。
