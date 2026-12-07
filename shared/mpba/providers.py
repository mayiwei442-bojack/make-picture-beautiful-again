from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, Protocol, Self

from pydantic import Field, model_validator

from .schema import Id, Note, Positive, Record, ReviewEvidence, Sha256, Size, SourceAnalysis, SubjectReview, UInt32, Version
from .seed import derive_model


class SeedRange(Record):
    minimum: int
    maximum: int
    step: Positive = 1

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.minimum > self.maximum:
            raise ValueError("reversed model seed range")
        return self


class ImageCapabilities(Record):
    provider: Id
    model_id: Note
    endpoint: Note
    model_version: Note | None = None
    availability: Literal["ready", "unconfigured", "unsupported"]
    seed: Literal["supported", "unsupported", "unknown"]
    seed_range: SeedRange | None = None
    seed_evidence: Note | None = None
    max_input_images: Annotated[int, Field(strict=True, ge=0)] | None
    supports_reference_images: bool
    supports_image_edit: bool
    supported_sizes: tuple[Size, ...] | None = None

    @model_validator(mode="after")
    def verified_seed(self) -> Self:
        if self.seed == "supported" and (self.seed_range is None or self.seed_evidence is None):
            raise ValueError("supported model seed requires verified range and evidence")
        if self.seed != "supported" and (self.seed_range is not None or self.seed_evidence is not None):
            raise ValueError("unverified model seed cannot declare a range")
        return self


class Asset(Record):
    id: Id
    path: Path
    sha256: Sha256
    role: Literal["content_source", "style_reference"]


class GenerationRequest(Record):
    job_id: Id
    skill_id: Id
    skill_version: Version
    plan_hash: Sha256
    panel_id: Id
    provider: Id
    model_id: Note
    endpoint: Note
    prompt: Annotated[str, Field(min_length=1)]
    prompt_hash: Sha256
    template_version: Version
    assets: tuple[Asset, ...]
    size: Size
    model_seed: int | None = None
    attempt: UInt32
    idempotency_key: Sha256

    @model_validator(mode="after")
    def source_first(self) -> Self:
        if not self.assets or self.assets[0].role != "content_source" or any(
            asset.role != "style_reference" or asset.sha256 == self.assets[0].sha256
            for asset in self.assets[1:]
        ):
            raise ValueError("requests require one leading content source and distinct style-only auxiliaries")
        return self


class GeneratedPanel(Record):
    panel_id: Id
    source_hash: Sha256
    prompt_hash: Sha256
    output_hash: Sha256
    size: Size
    provider: Id
    model_id: Note
    model_version: Note | None = None
    provenance: Literal["fixture", "codex-host", "service"]
    request_id: Note
    model_seed_requested: int | None = None
    model_seed_used: int | None = None
    attempt: UInt32 = 0


@dataclass(frozen=True)
class ImageOutput:
    data: bytes
    record: GeneratedPanel


class ImageProvider(Protocol):
    def capabilities(self) -> ImageCapabilities: ...
    def generate(self, request: GenerationRequest) -> ImageOutput: ...


class VisionProvider(Protocol):
    def analyze(self, source: Asset) -> SourceAnalysis: ...
    def review(self, source: Asset, candidate: Path,
               panels: tuple[Path, ...]) -> tuple[SubjectReview, ReviewEvidence]: ...


class ModelSeed(Record):
    derived: UInt32 | None = None
    requested: int | None = None
    used: int | None = None

    def request_fields(self) -> dict[str, int]:
        return {} if self.requested is None else {"model_seed": self.requested}


def model_seed(capabilities: ImageCapabilities, master: int | None, skill_id: str, version: str,
               panel_id: str, attempt: int = 0) -> ModelSeed:
    if master is None:
        return ModelSeed()
    if capabilities.availability != "ready" or capabilities.seed != "supported":
        raise ValueError("fixed model seed is unavailable")
    bounds = capabilities.seed_range
    assert bounds is not None  # Checked by the capabilities contract.
    derived = derive_model(master, skill_id, version, panel_id, attempt)
    slots = (bounds.maximum - bounds.minimum) // bounds.step + 1
    return ModelSeed(derived=derived, requested=bounds.minimum + derived % slots * bounds.step)
