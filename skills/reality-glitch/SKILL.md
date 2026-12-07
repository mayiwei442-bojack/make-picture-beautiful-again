---
name: reality-glitch
description: Turn a selected source photo into a source-color-preserving surreal pop collage with one grounded anomaly. Run only when the user explicitly chooses reality-glitch.
---

# Reality Glitch · 现实错位

Follow `references/host-workflow.md` from a standalone installation or `docs/skill-host-workflow.md` in the project checkout. When invoked with a photo, carry out the whole workflow.

- Use the [art direction](references/art-direction.md) to record observed subject and color anchors. Plan one `collage` panel with a single source-derived anomaly, broad matte planes and supportive small elements along an arc. Use the [visual index](references/reference-index.json) for optional style examples.
- Generate the panel with the compiled [template](references/generation-prompt.md). Review its protected features, counts, relationships, each source-color anchor and the flat color planes against the [quality rubric](references/quality-rubric.md). The target is 1536×2048. In a retry, focus on the failed region and mark remaining uncertainty.
