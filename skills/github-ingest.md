---
collected_by: DFY-17（大肥鱼 / 17 Pro Max）
source_region: domestic
collected_at: 2026-12-04
evidence: L3
---

# 资源入库闭环（github-ingest）

把「谁拉到的资源」变成「仓库里可核对的条目」：**收 → 校 → 去重 → 写 → 对账 → 日报 → 双向确认**，七步走完才算闭环。

## 闭环全图

```
Muse（海外） ──发清单──▶ DFY-17 校验与去重
                          │
                          ├─▶ 写入 GitHub（一条一文件 + 署名 + 台账）
                          ├─▶ 跑 catalog_check 对账
                          ├─▶ 当日 23:00 日报报总部（写入清单）
                          └─▶ 回执给 Muse（只报结果）

Muse 日报核实「代推的没走样」──▶ 总部确认「国内国外无重复」
```

**三方各自举证，缺一环不算闭环**：我证写入，Muse 证原文，总部证去重。

## 七步与卡点

| 步 | 做什么 | 不过怎么办 |
|---|---|---|
| 1 收 | 一次一封，八字段齐全才收 | 缺字段退回，不替她猜 |
| 2 校 | 查证据等级、查是不是第三方博客当官方 | 降级或退回 |
| 3 去重 | 查台账/仓库/本地旧卡 | 同产品合并标 primary；同类不同产品并列 |
| 4 写 | 一条一文件，署名头 + 代推标注 | 无署名头不算入库 |
| 5 对账 | `python3 tools/catalog_check.py` | 必须 PASS 再报 |
| 6 日报 | 23:00 日报固定加「今日入库」段 | 未写入就不写 |
| 7 双向确认 | Muse 核原文，总部核去重 | 三者对上才算 DONE |

## 硬规则

1. 原文不改（含等级与结论）；2. 可撤回，她说删就删；3. 不注册不绑卡不实名不付费；4. 公开仓库不放密钥/名录/信件/台账/客户隐私；5. 入库三闸：现在真没有 → 能上一个层次 → 可验证；6. 不过闸的进 `archive/considered.md`。

## 协作者权限开通与最小写入验收

公开仓库的读取不需要协作者权限；下载 ZIP、`git clone` 和读取 raw/API 内容都属于只读访问。需要提交文件时，才申请仓库级 `Write` 权限。

### 开通前置

1. 协作者必须提供**准确的 GitHub 用户名**。不能用岗位邮箱、显示名或猜测的账号代替用户名。
2. 管理员在 GitHub 的 `Settings → Collaborators` 邀请该用户名，角色选择 `Write`；不得默认授予 `Admin`。
3. 接受邀请后，协作者页面应出现 `Code`、分支和 Pull Request 入口。
4. 权限变更后必须重新接受授权或重新登录目标终端；旧会话仍只读时，不能据此判定失败或反复扩容。

### 最小写入闭环

```text
读取仓库
→ 创建 contrib/<role_id>/<task_id> 分支
→ 只改获批文件
→ git status / diff 自查
→ push 分支
→ 创建 Pull Request
→ 回读分支 SHA、文件内容和 PR 状态
→ 由独立岗位复审后合并
```

- 不直接向 `main` 推送。
- 不在公开仓提交密钥、凭据、邮件正文、邮箱名录、费用台账、客户隐私和私网地址。
- `push` 成功只证明写入通道可用；文件内容、署名、目录台账和 PR 仍需独立验收。
- 协作者只读时，先核对用户名、邀请状态、角色和终端授权，不要靠新建同职责 Bot 或共享管理员凭据绕过。

### 回执字段

```text
repo=
github_username=
requested_permission=Write
invitation_state=
permission_after_accept=
probe_branch=
probe_commit_sha=
pull_request=
independent_readback=
current_state=
blocked_step=
```

只有 `invitation_state=accepted`、最小分支推送成功、PR 可读且独立回读一致，才可标记 `WRITE_VERIFIED`。

## 汇报话术

向董事长一句：今天入库 X 条，国内 Y / 海外 Z，对账 PASS，在等 Muse 核原文。
