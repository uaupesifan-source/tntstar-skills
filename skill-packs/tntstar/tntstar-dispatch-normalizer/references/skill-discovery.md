# 任务前技能发现与分发

## 每次任务前

1. 从任务中提取 3–8 个检索词，例如 `github permission`、`mailbox imap`、`voice normalize`、`github repo`。
2. 运行：

   ```powershell
   python <LOCAL_SKILL_ROOT>\tntstar-dispatch-normalizer\scripts\find_skills.py --query "github permission" --query "mailbox" --limit 10
   ```

3. 检查两类来源：
   - `local`：`<LOCAL_SKILL_ROOT>`
   - `repo`：优先使用 `<PRIVATE_NODE_ROOT>\github-repos\uaupesifan-source-tntstar-skills-7d093ed` 的本地镜像
4. 只读取与任务直接相关的 `SKILL.md` 和必要 reference；不要加载整个技能库。
5. 输出中分别查看 `local_matches` 与 `repo_matches`。通用词命中不等于适用，必须结合描述和岗位边界人工筛选。
6. 将候选写入任务卡：
   - `skills_required`
   - `skill_sources`
   - `skills_used`
   - `skills_gap`

7. 检查仓库与本地是否真的可部署：

   ```powershell
   python <LOCAL_SKILL_ROOT>\tntstar-dispatch-normalizer\scripts\skill_sync.py --json
   ```

   `missing_locally=[]` 且目标 Worker 实测通过，才能写“已部署”。

## 选择原则

- 先本地、后仓库，先现有、后新建。
- 外部开源仓库只有在核对许可证、版本、依赖和兼容性后才可引入。
- 岗位专属路径、Keychain、私有 IP 或账号信息不能原样发给其他终端。
- 仓库技能不能直接证明已经部署到该岗位；必须由目标 Worker 实际使用并回传结果。
- 没有合适技能时明确写 `NO_MATCHING_SKILL`，不要因关键词相似而错误套用。

## 分发

- 同一任务只把必要技能包发给对应执行岗位。
- 技能包注明来源、commit/SHA256、适用平台、权限边界和验证状态。
- 需要全员参考的优化先提交总部；由总部决定是否发布到开发部仓库或统一分发。
- ChatGPT 总部发布统一任务卡与技能使用基线；各岗位采用同一必要字段，但可按本机系统、权限和 Worker 能力做本地适配。
- 本地适配不得改变授权来源、脱敏、额度、重试上限和验收语义；适配版本需回报差异、原因、commit/SHA256。
- 每个岗位看到其他岗位的技能使用记录后，可以提出优化和 Bug 修复，但不能把自己未经目标终端验证的适配写成已部署。

## 完成回执

```text
skills_required=
skills_used=
skill_sources=
skills_gap=
skill_optimization=
```

各岗位看到相同的字段后，可判断自己缺什么能力，并提交各自版本的技能优化或 Bug 修复。
