from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import uuid4

from PIL import Image
from pydantic import TypeAdapter

from .composition import CropChoice, compose
from .delivery import finalize
from .images import SourceManifest, decode, read_limited, safe_path, write_once
from .providers import GeneratedPanel, GenerationRequest
from .schema import ArtPlan, Id, Note, Record, ReviewEvidence, SourceAnalysis, SubjectReview, UInt32, unique
from .skills import Skill
from .validation import validate_candidate


class HostReceipt(Record):
    panel_id: Id
    path: Path
    request_id: Note
    provenance: Literal["codex-host", "fixture"]
    attempt: UInt32 = 0


class HostCandidate(Record):
    crop: CropChoice
    caption: str | None
    source_matte: bool
    requests: tuple[GenerationRequest, ...]
    results: tuple[GeneratedPanel, ...]


def stage_host(job: Path, skill: Skill, source: Image.Image, analysis: SourceAnalysis, receipt_file: Path,
               crop: CropChoice, caption: str | None, source_matte: bool) -> Path:
    if caption is not None and skill.layout != "native-double":
        raise ValueError("only a double-panel Skill may use a caption")
    if source_matte and (skill.layout != "fixed-stack" or "source" not in skill.panels):
        raise ValueError("source matte is available for three- and four-panel previews")
    receipts = TypeAdapter(tuple[HostReceipt, ...]).validate_json(receipt_file.read_bytes())
    if unique([receipt.panel_id for receipt in receipts], "host panels") != set(skill.generated):
        raise ValueError("host receipts must cover every generated panel")

    panels: dict[str, bytes] = {}
    requests = []
    results = []
    for receipt in receipts:
        prompt = safe_path(job, "prompts", f"{receipt.panel_id}-{receipt.attempt}.json")
        request = GenerationRequest.model_validate_json(prompt.read_bytes())
        if (request.job_id, request.panel_id, request.attempt, request.provider) != (
            job.name, receipt.panel_id, receipt.attempt, "codex-host"
        ):
            raise ValueError("host receipt does not match its compiled request")
        image_path = receipt.path if receipt.path.is_absolute() else receipt_file.parent / receipt.path
        data = read_limited(image_path)
        _, actual = decode(data)
        panels[receipt.panel_id] = data
        requests.append(request)
        results.append(GeneratedPanel(
            panel_id=request.panel_id, source_hash=analysis.source_hash, prompt_hash=request.prompt_hash,
            output_hash=actual.sha256, size=actual.size, provider=request.provider, model_id=request.model_id,
            provenance=receipt.provenance, request_id=receipt.request_id, attempt=request.attempt,
            model_seed_requested=request.model_seed,
        ))
    candidate, _ = compose(skill, source, panels, analysis, crop, fit_host=True, source_matte=source_matte, caption=caption)
    report = validate_candidate(skill, source, panels, analysis, candidate, crop,
                                fit_host=True, source_matte=source_matte, caption=caption)
    record = HostCandidate(crop=crop, caption=caption, source_matte=source_matte, requests=requests, results=results)
    destination = safe_path(job, f"host-{uuid4().hex}")
    with TemporaryDirectory(dir=job) as stage_dir:
        stage = Path(stage_dir) / "candidate"
        stage.mkdir()
        for panel_id, data in panels.items():
            write_once(stage / f"{panel_id}.image", data)
        write_once(stage / "candidate.png", candidate)
        write_once(stage / "validation.json", report.model_dump_json(indent=2).encode("utf-8"))
        write_once(stage / "host.json", record.model_dump_json(indent=2).encode("utf-8"))
        stage.rename(destination)
    return destination / "candidate.png"


def publish_host(job: Path, directory: Path, skill: Skill, manifest: SourceManifest, analysis: SourceAnalysis,
                 plan: ArtPlan, subjects_path: Path, artwork_path: Path) -> str:
    record = HostCandidate.model_validate_json(safe_path(directory, "host.json").read_bytes())
    if record.source_matte:
        raise ValueError("a matted source is a preview; approve a protected source crop for publication")
    if skill.id == "poetic-frame" and (record.caption is None or not 2 <= len(record.caption.split()) <= 5):
        raise ValueError("Poetic Frame requires a two- to five-word title before publication")
    return finalize(
        job=job, skill=skill, manifest=manifest, analysis=analysis, plan=plan,
        panels={key: read_limited(safe_path(directory, f"{key}.image")) for key in skill.generated},
        requests=record.requests, results=record.results,
        candidate=safe_path(directory, "candidate.png").read_bytes(),
        subjects=SubjectReview.model_validate_json(subjects_path.read_bytes()),
        artwork=ReviewEvidence.model_validate_json(artwork_path.read_bytes()),
        crop=record.crop, fit_host=True, caption=record.caption,
    )
