---
name: poetic-frame
description: Turn a photo into a diptych with the untouched photograph above a spare, poetic abstraction. Run only when the user explicitly chooses poetic-frame.
---

# Poetic Frame · 诗意留影

Follow `references/host-workflow.md` from a standalone installation or `docs/skill-host-workflow.md` in the project checkout. When invoked with a photo, carry out the whole workflow.

- Record at least three visible facts that support the abstraction, plus protected subjects and distinguishing traits. Plan `source`, `abstraction` in that order. Use one visual motif and up to two supporting mark families. Reserve a quiet lower-left space for the caption. The [visual index](references/reference-index.json) and [generation template](references/generation-prompt.md) give style guidance.
- Generate `abstraction` from the compiled request, then stage it with a short 2–5-word English `--caption` based on the source. Check the upper panel against normalized RGB, and identify how at least three observed facts and every protected subject are represented below before publication.
