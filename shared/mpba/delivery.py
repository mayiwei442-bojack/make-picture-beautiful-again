from collections.abc import Mapping
from pathlib import Path

from .composition import CropChoice
from .images import FORMATS, SourceManifest, check_source, decode, digest, safe_path, write_once
from .pipeline import validate_plan
from .providers import GeneratedPanel, GenerationRequest
from .schema import ArtPlan, ReviewEvidence, SourceAnalysis, SubjectReview, unique
from .skills import Skill
from .validation import validate_candidate


def finalize(*, job: Path, skill: Skill, manifest: SourceManifest, analysis: SourceAnalysis,
             plan: ArtPlan, panels: Mapping[str, bytes], requests: tuple[GenerationRequest, ...],
             results: tuple[GeneratedPanel, ...], candidate: bytes, subjects: SubjectReview,
             artwork: ReviewEvidence, crop: CropChoice = CropChoice(), fit_host: bool = False,
             caption: str | None = None) -> str:
    source = check_source(job, manifest)
    if analysis.source_hash != manifest.sha256:
        raise ValueError("analysis does not belong to the locked source")
    selected = validate_plan(skill, analysis, plan)
    validation = validate_candidate(skill, source, panels, analysis, candidate, crop, fit_host=fit_host, caption=caption)
    candidate_hash = validation.candidate_hash
    panel_hashes = dict(validation.panel_hashes)
    panel_ids = set(skill.generated)
    if unique([result.panel_id for result in results], "generation results") != panel_ids:
        raise ValueError("generation records do not cover all panels")
    if unique([request.panel_id for request in requests], "generation requests") != panel_ids:
        raise ValueError("generation requests do not cover all panels")
    by_panel = {request.panel_id: request for request in requests}
    plan_hash = digest(plan.model_dump_json().encode("utf-8"))
    content_path = safe_path(job, "source", f"original.{FORMATS[manifest.format]}")
    for result in results:
        request = by_panel[result.panel_id]
        _, actual = decode(panels[result.panel_id])
        if (not request.assets or request.assets[0].role != "content_source" or
                request.assets[0].sha256 != manifest.sha256 or request.assets[0].path.resolve() != content_path or
                request.job_id != job.name or
                (request.skill_id, request.skill_version, request.plan_hash) != (skill.id, skill.version, plan_hash) or
                digest(request.prompt.encode("utf-8")) != request.prompt_hash or
                result.provenance == "fixture" or result.provider == "fixture" or
                result.source_hash != manifest.sha256 or result.output_hash != panel_hashes[result.panel_id] or
                result.size != actual.size or (not fit_host and request.size != actual.size) or
                (result.provider, result.model_id, result.prompt_hash, result.attempt, result.model_seed_requested) !=
                (request.provider, request.model_id, request.prompt_hash, request.attempt, request.model_seed)):
            raise ValueError("missing or inconsistent real generation provenance")

    for review in (subjects, artwork):
        hashed_ids = unique([key for key, _ in review.panel_hashes], "reviewed panel hashes")
        if (review.verdict != "pass" or review.candidate_hash != candidate_hash or
                review.source_hash != manifest.sha256 or hashed_ids != panel_ids or
                dict(review.panel_hashes) != panel_hashes):
            raise ValueError("current candidate requires passing source-bound visual reviews")
    mappings = {(panel.id, mapping.subject_id): mapping.representation
                for panel in selected.panels if panel.id in panel_ids for mapping in panel.subject_mapping}
    checked = unique([(item.panel_id, item.subject_id) for item in subjects.checks], "subject reviews")
    if checked != mappings.keys() or any(
        (item.verdict, item.identity, item.quantity_and_relationships) != ("pass", "pass", "pass") or
        item.representation != mappings[item.panel_id, item.subject_id]
        for item in subjects.checks
    ):
        raise ValueError("every protected subject requires a passing identity and relation check in every generated panel")
    if skill.preserve_source_colors:
        anchors = {subject.id: {anchor.id for anchor in subject.color_anchors}
                   for subject in analysis.subject_inventory}
        for item in subjects.checks:
            reviewed = unique([check.anchor_id for check in item.color_checks], "reviewed color anchors")
            if reviewed != anchors[item.subject_id] or any(check.verdict != "pass" for check in item.color_checks):
                raise ValueError(f"all source color anchors must pass for {item.panel_id}/{item.subject_id}")
    if unique([key for key, _ in subjects.panel_integrity], "panel integrity") != panel_ids or any(
        verdict != "pass" for _, verdict in subjects.panel_integrity
    ):
        raise ValueError("every generated panel requires a passing check for unexpected subjects and relation changes")
    allowed = {(panel.id, omission.subject_id)
               for panel in selected.panels for omission in panel.omission_plan}
    unique([(panel, item.subject_id) for panel, item in subjects.omissions], "reviewed omissions")
    if any((panel, item.subject_id) not in allowed for panel, item in subjects.omissions):
        raise ValueError("visual review reports an unapproved omission")
    check_source(job, manifest)
    write_once(safe_path(job, "final.png"), candidate)
    return candidate_hash
