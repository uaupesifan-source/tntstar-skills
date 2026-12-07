# registry · 机器可读台账

本目录放四张表，供脚本与各岗程序读取；`CATALOG.md` 仍是人读台账，两者需保持一致。

| 文件 | 用途 | 关键字段 |
|---|---|---|
| `agents.json` | 岗位与邮箱 | role_id、name、dept、domain、mailbox、reports_to |
| `skills-catalog.json` | 技能清单 | 八字段登记（见下）＋ domain、path、status |
| `resource-catalog.json` | 资源清单 | type、source_url、license、region、status |
| `capability-matrix.json` | 岗位×能力 | 0 无 / 1 会读 / 2 可独立使用 |

## 每项新增技能必须登记八项

1. `source` 来源：谁采集、从哪里来，附可点链接或 commit
2. `license` 许可：MIT／Apache-2.0／CC-BY／商用限制／UNKNOWN
3. `version` 版本：文件或包版本，无版本写 UNKNOWN
4. `tested` 测试：测了什么、在哪测、退出码或哈希
5. `use_case` 使用场景：什么情况下用它
6. `success_case` 成功案例：至少一条可核实例；没有写 UNKNOWN，不许编
7. `failure_boundary` 失败边界：什么情况下不能用、已知会怎么坏
8. `maintainer` 维护责任人：role_id，不写人名

缺任一项视为未登记，不入 skills-catalog。

## 禁止入库

原始密码、令牌、Cookie、验证码、客户隐私、未成年人素材、私有业务代码、内网地址与凭据。发现即从公开仓移除并记 incident。

## 署名头

技能文件仍须带九字段署名头（collected_by、pushed_by 等），格式见 `PROVENANCE.md`。不代他人填写 collected_by。
