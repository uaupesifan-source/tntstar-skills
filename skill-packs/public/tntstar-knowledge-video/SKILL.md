---
name: tntstar-knowledge-video
description: Use when producing or revising TNTSTAR / Tony帆 horizontal knowledge videos from an EDL and window-asset handoff, especially 180-second Chinese engineering explainers that must preserve exact product facts and the verified 1920×1080 layout on Windows.
metadata:
  short-description: TNTSTAR 横屏知识视频成片流水线
---

# TNTSTAR Knowledge Video

Produce the verified TNTSTAR horizontal knowledge-video format from a handoff package. Preserve factual claims and the established layout; do not improvise product versions, launch status, customer counts, or partnership claims.

## Inputs

Require:

- A handoff containing `01-脚本与规范/EDL-横屏版.csv`, `01-脚本与规范/口播逐字稿.txt`, and a 180-second silent preview under `06-*`.
- A consented person or digital-human video when a presenter window is wanted.
- Final destination for the MP4.

If the user supplies a final voiceover, use it instead of synthesizing speech. Never clone a voice without explicit authorization.

## Build

Run:

```powershell
& scripts/build_tntstar_video.ps1 `
  -HandoffDir "<handoff-root>" `
  -PersonVideo "<person.mp4>" `
  -OutputFile "<deliverable.mp4>" `
  -WorkDir "<scratch-folder>"
```

Add `-ValidateOnly` to check inputs and dependencies without writing media. The script:

1. Reads the nine narration blocks and creates 48 kHz Chinese male voiceovers.
2. Fits each block into its EDL section without stretching the whole film.
3. Uses the supplied silent preview as the layout master.
4. Crops the clean speaking segment into the 520×598 person window and applies a rounded alpha mask.
5. Mixes a low-level generated tech bed and normalizes the final audio to about -16 LUFS.
6. Verifies duration, streams, file size, and SHA-256.

Do not replace the preview with a fresh layout unless the user requests a redesign.

To preserve a supplied, approved narration track, pass `-VoiceoverFile "<wav-or-mp3>"`. The script will normalize and fit that track instead of synthesizing speech.

## Editorial Rules

- Keep `1920×1080`, 30fps, 180 seconds unless explicitly changed.
- Keep the person window at `(70,272)` and use only the clean presenter portion; never loop reference-image collages into the face window.
- Keep exact facts from the handoff: `0.173.0`, `0.6.0`, `v2026-10-17.74`, 27 tests, HTTP 200, and 0 errors.
- Keep “受控体验·免费反馈阶段” and the distinction that a candidate page is not a public launch.
- Keep subtitles inside the established preview safe area. Do not add a second competing caption layer.
- Prefer hard cuts. Do not add glitch, perspective, rotation, or flashy transitions.

## Quality Gate

Read [references/production-spec.md](references/production-spec.md) before changing timing, crop, audio levels, or Jianying handoff behavior.

Before delivery:

1. Extract and inspect frames near `00:01`, `00:45`, `01:35`, and `02:58`.
2. Confirm the presenter window contains only the office talking-head shot.
3. Confirm duration is 180 seconds and audio mean volume is near `-16 dB` with peak at or below `-1 dB`.
4. Confirm the final MP4 is non-zero, starts with the `moov` atom, and has matching stream metadata.
5. Report the verified output path and SHA-256.

## Jianying Boundary

On the verified Windows host, Jianying 11.6 stores `draft_content.json` in an encrypted envelope. The older plaintext-draft `jy.mjs probe` path cannot read those drafts, and the official agent CLI requires a runtime token injected by Jianying. Do not directly overwrite an open encrypted draft. Deliver the MP4 and, when an editable draft is requested, generate a new plaintext draft plus provenance rather than editing an active project in place.
