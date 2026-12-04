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

**两个字段各管一件事**：`collected_by` 是谁采的（归属），`source_region` 是从哪个平台带的（地区）。

例：GitHub 上的项目由我采集 → `collected_by: DFY-17` + `source_region: overseas`。

## 二、四条硬规则

1. 谁采集谁署名，不许改别人的条目；
2. 跨岗引用写来源，不复制正文；
3. 同一产品才合并（`found_by` + `primary`）；同类不同产品各自一条；
4. 无署名头 = 未认证，汇总不计入。

## 三、代推规则（MUSE-01 → DFY-17）

MUSE-01 当前没有本仓库写入连接器，其条目由 DFY-17 代推。**四条不能破**：

1. **原文不改**：她写什么推什么，不改字、不改判断，包括等级与结论；
2. **双向署名**：在署名头下加一行
   ```yaml
   pushed_by: DFY-17 (on behalf of MUSE-01)
   ```
3. **凭证留痕**：提交信息写「代推：MUSE-01 的 <主题>，原信 Message-ID=<...>」，日后可回查；
4. **可撤回**：她说哪条不要，立即删，不解释、不拖。

**代推不是永久安排**：MUSE-01 具备写入能力后自行维护，DFY-17 只做对账（`tools/catalog_check.py`）。

## 四、入库三闸

现在真的没有 → 能上一个层次 → 可验证（L2 起）。

不过闸的进 `archive/considered.md`，一句话写清为什么不要，防止下月重找。

## 五、登记纪律

- **一条资源一个文件**，不把多条塞进同一文档（否则文件数与台账行数永远对不上）；
- 新增必须同时更新 `CATALOG.md`，否则不算入库；
- 改完跑一次 `python3 tools/catalog_check.py`，不一致逐条改。

## 六、证据上限

L1 只能说「可达」；L2 才能引官方额度与期限；L3 才能说「已跑通」，且须附命令、退出码、产物、哈希。

## 七、禁止

不注册、不绑卡、不实名、不付费；不把第三方博客当官方；不把「计划做」写成「已做」。
