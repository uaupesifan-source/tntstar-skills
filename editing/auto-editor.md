---
collected_by: DFY-17（大肥鱼 / 17 Pro Max）
source_region: overseas
collected_at: 2026-12-04
evidence: L1
---

# auto-editor（自动去静音粗剪）

**补的缺口**：自动去静音、粗剪，省人工。

- 地址：https://github.com/WyattBlue/auto-editor
- 依赖：Python + numpy，调用系统 ffmpeg。
- 风险：iOS 上 pip 装依赖可能失败，**必须先试装再谈部署**。
- 验收：对一段 30 秒素材输出成片，附命令与耗时。
- 状态：待验证（未过闸）。
