---
name: tntstar-media-suite
description: TNTSTAR local media/web skill bundle. Use when routing work between token compression, anti-generic web design, browser automation, GSAP motion, or viral-video analysis/reproduction. The bundle indexes five installed capability groups and records the Happy-to-Hypit naming correction.
---

# TNTSTAR Media Suite

Local bundle index for five requested capability groups. These are installed in the
same global Skill root:

```text
<CODEX_SKILL_ROOT>
```

## Route by task

| Need | Use | Installed path |
|---|---|---|
| Shorten model output and reduce filler tokens | `caveman` | `<CODEX_SKILL_ROOT>/caveman` |
| Design a distinctive website without generic AI styling | `taste-skill` (`design-taste-frontend`) | `<CODEX_SKILL_ROOT>/taste-skill` |
| Browser automation, scraping, forms, screenshots | `playwright` | `<CODEX_SKILL_ROOT>/playwright` |
| Web motion and Apple-like interaction design | GSAP official component group | `<CODEX_SKILL_ROOT>/gsap-*` |
| Analyze or reproduce a viral/reference video | `hypit` | `<CODEX_SKILL_ROOT>/hypit` |

## Name correction: “Happy”

No credible Open Agent Skill named `Happy` with the stated “拆解爆款视频” behavior was
found. The closest exact semantic match is `hypit-ai/hypit`, whose official description
is “Clone any viral video with AI agents.”

Treat the chairman’s `Happy` label as an operational alias for `hypit` unless a
different source is explicitly supplied. Do not create a second fake `happy` skill.

## Role routing

### Web lead

- Read `taste-skill` before public-facing page design.
- Use `gsap-core`, `gsap-timeline`, `gsap-scrolltrigger`, `gsap-performance`, and
  `gsap-plugins` as needed.
- Use `playwright` for rendered-page verification, not as the primary design method.

### Shen Gong / technical lead

- Use `caveman` only when the user explicitly asks for compressed output.
- Preserve exact commands, paths, errors, warnings, safety constraints, numbers,
  negations, and approval requirements during compression.
- Use `playwright` for browser evidence and `gsap-*` for implementation/debugging.

### Editing lead / 剪映剪辑师

- Use `hypit` for reference-video analysis and reproduction planning.
- Use `playwright` to collect authorized public references and evidence.
- Use `taste-skill` for visual direction; do not let it override director or editing
  approval gates.

## GSAP component map

- `gsap-core`: tweens, easing, stagger, responsive and reduced-motion basics.
- `gsap-timeline`: sequencing and timeline control.
- `gsap-scrolltrigger`: scroll-linked animation.
- `gsap-plugins`: Flip, Draggable and related plugins.
- `gsap-react`: React integration.
- `gsap-frameworks`: Vue, Svelte, Astro and framework integration.
- `gsap-performance`: performance and animation quality checks.
- `gsap-utils`: mapping, interpolation and utility helpers.

## Licensing and safety

- Caveman repository: Apache-2.0.
- Taste Skill repository: MIT.
- Playwright installed skill: Apache-2.0; NOTICE credits Microsoft
  `playwright-cli`.
- GSAP official skill repository: MIT. The GSAP runtime/library remains subject to
  GreenSock's own license terms; do not infer runtime licensing from the Skill wrapper
  alone.
- Hypit: modified Apache-2.0 with additional conditions. Internal, single-tenant use
  by this organization is permitted. Multi-tenant hosted service or commercial
  redistribution requires authorization from Hypit.AI. Do not remove Hypit branding
  or copyright notices.

Do not send secrets, private customer data, subscription links, proxy credentials or
private production material through third-party services invoked by these skills.

## Installed inventory

See `references/install-manifest.json` for source repositories, revisions, paths and
local SHA-256 values.
