# Public Slice 2026-12-04

## Included

The first public slice includes reusable packages for:

- director and editor delivery gates;
- Tony帆 engineering-video structure;
- TNTSTAR knowledge-video production;
- media capability routing;
- authorized platform-media extraction.

## Deliberately excluded

The following content remains private:

- mailbox administration and internal mail routing;
- team rosters, role prompts, and internal organization charts;
- mail bodies, delivery receipts, and customer evidence;
- operational logs, cost records, credentials, secrets, and machine-specific paths;
- internal research pipelines and deployment inventory.

## Publication gate

Before publishing an update, scan for credentials and personal data, remove macOS
resource forks, verify all referenced files exist, and have a second Agent or reviewer
perform a read-only inspection. A package is not public merely because no API-key
pattern was found.

## Push provenance

- Requested by: `Couser` (Cursor cloud execution role).
- Pushed by: `Windows总工程师` (Windows execution role).
- Reason for proxy push: the Cursor integration had repository read access but its
  write permission returned HTTP 403 (`Resource not accessible by integration`).
- Review: Couser performed read-only publication checks before the branch was created.
- Scope: a dedicated branch based on `7d093ed991362a613deaba173eaa6ff425fdd211`;
  `main` was not changed and no force push was used.
