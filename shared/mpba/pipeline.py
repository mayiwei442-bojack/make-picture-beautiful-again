from hashlib import sha256

from .providers import Asset, GenerationRequest, ImageCapabilities, model_seed
from .schema import ArtPlan, Candidate, ReferenceEntry, ReferenceSet, Size, SourceAnalysis, StyleReference, unique
from .seed import derive_creative, select_id
from .skills import Skill


def _candidate_id(skill: Skill, seed: int, candidates: tuple[Candidate, ...]) -> str:
    derived = derive_creative(seed, skill.id, skill.version, "all", "art-direction")
    return select_id([candidate.id for candidate in candidates], derived)


def plan_art(skill: Skill, analysis: SourceAnalysis, candidates: tuple[Candidate, ...], seed: int) -> ArtPlan:
    selected_id = _candidate_id(skill, seed, candidates)
    chosen = next(candidate for candidate in candidates if candidate.id == selected_id)
    plan = ArtPlan(skill_id=skill.id, skill_version=skill.version, source_hash=analysis.source_hash,
                   protected_subject_ids=analysis.protected_subject_ids, creative_seed=seed,
                   candidates=candidates, selected_id=selected_id, selected_reason=chosen.reason)
    validate_plan(skill, analysis, plan)
    return plan


def validate_plan(skill: Skill, analysis: SourceAnalysis, plan: ArtPlan) -> Candidate:
    if (plan.skill_id, plan.skill_version, plan.source_hash) != (skill.id, skill.version, analysis.source_hash):
        raise ValueError("plan belongs to a different Skill or source")
    if plan.selected_id != _candidate_id(skill, plan.creative_seed, plan.candidates):
        raise ValueError("selection does not match saved candidate IDs and Creative Seed")
    protected = set(analysis.protected_subject_ids)
    if unique(plan.protected_subject_ids, "plan subjects") != protected:
        raise ValueError("plan changed protected subjects")
    if skill.preserve_source_colors and any(
        not subject.color_anchors for subject in analysis.subject_inventory if subject.id in protected
    ):
        raise ValueError("each protected subject requires observed source color anchors")
    observations = {fact.id for fact in analysis.facts if fact.kind == "observation"}
    omittable = {subject.id for subject in analysis.subject_inventory if subject.importance in {"secondary", "omittable"}}
    for candidate in plan.candidates:
        if tuple(panel.id for panel in candidate.panels) != skill.panels:
            raise ValueError("candidate must specify every configured panel in order")
        for panel in candidate.panels:
            if not unique(panel.evidence_ids, "panel evidence") <= observations:
                raise ValueError("unknown or non-observed panel evidence")
            if unique([item.subject_id for item in panel.subject_mapping], "panel subjects") != protected:
                raise ValueError("panel mapping must cover each protected subject")
            if not unique([item.subject_id for item in panel.omission_plan], "omissions") <= omittable:
                raise ValueError("omission must only reference confirmed secondary or omittable subjects")
            if panel.id == "source" and (panel.omission_plan or any(
                item.representation != "preserved" for item in panel.subject_mapping
            )):
                raise ValueError("source panel requires preserved subjects")
    selected = next(candidate for candidate in plan.candidates if candidate.id == plan.selected_id)
    if plan.selected_reason != selected.reason:
        raise ValueError("selection reason differs from saved candidate")
    return selected


def select_references(skill: Skill, analysis: SourceAnalysis, tags: tuple[str, ...],
                      entries: tuple[ReferenceEntry, ...]) -> ReferenceSet:
    unique([entry.id for entry in entries], "reference index IDs")
    unique([entry.sha256 for entry in entries], "reference index hashes")
    if any(entry.skill_id != skill.id for entry in entries):
        raise ValueError("reference index contains a different Skill")
    target = set(tags)
    available = [(len(target.intersection(entry.tags)), entry) for entry in entries
                 if entry.sha256 != analysis.source_hash]
    ranked = sorted(available, key=lambda row: (-row[0], row[1].id))
    styles = tuple(StyleReference(id=entry.id, sha256=entry.sha256)
                   for score, entry in ranked[:3] if score > 0)
    return ReferenceSet(skill_id=skill.id, source_hash=analysis.source_hash, styles=styles)


