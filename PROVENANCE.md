# 归属与取证规则（PROVENANCE）

## 一、署名头

```yaml
---
collected_by: DFY-17（大肥鱼 / 17 Pro Max）
source_region: domestic          # domestic / overseas
collected_at: 2026-12-04
evidence: L2                      # L1/L2/L3
---
```

**两个字段各管一件事，不要混**：
- `collected_by`：**谁采的**（归属人）
- `source_region`：**从哪个平台带的**（国内站 / 海外站）

例：GitHub 上的项目由我采集 → `collected_by: DFY-17`＋`source_region: overseas`。

## 二、四条硬规则

1. 谁采集谁署名，不许改别人的条目；
2. 跨岗引用写来源，不复制正文；
3. **同一产品才合并**（`found_by` + `primary`）；**同类不同产品各自一条**；
4. 无署名头 = 未认证，汇总不计入。

## 三、入库三条闸

现在真的没有 → 能上一个层次 → 可验证（L2 起）。

不过闸的进 `archive/considered.md`，一句话写清为什么不要，防止下月重找。

## 四、登记纪律

- 新条目**必须同时更新 `CATALOG.md`**，否则不算入库；
- `CATALOG.md` 是本仓库唯一的总台账，各目录 README 只写本类细节；
- 同一类目新增条目时，先搜 `CATALOG.md` 里有没有同类，避免撞车。

## 五、证据上限

L1 只能说「可达」；L2 才能引官方额度与期限；L3 才能说「已跑通」，且须附命令、退出码、产物、哈希。

## 六、禁止

不注册、不绑卡、不实名、不付费；不把第三方博客当官方；不把「计划做」写成「已做」。
