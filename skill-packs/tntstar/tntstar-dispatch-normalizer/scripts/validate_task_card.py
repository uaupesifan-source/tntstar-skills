#!/usr/bin/env python3
"""Validate a TNTSTAR normalized task card without external dependencies."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path


REQUIRED = {
    "task_id": str,
    "raw_input": str,
    "normalized_goal": str,
    "requested_by": str,
    "authority_source": str,
    "owner": str,
    "executor": str,
    "mailbox": str,
    "deliverable": str,
    "acceptance": str,
    "evidence_path": str,
    "receipt_channel": str,
    "send_mode": str,
    "write_evidence": dict,
    "failure_reproduction": str,
    "risk_level": str,
    "approval_required": bool,
    "max_model_api_attempts": int,
    "skills_required": list,
    "skill_discovery": dict,
    "duplicate_guard": dict,
}


def validate(card: object) -> list[str]:
    errors: list[str] = []
    if not isinstance(card, dict):
        return ["root_must_be_object"]

    for key, expected in REQUIRED.items():
        if key not in card:
            errors.append(f"missing:{key}")
            continue
        if not isinstance(card[key], expected):
            errors.append(f"wrong_type:{key}:expected_{expected.__name__}")
        elif expected is str and not str(card[key]).strip():
            errors.append(f"empty:{key}")

    attempts = card.get("max_model_api_attempts")
    if isinstance(attempts, int) and not 0 <= attempts <= 3:
        errors.append("max_model_api_attempts_must_be_0_to_3")

    risk = card.get("risk_level")
    if isinstance(risk, str) and risk not in {"L1", "L2", "L3"}:
        errors.append("risk_level_must_be_L1_L2_or_L3")

    receipt_channel = card.get("receipt_channel")
    if isinstance(receipt_channel, str) and receipt_channel not in {
        "email",
        "gmail_draft",
        "tunnel",
        "github_comment",
        "manual",
    }:
        errors.append("unsupported_receipt_channel")

    send_mode = card.get("send_mode")
    if isinstance(send_mode, str) and send_mode not in {"direct", "relay", "trigger"}:
        errors.append("send_mode_must_be_direct_relay_or_trigger")
    if send_mode == "trigger" and not card.get("triggered_by"):
        errors.append("triggered_by_required_for_trigger_mode")

    write_evidence = card.get("write_evidence")
    if isinstance(write_evidence, dict):
        kind = write_evidence.get("kind")
        value = write_evidence.get("value")
        if kind not in {"none", "message_id", "commit_sha", "path_and_sha256"}:
            errors.append("unsupported_write_evidence_kind")
        if kind != "none" and not value:
            errors.append("write_evidence_value_required")

    duplicate = card.get("duplicate_guard")
    if isinstance(duplicate, dict):
        for key in ("already_done", "dedupe_key", "double_send"):
            if key not in duplicate:
                errors.append(f"missing:duplicate_guard.{key}")
        if duplicate.get("double_send") is True:
            errors.append("double_send_must_be_false")

    discovery = card.get("skill_discovery")
    if isinstance(discovery, dict):
        for key in ("local_checked", "repo_checked", "repo", "repo_commit", "no_matching_skill"):
            if key not in discovery:
                errors.append(f"missing:skill_discovery.{key}")

    skills = card.get("skills_required")
    if isinstance(skills, list):
        for index, skill in enumerate(skills):
            if not isinstance(skill, dict):
                errors.append(f"wrong_type:skills_required[{index}]")
                continue
            for key in ("name", "source", "commit_or_sha256", "reason"):
                if not skill.get(key):
                    errors.append(f"missing:skills_required[{index}].{key}")

    task_id = card.get("task_id")
    if isinstance(task_id, str) and not re.fullmatch(
        r"TNTSTAR-[A-Za-z0-9._-]+", task_id
    ):
        errors.append("invalid_task_id_format")

    return errors


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: validate_task_card.py <card.json>", file=sys.stderr)
        return 2
    path = Path(sys.argv[1])
    try:
        card = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}))
        return 2

    errors = validate(card)
    print(json.dumps({"ok": not errors, "errors": errors}, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
