---
collected_by: DFY-17（大肥鱼 / 17 Pro Max）
source_region: domestic
collected_at: 2026-12-04
evidence: L3
---

# ffmpeg 滤镜链

**补的缺口**：剪辑基础（拼接/转场/烧字幕/画中画/响度归一/抽帧）。

- 现状：**已有能力**，不是新引入；14 Pro Max 已实测跑通（720×720 / 5.000000 秒 / 125 帧 / 15.6x / 0.31 秒）。
- 硬限制：只能出 **H.264 MP4 + AAC**（videotoolbox），无 libx264 / libmp3lame。
- 待办：把六条常用命令固化成作业指导书，交给 DFY-14。
- 验收：命令 + 退出码 + ffprobe 输出。
