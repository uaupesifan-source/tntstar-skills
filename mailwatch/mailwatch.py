#!/usr/bin/env python3
"""TNTSTAR mail watcher: poll IMAP mailboxes, keep a SQLite ledger, emit a digest.

Pure standard library. No model calls. Designed to run every 5 minutes from
launchd (macOS) or Task Scheduler (Windows).

Config file (JSON, kept OUTSIDE this repository):
{
  "db": "/path/to/mailwatch.db",
  "state": "/path/to/mailwatch.state.json",
  "accounts": [
    {"name": "primary", "host": "imap.qiye.aliyun.com", "port": 993,
     "user": "primary@example.invalid", "password_env": "MAILWATCH_PW_PRIMARY"},
    {"name": "secondary", "host": "imap.gmail.com", "port": 993,
     "user": "secondary@example.invalid", "password_env": "MAILWATCH_PW_SECONDARY"}
  ],
  "match": ["[EXAMPLE]", "[TASK]"],
  "digest": {
    "smtp_host": "smtp.qiye.aliyun.com",
    "smtp_port": 465,
    "from": "primary@example.invalid",
    "from_password_env": "MAILWATCH_PW_PRIMARY",
    "to": ["primary@example.invalid"],
    "only_when_new": true
  }
}

Usage: python mailwatch.py --config /path/to/config.json
"""
import argparse
import email
import imaplib
import json
import os
import smtplib
import sqlite3
import ssl
import sys
from email.header import decode_header, make_header
from email.mime.text import MIMEText

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
  mailbox TEXT NOT NULL,
  uid INTEGER NOT NULL,
  account TEXT NOT NULL,
  from_addr TEXT,
  subject TEXT,
  msg_date TEXT,
  fetched_at TEXT DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (mailbox, uid)
);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ran_at TEXT DEFAULT CURRENT_TIMESTAMP,
  checked INTEGER,
  new_count INTEGER,
  note TEXT
);
"""


def hdr(msg, name):
    raw = msg.get(name) or ""
    try:
        return str(make_header(decode_header(raw)))
    except Exception:
        return raw


def body_of(msg, limit=4000):
    if msg.is_multipart():
        for p in msg.walk():
            if p.get_content_type() == "text/plain":
                try:
                    return p.get_payload(decode=True).decode(p.get_content_charset() or "utf-8", "replace")[:limit]
                except Exception:
                    return ""
        return ""
    try:
        return msg.get_payload(decode=True).decode(msg.get_content_charset() or "utf-8", "replace")[:limit]
    except Exception:
        return ""


def load_state(path):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return {}


def save_state(path, state):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def secret(spec):
    """Read a password from an env var, or from a file when env is unavailable."""
    env_name = spec.get("password_env") or ""
    pw = os.environ.get(env_name, "") if env_name else ""
    if pw:
        return pw.strip()
    path = spec.get("password_file")
    if path:
        try:
            return open(path, encoding="utf-8").read().strip()
        except OSError:
            return ""
    return ""


def poll(account, last_uid, match_terms, db):
    """Return (newest_uid, list_of_new_rows)."""
    pw = secret(account)
    if not pw:
        raise RuntimeError("missing password for %s (env %s / file %s)" % (
            account.get("name"), account.get("password_env"), account.get("password_file")))
    m = imaplib.IMAP4_SSL(account["host"], int(account.get("port", 993)),
                          ssl_context=ssl.create_default_context())
    m.login(account["user"], pw)
    typ, data = m.select("INBOX", readonly=True)
    if typ != "OK":
        raise RuntimeError("select failed: %r" % (data,))
    typ, data = m.uid("search", None, "ALL")
    uids = [int(x) for x in data[0].split()] if data and data[0] else []
    newest = uids[-1] if uids else 0
    if not last_uid:
        last_uid = max(0, newest - 50)  # first run: only recent history
    todo = [u for u in uids if u > last_uid]

    rows = []
    for uid in todo:
        typ, parts = m.uid("fetch", str(uid).encode(), "(RFC822)")
        if typ != "OK" or not parts or not parts[0]:
            continue
        msg = email.message_from_bytes(parts[0][1])
        frm, subj = hdr(msg, "From"), hdr(msg, "Subject")
        blob = (frm + " " + subj).lower()
        if not any(t.lower() in blob for t in match_terms):
            continue
        row = (account["name"], uid, frm, subj, hdr(msg, "Date"), body_of(msg))
        rows.append(row)
        db.execute(
            "INSERT OR IGNORE INTO messages (account, mailbox, uid, from_addr, subject, msg_date) VALUES (?,?,?,?,?,?)",
            (account["name"], "INBOX", uid, frm, subj, hdr(msg, "Date")),
        )
    db.commit()
    m.logout()
    return newest, rows


def send_digest(cfg, rows):
    d = cfg.get("digest") or {}
    if not rows or not d.get("smtp_host"):
        return False
    pw = secret({"password_env": d.get("from_password_env"), "password_file": d.get("from_password_file")})
    if not pw:
        return False
    lines = []
    for acct, uid, frm, subj, date, body in rows:
        lines.append("### %s | uid %s\n- 时间: %s\n- 发件: %s\n- 主题: %s\n\n%s\n" % (acct, uid, date, frm, subj, body[:1200]))
    text = "本轮新增 %d 封:\n\n" % len(rows) + "\n".join(lines)
    msg = MIMEText(text, "plain", "utf-8")
    msg["From"] = d["from"]
    msg["To"] = ", ".join(d.get("to") or [d["from"]])
    msg["Subject"] = "[MAILWATCH] 新增 %d 封" % len(rows)
    with smtplib.SMTP_SSL(d["smtp_host"], int(d.get("smtp_port", 465)),
                          context=ssl.create_default_context()) as s:
        s.login(d["from"], pw)
        s.send_message(msg)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    args = ap.parse_args()
    cfg = json.load(open(args.config, encoding="utf-8"))
    db = sqlite3.connect(cfg.get("db", "mailwatch.db"))
    db.executescript(SCHEMA)
    state = load_state(cfg["state"])

    total_new, all_rows = 0, []
    for account in cfg["accounts"]:
        name = account["name"]
        try:
            newest, rows = poll(account, state.get(name, 0), cfg.get("match", []), db)
            state[name] = newest
            total_new += len(rows)
            all_rows.extend(rows)
            print("%s: newest uid %s, new %d" % (name, newest, len(rows)))
        except Exception as e:
            print("%s: ERROR %s: %s" % (name, type(e).__name__, e), file=sys.stderr)

    save_state(cfg["state"], state)
    db.execute("INSERT INTO runs (checked, new_count) VALUES (?,?)", (len(cfg["accounts"]), total_new))
    db.commit()

    try:
        if send_digest(cfg, all_rows):
            print("digest sent: %d" % len(all_rows))
    except Exception as e:
        print("digest failed: %s: %s" % (type(e).__name__, e), file=sys.stderr)
    print("done: %d new" % total_new)


if __name__ == "__main__":
    main()
