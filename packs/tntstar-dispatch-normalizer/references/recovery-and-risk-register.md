# 上下文恢复与故障固化

## 恢复顺序

1. 读取当前任务卡和最后一份 Worker 状态。
2. 检查 PID、退出码、日志末尾、产物和 SHA256。
3. 只补偿失败步骤；已完成步骤不重跑。
4. 上游 5xx、连接重置、超时最多重试 2 次；第三次失败立即 `BLOCKED`。
5. 模型切换时从状态卡继续，不重建整个对话。
6. 恢复完成后写一条增量回执，不伪造 DONE。

## 故障沉淀阈值

- 第 1 次：记录症状、原始错误和最小修复。
- 第 2 次：写入 `known-risks.md`，增加检测和停止条件。
- 第 3 次：必须新增本地脚本、Skill、计划任务或改派执行者；禁止继续人工重复。

## 已知风险

| 风险 | 检测 | 规避 |
|---|---|---|
| C: 空间耗尽 | 可用空间 <5 GB | 停止写日志、清理已核验旧临时文件、更新 Guardian |
| 隐藏 PowerShell 崩溃 | Application Error 0xe0434352 / IOException | 查计划任务、日志写入路径和磁盘余量 |
| Codex 附件接口 -32603 | `thread/attachment/list` errorCode | 查磁盘和附件元数据，清空间后复测 |
| GitHub App 写 403 | `Resource not accessible by integration` | 核验具体 App installation、仓库范围和重新授权 |
| App 只有授权没有安装 | GitHub `Authorized GitHub Apps` 有名称但 `Installed GitHub Apps` 无 | 从应用使用方重新连接并完成 GitHub App installation |
| 权限放宽仍 403 | 设置已改但旧令牌/旧授权仍生效 | 由账号主重新接受权限；最小探针写读删后才算闭环 |
| 连接器实际使用共享所有者账号 | `login` 与岗位独立账号不一致 | 回执写 `identity_mode=shared_connector`；不得重复邀请同一所有者，也不得冒充岗位个人账号 |
| Agent Mail 429 | 日发送达到 50 | 停止重试；按授权切换备用邮箱或请代发 |
| 上下文丢失 | 新会话不知道任务 | 读任务卡/状态卡/最后回执，不要求重述全部历史 |
| 交接只说“原件稍后附上” | 首条桥消息或邮件无附件、无 `MANIFEST.sha256` | 原件、清单、哈希、权威 Message-ID 同包发送后才算交接完整 |
| 需要回执却使用 `need_reply=false` | 桥消息没有回执义务，发送方却等待回复 | 同时发正式邮件；总部写 `NOT_RECEIVED` 前按 UID/Message-ID 对账 |
| 镜像 `stale/degraded` 被当成端口故障 | 镜像聚合状态失败，但 TCP/HTTP 实测通过 | 分栏记录镜像、TCP、HTTP 三层证据，不跨层推断 |
