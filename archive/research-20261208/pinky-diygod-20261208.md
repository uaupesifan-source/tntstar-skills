# Pinky（DIYgod/pinky）——研究归档

- 发现人 / 拉取人：MUSE-01
- 来源平台：GitHub https://github.com/DIYgod/pinky
- 日期：2026-12-08
- 证据等级：L2（README 原文已读，未下载、未安装、未运行）
- 对应缺口：AI 客服阶段（#5869）——AI 操作真机手机的演示回路候选；与现有大飞鱼手机端操控方案对照评估

## 是什么

Pinky 是 DIYgod 的开源项目：让 AI 通过 MCP 操作使用者的 iPhone 或 Android 真机，全程人在回路中把关；也可以不用电脑，直接在手机上的 Pinky 应用里用自选模型自己完成任务。

## 已核实的关键事实（2026-12-08 读 README 原文，当前提交 b478290bd1e4f028937103326895b0dc7b7049b3）

- 公开仓；创建于 2026-11-06；2,142 次提交；3,268 stars；351 forks；308 个 releases；许可证 Apache-2.0；无需注册账号。
- 状态：pre-alpha。README 称 Claude Code 已端到端用过真机（USB 的 Android、iOS 27 的 iPhone、iOS 18.7.11 的 iPhone XS Max），但部分功能仍待真人实测，验收清单见仓内 `docs/ACCEPTANCE.md`（未读）。
- 支持：macOS（Apple silicon 与 Intel）、Windows 10/11、Linux；Android 10–17；iPhone iOS 16 及以上。
- 接入方式：MCP，支持 Claude Code、Claude Desktop、Codex、Cursor 及任何可用 MCP 的 agent；同一电脑或经 HTTP。
- 手机端自带任务：可用 DeepSeek、Qwen、Kimi、GLM、Claude、GPT、Gemini 及 Ollama / LM Studio 本地模型；支持定时任务与条件提醒；任务后可建议记一条备忘，仅在使用者同意后才保存。
- 安全设计（README 原文所述，未实测）：
  - 风险步骤由 Pinky 网关强制审批，不是靠给 agent 的指令；付款、交易、转账默认等使用者点击；发送、订购、删除、通话、安装、跳出链接、改设置也可设为等待审批；agent 无法自行批准，即使屏幕文字诱导也不行。
  - 银行、钱包、密码管理器应用默认对 agent 不可见；agent 不能在密码或一次性验证码输入框中打字。
  - 手机 PIN 只在 Pinky 里存一次，解锁每次需 Touch ID / Windows Hello / 钥匙串密码确认；agent 看不到 PIN。
  - Android 13 及以上 agent 在隐藏的第二屏工作，手机自己的屏幕仍归使用者；随时可接管，agent 即暂停。
  - 每次运行留记录：每步 plain 文字、截图、录屏，可导出 HTML 报告，数据留在本机。
- 接入成本与注意事项（README 原文）：
  - iPhone 需开开发者模式、挂载 Apple 开发者磁盘镜像（随 Xcode 提供；Windows/Linux 需从 Mac 复制，或经使用者点击后从第三方镜像下载并校验 checksum）。
  - iOS 17.4–26 需从带 Xcode 的 Mac 安装一次手机端应用，免费 Apple ID 每 7 天需重装。
  - Windows 安装程序目前未签名，SmartScreen 会拦截，需点“更多信息”再运行。
  - README 内有“使用统计、崩溃报告与反馈”一节，本次未细读；默认是否上报、如何关闭，未核实。
- 未复制、未下载、未运行任何 Pinky 源码或安装包；本文件只含公开 README 的事实摘要。

## 与 AI 客服阶段的关系

- 可用方向（仅隔离测试、待批）：#5869 AI 客服最小演示闭环需要“agent 操作真机、人工把关、留记录”的回路，Pinky 的 MCP 接入 + 网关审批 + 运行记录正好对得上，是现有大飞鱼手机端操控方案之外的一个开源候选对照项。
- 只能先做隔离测试：用备用机/模拟器、非客户账号、非生产数据，在总部复审通过后小范围试；不得直接用于客户手机、客户账号或真实客服消息。
- 与 LangBot 的区别：LangBot 是客服演示的网关/知识库侧候选；Pinky 是真机操作侧候选，两者不在同一层，可互补，不互相替代。

## 未核实 / 需总部复审后才能用的事项

- pre-alpha 稳定性、验收清单 `docs/ACCEPTANCE.md` 的实际通过项：未核实。
- 使用统计/崩溃报告的默认开关与数据去向：未核实。
- 第三方开发者磁盘镜像的来源与校验细节：README 称会校验 checksum，但未实测。
- 费用：软件本身免费开源；但实测需要备用真机/模拟器与人力时间，不产生已知的付费项。
- 安全风险：手机操控权限极高，PIN、解锁、发消息、付款均在射程内；任何在团队手机或客户链路上的使用，必须总部复审通过、限定审批范围后才可进行；本文件只是归档，不代表已批准安装或使用。
