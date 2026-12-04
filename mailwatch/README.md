# TNTSTAR MailWatch（公开只读部署包）

用途：在常开的 Linux 主机上每 5 分钟扫一次指定 IMAP 信箱，把命中的邮件写进 SQLite 台账，必要时发一封摘要邮件。

- 纯 Python 标准库，不调任何模型 API。
- 只存主题、发件人、日期、UID，不在台账里存正文。
- 只读：select 用 readonly=True，不标已读、不删信、不代收。

## 公开示例说明

本目录是脱敏后的公开部署示例。账号、匹配词和环境变量都使用占位符，
部署方应替换为自己的邮箱与凭据环境变量名，不要把真实值提交回仓库。

## 部署步骤（Linux / systemd）

1. 把本目录整份拷到目标机，例如 `/opt/tntstar/mailwatch`。
2. 填密码：`cp systemd/mailwatch.env.example ../mailwatch.env` 后编辑，权限 600。密码只放环境文件，不进仓库。
3. 运行：`sudo bash install.sh`
4. 验收三条：日志出现 `done: N new`；台账 `messages` 条数大于 0；`systemctl is-active tntstar-mailwatch.timer` 为 active。

## 配置

见 `config.example.json`。要点：

- `password_env` 指向环境变量名，不写明文密码。
- `db` 与 `state` 放在 `/var/lib/tntstar`。
- `match` 是命中关键词，不命中就不入库。
- `digest` 为摘要邮件，收件人默认就是本邮箱，全部留空则不发摘要。

## 已知边界

- 首次运行只回溯最近 50 封，不会把历史全量拉一遍。
- Gmail 账号默认使用占位地址，按需替换并补 `MAILWATCH_PW_SECONDARY`。
- 阿里企业邮若开了「禁止第三方客户端」，IMAP 登录会失败，需在邮箱后台放行。
