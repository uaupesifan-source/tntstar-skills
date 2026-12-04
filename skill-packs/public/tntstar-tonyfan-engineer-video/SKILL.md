---
name: tntstar-tonyfan-engineer-video
description: Build or revise Tony帆 / TNTSTAR engineering explainers in ChatCut Desktop and deliver a verified 180-second, 1920×1080 editable Jianying draft. Use when the request involves this series, its 35-shot EDL, nine voiceover blocks, Tony帆 presenter window, or a trustworthy software-product progress report.
metadata:
  short-description: Tony帆工程师知识视频的可编辑工程流水线
---

# Tony帆工程师知识视频

把 Tony帆 / TNTSTAR 知识视频做成真实的分层剪辑工程，而不是把一条烘焙成片导入后称为“可编辑工程”。

## 何时使用

用于新建或修改 TNTSTAR / Tony帆的横屏工程知识视频，尤其是 180 秒的 Codex、DeepSeek、双机协同、手机控制台、自动剪辑与可验证交付主题。

如果只是一条无关的普通口播视频，改用通用口播或剪辑工作流。

需要执行通用的室内口播数字人知识视频流程时，优先配合 `indoor-digital-human-knowledge-video`。本技能保留 Tony帆系列的脚本、事实与已验证工程参数；通用执行包负责口型、人物连续性、镜头表、字幕、混音和技术验收。

## 已验收基线

- 画布：1920×1080，30 fps，180 秒。
- 主轨：35 个独立画面切点，对应 EDL 的 35 个镜头。
- 窗口轨：31 个窗口素材片段；4 个人物口播位不铺窗口。
- 人物轨：当前审计快照为 26 个待机静帧片段 + 4 个 520×598 人物视频片段。
- 标题轨：35 个透明标题层。
- 数据卡轨：3 个独立数据卡。
- 旁白轨：9 个独立克隆音色 WAV，起点为 0、12、32、58、86、110、138、158、170 秒。
- 音乐轨：1 条独立 BGM，音量约 0.10。
- 字幕：独立字幕轨，约 61 个 Cards；不烧录到窗口素材里。
- 剪映导出结构：8 条轨道、134 个视频片段、10 个音频片段、61 个字幕片段。
- 已验证混音：约 −15.8 LUFS，true peak −6.0 dBFS。

## 必须保留的事实

原样保留下列口径：

- Windows 客户端 `0.173.0`
- 小程序 `0.6.0`
- 手机控制台 `v2026-10-17.74`
- 客户端 27 项测试通过
- 核心 API 本机闭环 HTTP 200、0 错误
- “受控体验·免费反馈阶段”
- 候选页面不等于正式上线

不得写成已全面上线、已有付费用户、大量用户，或暗示与 OpenAI、DeepSeek、LiveKit、Pipecat 存在官方合作。

## 工作流

1. 读取 [references/tonyfan-180s-script.md](references/tonyfan-180s-script.md) 和 [references/verified-project.md](references/verified-project.md)，确认本次任务是否应沿用原脚本或只借用其结构。
2. 保留原始试听时间线，不要覆盖。用 ChatCut Desktop 的 `manage_timelines` 复制并重命名新工程。
3. 使用 `02-窗口素材` 原图建立独立窗口轨，使用 `03-包装素材` 建立数据卡轨；不要把已烘焙母版当作唯一画面。
4. 使用 [references/edl-35shots.csv](references/edl-35shots.csv) 排布 35 个镜头。EDL 的时间码是“分:秒”，不是“时:分:秒”；统一转换成 30 fps 帧号。
5. 使用 [references/rebuild-playbook.md](references/rebuild-playbook.md) 的轨道几何、人物裁切、标题层和字幕规则。运行 `scripts/build-title-layers.ps1` 可以重建底板与 35 张透明标题层。
6. 将九段 `segment-01.wav` 至 `segment-09.wav` 逐一放在 A1 指定起点；不要把 180 秒试听总轨当最终旁白。
7. 完成剪辑后再修正源转写并生成字幕，避免先做字幕、后改片段导致返工。
8. 从 ChatCut 导出 MP4、SRT 和 `format="jianying"` 草稿。用 `scripts/validate-jianying-draft.ps1` 验证时长、轨道和片段数。
9. 报告实际产物路径、结构统计、响度、峰值和哈希；不要把“工具返回成功”当成全部验收。

## 可编辑性硬门槛

交付前必须同时满足：

- 视频主轨存在 35 个真实片段，不是一条 180 秒视频。
- 窗口、人物、数据卡、标题和字幕位于彼此独立的轨道。
- 剪映草稿中至少存在 5 条视频轨、2 条音频轨和 1 条文字轨。
- 旁白为九段独立音频，并各自落在原始时间窗内。
- 字幕是文字轨，不是画面烧录。
- 不能直接修改剪映正在打开的草稿。若通过 ChatCut 导出新草稿，先确认它不在剪映中打开，再进行检查。

## 生产版本与审计快照的区别

35 镜工程的轨道、切点、字幕和响度数据已经核验，可作为版式与工程结构基线。新的生产版本还必须满足 `indoor-digital-human-knowledge-video` 的人物动态要求：

- 人物静帧不得连续冒充口播超过 1.5 秒；
- 静态人物窗至少加 1.5%–3% 缓慢推近或换成真实微动素材；
- 口型偏差超过 2 帧时，人物窗只保留身份功能，主要信息转到真实操作或数据覆盖；
- 当前已导出的历史快照不因上述规则追溯删除，但不得把静态人物窗截图当作新的标准做法。

## 本机已验证产物

最终工程和成片路径见 [references/verified-project.md](references/verified-project.md)。这些路径只属于当前 Windows 主机；跨机复用时重新定位素材，不要照搬不可访问的绝对路径。
