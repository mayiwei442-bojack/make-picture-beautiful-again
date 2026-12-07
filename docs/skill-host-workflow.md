# Invoke one MPBA Skill in Codex

Run this workflow when the user explicitly selects the accompanying Skill and supplies a source photo. Carry out the terminal and image-tool steps for the user. Ask for missing source material or approval of an actual crop when necessary.

## Launcher and preparation

Use the absolute directory containing the selected `SKILL.md` as `SKILL_DIR`. In a standalone installation, use `uv run --locked --no-dev --project "SKILL_DIR" python "SKILL_DIR/mpba_cli.py"` as the launcher. In the project checkout, use `uv run --locked python scripts/mpba_cli.py` from the repository root. Keep `--workspace PATH` before the command when setting a custom local job directory.

1. Run `init --source PATH`. Add `--skill SKILL_ID` in the repository launcher. Read the job ID and source hash reported by the command. Inspect the locked original in the job's `source/` directory.
2. Write actual observations and protected-subject mappings into an analysis file and a candidate-list file in the job. Match `SourceAnalysis` and `Candidate` in `shared/mpba/schema.py` below the CLI root. Each candidate includes all panels in the specified order. Encode source panels with `preserved` mappings and no omissions.
3. Run `prepare-host --job JOB --analysis ANALYSIS.json --candidates CANDIDATES.json`. Add `--seed` when the user supplies a Creative Seed. An explicit `--style-reference PATH` may point to a compatible and available style image. In standalone installations the catalog describes optional visual references. An empty visual library still permits source-conditioned generation with the bundled text templates. Each new request is saved under `prompts/<panel>-0.json`.

## Generate and assemble

Open each JSON request, verify its source and optional reference file against the recorded SHA-256, then call Codex imagegen with the exact request `prompt` and images in `assets` order. The first image is always the actual source, and the optional image provides style only. Use one call per generated panel. The output size is a target. Save real tool responses and identifiers in the local job. If the host cannot generate an image, report that and leave the requests ready to continue.

Create a JSON array of actual generation receipts. Each object has `panel_id`, a local output `path` absolute or relative to the receipt file, the actual `request_id` or saved tool-output ID, and `provenance: "codex-host"`. Set `attempt` when using a retry request compiled with `compile-host --job JOB --panel ID --attempt N`. Keep the receipts from artwork panels that already passed review. Fixture images are for testing and cannot pass publication.

Run `stage-host --job JOB --receipts RECEIPTS.json`. Set `--caption "TITLE"` for a Poetic Frame title or a Spatial Echo archival line. For a real crop, use `--focus X Y --crop-approval "APPROVAL"` only once the user approves the crop. For an unapproved or unsuitable wide crop, `--source-matte` renders a full-source preview in Memory Spectrum or Visual Odyssey. The engine can fit an artwork to its output size when its proportions match or differ only by model pixel rounding. Other ratios require a new panel. Keep the raw generated files for auditing.

## Review and deliver

Open the locked source and staged candidate. Independently compare every protected subject in each generated panel, checking identity, counts, relationships and any authorized omissions. In Reality Glitch review each source-color anchor. Review the Skill's visual requirements and source panel separately. Record the findings using `SubjectReview` and `ReviewEvidence` in `shared/mpba/schema.py`. Both files take the exact `candidate_hash` and `panel_hashes` from the staged `validation.json` and the `source_hash` from the locked source. Add the observed evidence and the actual reviewer. Record unresolved decisions as `uncertain` or `fail`; never invent a reviewer, result or provenance.

When both reviews pass and the output is eligible for release, run `publish-host --job JOB --candidate HOST_ID --subjects SUBJECTS.json --artwork ARTWORK.json`, using the directory name `host-...` returned by staging. Read the resulting `final.png`. A matte, failed review, missing provenance or changed bytes leave the generated candidate as a preview.
