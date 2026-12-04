#!/usr/bin/env bash
# TNTSTAR MailWatch —— 独立安装脚本（不依赖 git 克隆）
# 用法：在本目录内执行 sudo bash install.sh
# 前置：本目录已有 mailwatch.py、config.example.json、mailwatch.env
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="/opt/tntstar/mailwatch"
DATA="/var/lib/tntstar"
ENV_DST="/etc/tntstar/mailwatch.env"
SERVICE="/etc/systemd/system/tntstar-mailwatch.service"
TIMER="/etc/systemd/system/tntstar-mailwatch.timer"

if [ "$(id -u)" != "0" ]; then echo "需要 root：sudo bash install.sh" >&2; exit 1; fi

for f in mailwatch.py config.example.json; do
  [ -f "$HERE/$f" ] || { echo "缺少 $HERE/$f" >&2; exit 1; }
done

echo "== 1/6 依赖"
command -v python3 >/dev/null || { apt-get update -y && apt-get install -y python3; }
python3 -c 'import imaplib, smtplib, sqlite3' && echo "  python 模块齐全"

echo "== 2/6 落盘"
mkdir -p "$DEST" "$DATA" /etc/tntstar
cp -f "$HERE/mailwatch.py" "$DEST/"
[ -f "$HERE/README.md" ] && cp -f "$HERE/README.md" "$DEST/" || true

if [ ! -f "$DEST/config.json" ]; then
  cp "$HERE/config.example.json" "$DEST/config.json"
  python3 - "$DEST/config.json" "$DATA" <<'PY'
import json, sys
p, data = sys.argv[1], sys.argv[2]
cfg = json.load(open(p))
cfg["db"] = data + "/mailwatch.db"
cfg["state"] = data + "/mailwatch.state.json"
cfg["accounts"] = [a for a in cfg["accounts"] if a["name"] == "primary"]
json.dump(cfg, open(p, "w"), ensure_ascii=False, indent=1)
PY
  echo "  已生成 $DEST/config.json（默认只含 primary 示例账号）"
else
  echo "  已存在 $DEST/config.json，未覆盖"
fi

if [ ! -f "$ENV_DST" ]; then
  if [ -f "$HERE/mailwatch.env" ]; then cp "$HERE/mailwatch.env" "$ENV_DST"; else
    printf 'MAILWATCH_PW_PRIMARY=\n# MAILWATCH_PW_SECONDARY=\n' > "$ENV_DST"; fi
  chmod 600 "$ENV_DST"
  echo "  已生成 $ENV_DST"
fi
chmod 600 "$ENV_DST"
grep -q '^MAILWATCH_PW_PRIMARY=.\+' "$ENV_DST" || { echo "  $ENV_DST 里 MAILWATCH_PW_PRIMARY 仍为空，填好再跑" >&2; exit 1; }

echo "== 3/6 systemd 单元"
cat > "$SERVICE" <<EOF
[Unit]
Description=TNTSTAR mail watcher (IMAP poll, SQLite ledger, digest)
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
EnvironmentFile=$ENV_DST
ExecStart=/usr/bin/python3 $DEST/mailwatch.py --config $DEST/config.json
Nice=10
IOSchedulingClass=idle
TimeoutStartSec=300
EOF

cat > "$TIMER" <<'EOF'
[Unit]
Description=Run TNTSTAR mail watcher every 5 minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
AccuracySec=30s
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now tntstar-mailwatch.timer

echo "== 4/6 跑一次"
systemctl start tntstar-mailwatch.service || true
journalctl -u tntstar-mailwatch.service -n 20 --no-pager

echo "== 5/6 台账"
python3 - "$DATA/mailwatch.db" <<'PY'
import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
print("  messages=%d runs=%d" % (
    db.execute("select count(*) from messages").fetchone()[0],
    db.execute("select count(*) from runs").fetchone()[0]))
PY

echo "== 6/6 状态"
systemctl is-enabled tntstar-mailwatch.timer || true
systemctl list-timers tntstar-mailwatch.timer --no-pager | head -3 || true
echo
echo "验收：日志出现 done: N new；台账 messages 大于 0；timer 为 active。"