def prepare_request(*, job_id: str, skill: Skill, analysis: SourceAnalysis, plan: ArtPlan,
                    references: ReferenceSet, content: Asset, style_assets: tuple[Asset, ...],
                    panel_id: str, size: Size, template: str, capabilities: ImageCapabilities,
                    template_version: str | None = None, master_model_seed: int | None = None,
                    attempt: int = 0) -> GenerationRequest:
    candidate = validate_plan(skill, analysis, plan)
    if panel_id not in skill.generated or not template.strip():
        raise ValueError("a generated panel and its template are required")
    if references.skill_id != skill.id or references.source_hash != analysis.source_hash:
        raise ValueError("reference set belongs to a different Skill or source")
    if content.role != "content_source" or content.sha256 != analysis.source_hash:
        raise ValueError("generation requires the locked content source")
    if tuple((a.id, a.sha256, a.role) for a in style_assets) != tuple(
        (r.id, r.sha256, r.role) for r in references.styles
    ):
        raise ValueError("style assets differ from the selected reference set")
    if capabilities.availability != "ready" or not (
        capabilities.supports_image_edit or capabilities.supports_reference_images
    ) or capabilities.max_input_images == 0:
        raise ValueError("selected model cannot condition generation on the source photo")
    if capabilities.supported_sizes is not None and size not in capabilities.supported_sizes:
        raise ValueError("selected model does not support the requested generation size")
    allowed_styles = 3 if capabilities.max_input_images is None else min(3, capabilities.max_input_images - 1)
    selected = style_assets[:allowed_styles] if capabilities.supports_reference_images else ()
    assets = (content, *selected)
    panel = next(item for item in candidate.panels if item.id == panel_id)
    observations = {fact.id: fact.text for fact in analysis.facts}
    subjects = {subject.id: subject for subject in analysis.subject_inventory}
    lines = [
        f"{skill.name} / {panel_id} / {size[0]} × {size[1]}",
        f"CONTENT SOURCE: {content.id} ({content.sha256})",
        *(f"STYLE REFERENCE ONLY: {asset.id} ({asset.sha256})" for asset in selected),
        "Style references inform expression only. Use the locked source for all scene content.",
        "Never replace, add or remove a protected subject. Never invent occluded identity details.",
        template.strip(),
        f"Direction: {panel.direction}\nLayout: {panel.layout}\nColor: {panel.color}",
        *(f"Observation {key}: {observations[key]}" for key in panel.evidence_ids),
    ]
    for item in panel.subject_mapping:
        subject = subjects[item.subject_id]
        lines.extend((
            f"Protect {subject.id} ({subject.category}, quantity {subject.quantity}): {', '.join(subject.anchors)}",
            f"Represent as {item.representation}: {', '.join(item.anchors)}",
            f"Allowed: {'; '.join(subject.allowed_changes)}. Forbidden: {'; '.join(subject.forbidden_changes)}.",
        ))
        if skill.preserve_source_colors:
            for anchor in subject.color_anchors:
                rule = ("preserve hue and visible chroma" if anchor.kind == "chromatic"
                        else "keep the photographed neutral and its natural lighting; do not tint")
                lines.append(f"Source color {subject.id}/{anchor.id} [{anchor.evidence_id}]: "
                             f"{anchor.region} — {anchor.appearance}; {rule}.")
    lines.extend(f"Preserve relation {', '.join(item.subject_ids)}: {item.description}"
                 for item in analysis.relationships if set(item.subject_ids) <= set(plan.protected_subject_ids))
    lines.extend(f"May omit {item.subject_id}: {item.reason}" for item in panel.omission_plan)
    lines.extend(panel.constraints)
    prompt = "\n".join(lines)
    prompt_hash = sha256(prompt.encode("utf-8")).hexdigest()
    seed = model_seed(capabilities, master_model_seed, skill.id, skill.version, panel_id, attempt)
    plan_hash = sha256(plan.model_dump_json().encode("utf-8")).hexdigest()
    request = GenerationRequest(job_id=job_id, skill_id=skill.id, skill_version=skill.version, plan_hash=plan_hash,
                                panel_id=panel_id, provider=capabilities.provider,
                                model_id=capabilities.model_id, endpoint=capabilities.endpoint,
                                prompt=prompt, prompt_hash=prompt_hash, assets=assets, size=size,
                                template_version=template_version or skill.version,
                                attempt=attempt, idempotency_key="0" * 64, **seed.request_fields())
    canonical = request.model_dump_json(exclude={"idempotency_key", "assets"}, exclude_none=True)
    return request.model_copy(update={"idempotency_key": sha256(canonical.encode("utf-8")).hexdigest()})
