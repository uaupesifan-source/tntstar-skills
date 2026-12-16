"""V2.4 RC1 宿主适配器（公开脱敏候选）。

边界：
- 只读取随包提供的隔离合成快照 demo-snapshot.json；
- 不读取真实项目状态、消息库、SQLite、凭据或环境变量；
- 双保险过滤字段，确保前端 panel 只收到合同允许的字段；
- 真实生产映射必须在 W00/R5 契约评审后另行实现，不能伪装成 RC1 测试模式。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

ALLOWED_ASSETS: Dict[str, str] = {
    "v24-panel.mjs": "text/javascript; charset=utf-8",
    "v24-phone-integration.mjs": "text/javascript; charset=utf-8",
}

ALLOWED_ROLE_IDS = {
    "HQ", "MAIN-GROK", "TONY-01", "MAC-01", "WIN-01", "CURSOR",
    "MUSE", "XIAODOU", "DFY-17", "DFY-14", "HQ-DOT", "COE",
}
ALLOWED_ROLE_STATUS = {
    "NOT_CONNECTED", "TEST_ONLINE", "STALE", "ONLINE", "OFFLINE", "UNKNOWN",
}
ALLOWED_TASK_STATUS = {
    "WAITING_REVIEW", "APPROVED", "RUNNING", "RESULT_READY", "BLOCKED",
    "VERIFIED", "DONE", "RECEIVED", "CLAIMED", "STARTED",
    "ARTIFACT_VERIFIED", "NO_REPORT",
}


def _is_count(value: Any) -> bool:
    return type(value) is int and value >= 0


def load_demo_snapshot(path: Path) -> Dict[str, Any]:
    """读取并校验隔离合成快照；文件不存在或损坏时抛异常。"""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("snapshot must be an object")
    if raw.get("mode") != "ISOLATED_TEST_ONLY":
        raise ValueError("snapshot must be ISOLATED_TEST_ONLY")
    if raw.get("approval_entry") != "MAIN-GROK":
        raise ValueError("approval_entry must be MAIN-GROK")
    return raw


def project_snapshot(raw: Dict[str, Any]) -> Dict[str, Any]:
    """只输出 v24-panel 合同需要的字段，避免任何额外字段外泄。"""
    if not isinstance(raw, dict):
        raise ValueError("snapshot must be an object")
    if raw.get("mode") != "ISOLATED_TEST_ONLY" or raw.get("approval_entry") != "MAIN-GROK":
        raise ValueError("invalid RC1 isolation marker")

    parent_task = raw.get("parent_task")
    if not isinstance(parent_task, str) or not parent_task or len(parent_task) > 120:
        raise ValueError("invalid parent_task")

    roles_in = raw.get("roles")
    tasks_in = raw.get("tasks")
    meetings_in = raw.get("meetings")
    policy_in = raw.get("policy")
    if not all(isinstance(x, list) for x in (roles_in, tasks_in, meetings_in)):
        raise ValueError("invalid rows")
    if not isinstance(policy_in, dict):
        raise ValueError("invalid policy")

    seen_roles = set()
    roles = []
    for item in roles_in:
        if not isinstance(item, dict):
            raise ValueError("invalid role row")
        rid = item.get("id")
        status = item.get("status")
        if rid not in ALLOWED_ROLE_IDS or rid in seen_roles or status not in ALLOWED_ROLE_STATUS:
            raise ValueError("invalid role")
        seen_roles.add(rid)
        roles.append({"id": rid, "status": status})

    seen_tasks = set()
    tasks = []
    for item in tasks_in:
        if not isinstance(item, dict):
            raise ValueError("invalid task row")
        tid = item.get("id")
        owner = item.get("owner")
        status = item.get("status")
        version = item.get("version")
        if (not isinstance(tid, str) or not tid or len(tid) > 120 or tid in seen_tasks
                or owner not in ALLOWED_ROLE_IDS or status not in ALLOWED_TASK_STATUS
                or not _is_count(version)):
            raise ValueError("invalid task")
        seen_tasks.add(tid)
        tasks.append({"id": tid, "owner": owner, "status": status, "version": version})

    spent = policy_in.get("spent")
    reserved = policy_in.get("reserved")
    failures = policy_in.get("failures")
    stopped = policy_in.get("stopped")
    if not all(_is_count(v) for v in (spent, reserved, failures)):
        raise ValueError("invalid policy counters")
    if stopped not in (0, 1) or spent + reserved > 2000:
        raise ValueError("invalid policy state")

    return {
        "mode": "ISOLATED_TEST_ONLY",
        "approval_entry": "MAIN-GROK",
        "parent_task": parent_task,
        "roles": roles,
        "tasks": tasks,
        "meetings": [{"id": i + 1} for i in range(min(len(meetings_in), 100))],
        "policy": {
            "spent": spent,
            "reserved": reserved,
            "failures": failures,
            "stopped": stopped,
        },
    }
