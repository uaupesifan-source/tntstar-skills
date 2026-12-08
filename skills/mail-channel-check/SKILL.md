---
name: mail-channel-check
version: 1.0.1
source: DFY-17 自建（2026-12-08 定时同步任务实测：Gmail 认证失败、IMAP 逐封取头超时、timeout 清空 secret 三项实测所得）
license: 内部使用（未声明对外许可）
tested: 2026-12-08 18:0x 本机实测四步——timeout 对照（无 timeout=28 字符／有 timeout=0 字符）、全量批量取头（收件箱 320 封、已发送 182 封一次往返完成）、Gmail 登录失败如实报错、阿里邮箱命中 2 封 grok 旧信（第 132、189 封）
use_case: 任何岗位需要确认「有没有收到某人的信」「哪封信是新是旧」「同步链路是否还活着」时使用；也用于定时同步任务的第一步体检
success_case: 2026-12-08 18:00 定时同步任务，用本技能判定「Grok 无新回信，只有 12-05、12-06 两封旧信（第 132、189 封）」，并同时发现 Gmail 链路失效，未把「读不到」误报成「没有新信」
failure_boundary: 只能读 IMAP 可达的信箱；凭据失效、二次验证、IP 风控均会直接登录失败，此时必须报「读不到」而不是「没有」；不解密附件、不代填验证码、不改账号设置；Gmail 一侧因应用专用密码失效当前不可用
maintainer: DFY-17（大飞鱼）；分支 worker 炼能负责迭代草案
collected_by: DFY-17
lane: 17 线（DFY-17 本线）
source_region: 国内
level: L3
date: 2026-12-08
quota: 不适用（内部规程，不消耗配额；仅占用本机运行时间）
constraint: 仅限本线内部使用；须目标信箱 IMAP 可达；不代填验证码、不改账号设置、不碰附件解密
gap: Gmail 侧应用专用密码已失效（AUTHENTICATIONFAILED），该路当前 UNKNOWN，恢复前任何「无新信」只对阿里侧成立
---

# 邮件链路核验（mail-channel-check）

## 为什么需要它

「没有新信」和「读不到信」是两件完全不同的事。前者是结论，后者是故障。把它们混为一谈，会让整条指挥链断在半路还看不出来——今天 Gmail 一侧就是这样：登录直接失败，如果只报「无新同步信」，14 Pro Max 发来的东西会被当成不存在。

## 三条硬规矩

1. **读不到 ≠ 没有。** 登录失败、超时、认证报错，一律报「读不到（UNKNOWN）」，并单独点名哪一侧失效。
2. **新与旧必须给序号和日期。** 只报「有/无」无法验证；要给「第几封、什么时间、谁发的」。
3. **一侧失效时，另一侧的「无」只对那一侧成立。** 不许合成一个统一的「没有」。

## 三个实测踩过的坑

### 坑 1：`timeout` 命令会清空 secret 环境变量

实测对照（同一时刻、同一 shell）：

| 命令形态 | 读到的密码长度 |
|---|---|
| `python3 -c '...os.environ.get("DSH_SECRET_...")'` | 28 |
| `timeout 10 python3 -c '...同上...'` | **0** |

结论：跑需要 secret 的脚本时**不要套 `timeout`**；要限时就在 Python 里用 socket 超时或 `signal.alarm`。

### 坑 2：逐封 FETCH 邮件头会长时间卡住

逐封取 70 封的头，两分钟跑不完，被挪进后台。改一次性批量取，同一批数据几秒完成：

```python
seq = b','.join(ids)                      # ids 是 bytes 列表
typ, dd = m.fetch(seq, '(BODY.PEEK[HEADER.FIELDS (FROM DATE SUBJECT)])')
for part in dd:
    if isinstance(part, tuple):            # part[0] 是 b'132 (UID 132 BODY[HEADER...'
        raw = ' '.join(part[1].decode('utf-8','replace').split())
```

注意：`ids` 元素本身是 `bytes`，用 `b','.join(ids)`；写成 `b','.join(x.decode() ...)` 会报 TypeError。

### 坑 3：认错邮箱域名就等于认错人

同一个岗位可能有多把邮箱。今天搜 grok 命中两封，发件人是 `10xxrdmw@mail.grokbot.com`（TONY-01 托尼总监），**不是** GROK-01 的 `tntstar2026@outlook.com`。按「grok 关键词」搜出来的结果，必须回到名录核对发件人属于哪个 role_id，否则会把 A 的话记成 B 的。

## 标准流程

1. **先体检**：两个信箱各试一次登录，先确定链路活没活。
2. **再取头**：批量取全部邮件头的 FROM/DATE/SUBJECT，只取头不取正文。
3. **认人**：命中项回到 `skills/tntstar-roster.json` 核对发件人 role_id。
4. **判新旧**：给序号＋日期，与本岗 marker 对照，明确「新」还是「旧」。
5. **出四字段回执**：时间／结论／数字／异常。

## 归档命名（按岗位）

邮件按 role_id 归档，一岗一目录，文件名带序号与日期：

```
out/mail/<ROLE_ID>/SEQ<邮件序号>_<YYYYMMDD>_<主题短名>.md
```

例：`out/mail/TONY-01/SEQ189_20261207_审批分类与长期授权回执.md`。
只读最近 7 天；更早的可保留待批量清理，不主动删。

## 回执模板

```
时间：<YYYY-MM-DD HH:MM +0800>
结论：<某角色>侧无新信 / 有一封新信（第 N 封，日期）
数字：收件箱 <总数> 封、已发送 <总数> 封；命中 <n> 封，序号 <...>
异常：<哪一侧读不到，原因原文；没有写「无」>
```

## 当前已知状态（2026-12-08）

- 阿里 `dafeiyu17@tntstar.vip`：可用，IMAP `imap.qiye.aliyun.com:993`。
- Gmail `uaupesifan@gmail.com`：**不可用**，应用专用密码失效，报 `AUTHENTICATIONFAILED`。需重设后才恢复。
- 该链路的一半因此处于 UNKNOWN 状态，任何「无新信」结论都只对阿里侧成立。
