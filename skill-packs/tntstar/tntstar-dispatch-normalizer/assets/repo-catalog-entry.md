---
collected_by: Windows总工
source_region: domestic
collected_at: 2026-12-06
evidence: L3
distribution: public-sanitized
deploy_path: skills/tntstar-dispatch-normalizer/
requires: Python 3.10+
---

# TNTSTAR 调度归一化

完整可部署 Skill：

- `skill-packs/tntstar/tntstar-dispatch-normalizer/SKILL.md`
- `skill-packs/tntstar/tntstar-dispatch-normalizer/scripts/find_skills.py`
- `skill-packs/tntstar/tntstar-dispatch-normalizer/scripts/validate_task_card.py`
- `skill-packs/tntstar/tntstar-dispatch-normalizer/scripts/skill_sync.py`

功能：

- 语音/口语纠错后生成任务卡；
- 本地与仓库技能检索；
- 单 owner、单 executor；
- 回执通道、发送模式、写证据和故障复现字段；
- 本地优先、模型 API ≤3 次；
- 故障第2次登记、第3次固化；
- 零模型仓库同步与差异检查。

公共版本已脱敏，不包含岗位邮箱地址、本机路径、密码、Token、Cookie 或内部网络。
