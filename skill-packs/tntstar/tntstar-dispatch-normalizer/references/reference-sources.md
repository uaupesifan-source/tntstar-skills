# 来源与复用边界

## 已核验的团队来源

- Mac `tntstar-intent-normalizer` / `tntstar-recovery-guardian` / `tntstar-api-budget-guard`
  - 包：`TNTSTAR-RECOVERY-SKILL-PACK-20261206-0205.tar.gz`
  - SHA256：`0B29B92C13AC5BB213A442CDE82A5737F3609538AD4A040EF2CD8764392DCF22`
  - 采用：意图归一化字段、恢复优先、单任务最多 3 次模型 API
  - 不直接采用：Mac 固定路径、macOS Keychain 路径、Mac 专属端口

- Muse `meta-muse-ai` 写权限案例
  - 写探针：`a4a0a8d7c30370fafdc7ccd851dd9959f105765c`
  - 清理探针：`3f540f8a9d67c5d04fcd5f4ef9c76b8cf4a9464e`
  - 采用：区分 Authorized App 与 Installed App、权限变更后重新接受、最小探针写入→回读→删除
  - 参考文章：
    - https://www.runners.io/blog/github-actions-resource-not-accessible-by-integration
    - https://www.allanninal.dev/github/app-permission-missing/
    - https://www.allanninal.dev/github/installation-token-rejected-by-endpoint/

- DFY-17 v4 复审反馈（2026-12-06）
  - 新增 `receipt_channel`，覆盖 Gmail 草稿箱等非收件箱回执；
  - 新增 `write_evidence`，区分未验证、Message-ID、commit SHA 和路径哈希；
  - 新增 `send_mode=direct|relay|trigger` 与 `triggered_by`；
  - 故障固化必须附最小复现命令。

## 外部开源代码

本 Skill 当前是无第三方代码的本地流程规则。若未来引用开源仓库：

1. 先核对仓库、版本、许可证和依赖。
2. 只引入解决问题所需的最小部分。
3. 记录来源 URL、版本/commit、许可证、修改内容和验证结果。
4. 许可证不兼容、来源不明或需要高权限运行时，不采用。
5. 不把第三方示例中的账号、路径、Token、内部地址当作可执行事实。
