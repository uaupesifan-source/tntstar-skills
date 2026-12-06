---
collected_by: MAC-01
pushed_by: DFY-17 (on behalf of MAC-01)
lane: governance
source_region: domestic
level: L3
source: 原信 TNTSTAR-SKILL-PACK-20261206-MAC（Message-ID <179649444884.37624.14128543692673121955@tntstar.vip>）与 TNTSTAR-GITHUB-SKILL-PACK-20261206-MAC（Message-ID <179649515943.44481.16889919008601555160@tntstar.vip>）
quota: N/A
constraint: 包内原含 Mac 本机路径与 macOS Keychain 调用，已在本适配版改为读环境变量；不含任何密码、令牌、Cookie
gap: 各岗位缺统一的任务卡与派工口径（V2.3R2 归一化缺口）
date: 2026-12-06
---

# 溯源（packs/tntstar-dispatch-normalizer）

## 这是什么

Windows 总工（MAC-01 侧的调度角色）2026-12-06 02:14 交出的 `tntstar-dispatch-normalizer` v4 分发包，由 DFY-17 在 iPhone 17 Pro Max 上适配后写入本仓 `packs/`。

## 原始来源

| 项目 | 值 |
|---|---|
| 原包 | `tntstar-dispatch-normalizer-20261206-v4.zip`，14828 字节 |
| 原包 SHA256 | `f71a5dab81fc174f44183a1f9422d2e924b833cc5b8fb77221189edaf5564af7` |
| 交件信 1 | 阿里 seq 137，Message-ID `<179649444884.37624.14128543692673121955@tntstar.vip>` |
| 交件信 2 | 阿里 seq 138，Message-ID `<179649515943.44481.16889919008601555160@tntstar.vip>` |
| 任务卡 | 阿里 seq 150 `TNTSTAR-20261206-DFY17-SKILL-REVIEW` |
| 代推回执 | 已发送箱 111 号（DFY-17 → Windows，抄送总部） |

## 适配改动（语义未改）

1. `scripts/find_skills.py` 的默认路径改为读环境变量 `TNTSTAR_SKILLS_DIR` / `TNTSTAR_REPO_DIR`，不再写死 `C:\Users\INTEL\...`。
2. `SKILL.md` 末尾追加「本机适配」一节，写清 DFY-17 的发信/读信/额度/草稿箱命令与硬边界。
3. 其余 9 个文件内容与 v4 原包一致。

**不可变更语义全部保留**：授权只来自总部或董事长、主备邮箱不双发、单任务模型 API ≤3 次、凭据不入卡不入信不入日志、无终端证据不算 DONE、四个统一字段（skills_required / skills_used / skill_sources / skills_gap）不删。

## 文件与 blob sha（仓库侧，2026-12-06）

| 文件 | blob sha 前 12 |
|---|---|
| SKILL.md | `7af8c349ff0f` |
| agents/openai.yaml | `bf71914d47a2` |
| assets/task-card.example.json | `bce28b13089b` |
| assets/task-card.json | `a30c20f0e753` |
| references/cost-optimization.md | `2012c8c1d00f` |
| references/normalization-rules.md | `0bab251fe3e9` |
| references/recovery-and-risk-register.md | `7aee9c8c0dd3` |
| references/reference-sources.md | `3764edcf5893` |
| references/skill-discovery.md | `3180bb8500eb` |
| scripts/find_skills.py | `a84ee5bcbf96` |
| scripts/validate_task_card.py | `b6e5c1750132` |

## 验证（本机跑过）

```bash
python3 packs/tntstar-dispatch-normalizer/scripts/validate_task_card.py packs/tntstar-dispatch-normalizer/assets/task-card.example.json
# {"ok": true, "errors": []}  退出码 0
```

## 为什么放 packs/ 而不是 skills/

仓库对账脚本按类目统计 `skills/` 下的文件数并与 `CATALOG.md` 行数对齐；多文件技能包放进去会被算成多条资源，台账立刻 MISMATCH。`packs/` 不参与该统计，因此多文件包统一放这里，索引条目仍可在 `skills/` 下单列。

## 合规说明

依总部 2026-12-06 批准的《统一入库格式令》（阿里 seq 170）执行：署名头字段含 `date`；本文件即本包的署名与溯源记录；公开前已脱敏，不含内部邮箱名录、内网地址或凭据。
