# 宿主候选代码

本目录是手机控制台的公开脱敏副本，并已接入 V2.4 RC1 只读面板。

注意：
- 实际值、内网地址和本机用户路径已脱敏，不用于直接生产启动。
- 本地复验需 Flask（`flask` 已安装的 Python 3.12）：
  ```powershell
  $env:COORD_TOKEN="local-test-token"
  python project-master.py --host 127.0.0.1 --port 5102
  ```
  然后打开 `http://127.0.0.1:5102/phone?token=local-test-token`。
- 真实生产融合必须先完成 `docs/INTEGRATION-REPORT.md` 中的复审门槛。
