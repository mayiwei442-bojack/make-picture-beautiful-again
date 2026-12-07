---
name: spatial-echo
description: Turn a photo into a diptych with the untouched photograph above a sparse spatial drawing of its relationships. Run only when the user explicitly chooses spatial-echo.
---

# Spatial Echo · 空间回响

Follow `references/host-workflow.md` from a standalone installation or `docs/skill-host-workflow.md` in the project checkout. When invoked with a photo, carry out the whole workflow.

- Observe protected subjects, counts, relative positions, depth, axes and occlusion. Plan `source`, `structure` in that order. Use the [art direction](references/art-direction.md) to give each mark family a consistent meaning. Read the [visual index](references/reference-index.json) for optional examples.
- Generate `structure` with the [template](references/generation-prompt.md). Check upper-panel RGB, counts and spatial ordering. Keep strokes that clarify relationships and a generous area of untouched paper. If including an archival caption, stage it with `--caption` and record the source of any displayed date.
