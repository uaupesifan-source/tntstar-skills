# Worker cursor-01 — skill intelligence daily

| Field | Value |
|---|---|
| `worker_id` | `cursor-01/skill-intelligence-daily` |
| `branch` | `cursor/hq-skill-intelligence-v1-b934` |
| `task_id` | `TNTSTAR-SKILL-INTELLIGENCE-WORKER-20261207` |
| `route` | HQ mail → Couser coordinator → Walker (this branch) |

## Scope

- Inventory `skills/` and category directories with provenance headers aligned to `PROVENANCE.md` (DFY-17 / `source_region` / `evidence`).
- Keep `CATALOG.md` in parity with on-disk `.md` entries (19 rows as of 2026-12-07).
- Run the deterministic daily script: `python3 tools/skill_intelligence_daily.py`.

## Out of scope

- No merge to `main` from this worker (auditable PR only).
- No R2 / production deploys.
- No secrets or mailbox roster in the public repo (`INDEX.md` §不进公开仓库).

## Daily run

```bash
cd /path/to/tntstar-skills
python3 tools/skill_intelligence_daily.py
```

Exit `0` → `SKILL_INTELLIGENCE_DAILY PASS`. Exit `1` → fix catalog or署名头 before reporting RESULT_READY.

## Receipt

HQ expects SMTP receipt subject:

`[couser][HQ-CONTINUOUS-IMPROVEMENT-V1][RESULT_READY][YYYYMMDD]`

with PR URL, script exit codes, and mailbox_roster_security acknowledgment.