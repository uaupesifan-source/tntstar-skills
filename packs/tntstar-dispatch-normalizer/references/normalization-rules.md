# 语音与岗位路由归一规则

## 常见高置信纠错

| 原始转写 | 正确对象 | 处理 |
|---|---|---|
| Couser、Corsor、Cursor Agent | Couser / Cursor 身份需按上下文区分 | 企业邮只对应 `couser@tntstar.vip`；产品登录是 Cursor |
| 大飞鱼、大肥鱼、打飞鱼 | 大飞鱼 | 必须再区分 14 Pro Max / 17 Pro Max |
| 大飞鱼17、大飞鱼二 | 17 Pro Max 大飞鱼 | `dafeiyu17@tntstar.vip` |
| 大飞鱼14 | 14 Pro Max 大飞鱼 | `dafeiyu@tntstar.vip` |
| 小度、小豆 | 小豆 | 工作邮 `tonytntstar@agent.qq.com`；会议室邮 `xiaodou@tntstar.vip` |
| 缪史、Muse、Meta Muse | Muse | 主邮 `tntmuse@agent.qq.com`；GitHub App 名 `Meta Muse AI` |
| 60（董事长口语转写） | Muse | 2026-12-08 董事长明确更正；“60”不是小豆，材料应发 `tntmuse@agent.qq.com` |
| Mac、笔记本、麦克斯 | Mac调度 | 调度岗位，不等于本机 Windows |
| Windows、温总、Win 总工 | Windows总工 | 判断实际发件身份时读取邮箱矩阵 |
| 总部、GPT总部、ChatGPT | ChatGPT总部 | 正式入口 `uaupesifan@gmail.com` |
| Grok、Tony、Grokbot | Tony总监 / Grok | 邮箱与其他身份分开核验 |

未经权威名录确认，不得根据同音词创造新邮箱、账号、仓库或人员。

## 岗位与邮箱来源

优先读取：

1. 项目 `AGENTS.md`
2. `C:\Users\INTEL\.codex\skills\tntstar-team-reporting\references\mailbox-matrix.md`
3. 最新邮件或用户本轮明确修订

冲突时以董事长最新明确指令为准，并把旧值标为 `SUPERSEDED`。

## 任务卡必要字段

- `task_id`
- `raw_input`
- `normalized_goal`
- `requested_by`
- `authority_source`
- `owner`
- `executor`
- `mailbox`
- `deliverable`
- `acceptance`
- `evidence_path`
- `risk_level`
- `approval_required`
- `max_model_api_attempts`
- `duplicate_guard`

## 歧义门禁

出现以下任一情况停止派工并请用户确认：

- 同一简称可能对应两个岗位或设备。
- 邮箱、仓库、分支不是已核验值。
- 任务要发送密码、OTP、Cookie、Token 或修改权限/付款/生产发布。
- 用户要求“全部同事”“统一发送”，但没有明确内容和授权范围。
- 输入同时包含旧决定和新决定，且无法判断哪条生效。
