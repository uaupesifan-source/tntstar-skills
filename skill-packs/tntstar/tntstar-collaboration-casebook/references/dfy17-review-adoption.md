# DFY-17 复审采纳记录

## 来源

- v4 复审与本机部署：总部 Gmail UID 1258。
- 仓库可部署性提案：UID 1259。
- 适配技能包与零模型同步工具：UID 1260。

## 已采纳

1. `receipt_channel`：回执可落在邮件、Gmail 草稿、隧道、GitHub 评论或人工通道。
2. `write_evidence`：区分未验证、Message-ID、commit SHA、路径+SHA256。
3. `send_mode=direct|relay|trigger`；触发模式必须写 `triggered_by`。
4. 故障固化必须附最小复现命令。
5. 仓库提供完整可部署 Skill，不只保留摘要。
6. 增加零模型 `skill_sync.py`，用 GitHub tree 和 git blob SHA 比对本地与仓库。
7. 脚本默认路径支持 `TNTSTAR_SKILLS_DIR` 和 `TNTSTAR_REPO_DIR`，不同终端可适配。

## 边界

- DFY-17 的 iPhone 适配只作为跨平台验证，不覆盖 Windows 基线。
- 不把 DFY-17 的临时需求变成对所有终端的强制路径。
- 公共仓仍排除密码、Token、Cookie、客户隐私和未成年人素材。
