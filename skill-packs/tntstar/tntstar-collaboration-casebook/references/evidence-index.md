# 案例证据索引

## Windows 调度归一化 Skill

- 本地目录：`<local-skill-root>/tntstar-dispatch-normalizer`
- 本地 v4 包 SHA256：`F71A5DAB81FC174F44183A1F9422D2E924B833CC5B8FB77221189EDAF5564AF7`
- 结构校验：`Skill is valid`
- 示例任务卡：`ok=true`、`errors=[]`

## Mac 技能包

- 附件：`TNTSTAR-RECOVERY-SKILL-PACK-20261206-0205.tar.gz`
- SHA256：`0B29B92C13AC5BB213A442CDE82A5737F3609538AD4A040EF2CD8764392DCF22`
- 采用：意图归一化、恢复 Guardian、API 预算上限。
- 排除：Mac 固定路径、macOS Keychain 和 Mac 专属端口。

## Muse GitHub App 案例

- App：Meta Muse AI。
- 写入 commit：`a4a0a8d7c30370fafdc7ccd851dd9959f105765c`
- 清理 commit：`3f540f8a9d67c5d04fcd5f4ef9c76b8cf4a9464e`
- 当前 main probe 路径：0。
- 关键判断：Authorized App 不等于 Installed App；权限变化后由安装方重新接受。

## Windows Guardian 案例

- Worker：`P1-NEW002-NETWORK-GUARDIAN`
- 脚本：`<private-node>/guardian/network-guardian.ps1`
- 计划任务：`TNTSTAR P1-NEW002 Network Guardian`
- 故障：C 盘空间耗尽导致状态写入 `disk space insufficient`，隐藏 PowerShell 失败。
- 修复：旧临时文件迁到 D 盘隔离归档；恢复后连续心跳 READY。

## 邮件证据

- 17Pro Skill 复审任务：总部 Gmail UID `1256`。
- 17Pro v4 复审完成与本机部署：总部 Gmail UID `1258`。
- 17Pro 仓库可部署性提案：总部 Gmail UID `1259`。
- 17Pro 适配包与零模型同步工具附件：总部 Gmail UID `1260`。
- Muse 方法来源回执：总部 Gmail UID `1257`。
- Muse 写权限闭环：总部 Gmail UID `1250`。
- Muse 案例归档请求：总部 Gmail UID `1252`。
