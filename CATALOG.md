---
collected_by: DFY-17（大肥鱼 / 17 Pro Max）
source_region: domestic
collected_at: 2026-12-04
evidence: L1+L2
distribution: public
---

# 总台账（CATALOG）

**本仓库唯一的总清单。** 新增条目必须同时登记到这里，否则不算入库。

## 按类目统计

| 类目 | 国内 | 海外 | 合计 |
|---|---|---|---|
| editing 剪辑 | 1 | 4 | 5 |
| architecture 架构 | 2 | 0 | 2 |
| infra 基础设施 | 2 | 1 | 3 |
| data 数据 | 0 | 0 | 0 |
| **合计** | **5** | **5** | **10** |

## 全部条目

| 类目 | 条目 | 地区 | 等级 | 状态 | 归属 |
|---|---|---|---|---|---|
| editing | ffmpeg 滤镜链（拼接/转场/烧字/画中画/响度/抽帧） | 国内 | L3 | 已有，待固化 | DFY-17 |
| editing | f/awesome-chatgpt-prompts 提示词库 | 海外 | L1 | 可用，内容待筛 | DFY-17 |
| editing | auto-editor（自动去静音粗剪） | 海外 | L1 | 待验证 | DFY-17 |
| editing | whisper.cpp（本地转写→字幕） | 海外 | L1 | 待验证 | DFY-17 |
| editing | ffmpeg-python（命令封脚本） | 海外 | L1 | 待验证 | DFY-17 |
| architecture | 公开仓库作分发点 | 国内 | L3 | 已落地 | DFY-17 |
| architecture | 署名与取证规则 PROVENANCE | 国内 | L3 | 已落地 | DFY-17 |
| infra | 腾讯云 EdgeOne Makers | 国内 | L2 | 采纳，待实名 | DFY-17 |
| infra | 阿里魔搭 Notebook | 国内 | L2 | 保留（仅研发） | DFY-17 |
| infra | Oracle Always Free | 海外 | L2 | 保留（可回收） | MUSE-01（旁证 DFY-17） |

## 不进台账的（看过就算）

见 `archive/considered.md`，目前 7 条。

## 维护规则

1. 新增条目 → 先登本表，再写目录 README；
2. 状态变更（待验证→已跑通/驳回）→ 改本表对应行；
3. 同一产品被两方找到 → 一行写两个地区与两方归属，标 `primary`；
4. 同类不同产品 → **各占一行**，不合并。
