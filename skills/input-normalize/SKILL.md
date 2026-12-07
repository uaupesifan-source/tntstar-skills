---
collected_by: UNKNOWN（采集人待核；源头 git 2026-12-05T20:31Z uaupesifan-source）
source_region: domestic
collected_at: 2026-12-06
evidence: L3
source_commit: 2026-12-06 04:31 CST batch；Tony 主审署名
deploy_path: skills/input-normalize/
requires:
  - none (pure text processing)
superseded_by: null
---

# input-normalize

## 目的
接收用户口语/自然语言输入，先做标准化处理：
- 纠正错别字与口语化表达
- 映射到正确岗位、邮箱、仓库路径
- 统一口径（例：小豆、大飞鱼 17 Pro Max、Windows 总工等）
- 输出结构化结果，供后续分析、调度、API 推理使用

优先使用本地/仓库技能，减少对话框上下文理解的 API 消耗。

## 输入
- raw_text: 用户原始口语
- optional: context (当前任务背景)

## 输出（JSON）
```json
{
  "normalized_text": "修正后的清晰任务描述",
  "mapped_roles": ["Windows总工", "小豆"],
  "mapped_emails": ["tntparkourstar@agent.qq.com", "tonytntstar@agent.qq.com"],
  "typo_fixes": [{"original": "大飞", "corrected": "大飞鱼"}],
  "repo_refs": ["uaupesifan-source/tntstar-skills/skills/input-normalize/SKILL.md"],
  "next_action": "dispatch_to_tony or analyze"
}
```

## 使用步骤
1. 接收 raw_text
2. 应用固定映射表（岗位邮箱永久映射见仓库记忆）
3. 纠正常见错别字
4. 输出上述 JSON
5. 退出码 0 = 成功

## 依赖
无外部脚本。可被 Tony总监、分流官或其他 Bot 优先调用。

## 验收
- 输出包含 normalized_text 且非空
- mapped_roles / mapped_emails 与已知映射一致
- 退出码 0

## 版本
2026-12-06 初版，按 A 方案结构。
