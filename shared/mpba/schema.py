from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Id = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,63}$")]
Version = Annotated[str, StringConstraints(pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
UInt32 = Annotated[int, Field(strict=True, ge=0, le=2**32 - 1)]
Positive = Annotated[int, Field(strict=True, gt=0)]
Fraction = Annotated[float, Field(ge=0, le=1)]
Verdict = Literal["pass", "fail", "uncertain", "pending"]
Representation = Literal["preserved", "stylized", "abstracted"]
Size = tuple[Positive, Positive]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, revalidate_instances="always")


class Bounds(Record):
    left: Fraction
    top: Fraction
    right: Fraction
    bottom: Fraction

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.left >= self.right or self.top >= self.bottom:
            raise ValueError("bounds must enclose a non-empty region")
        return self


class Fact(Record):
    id: Id
    text: Note
    kind: Literal["observation", "inference", "unknown"]
    confidence: Fraction
    source: Note
    bounds: Bounds | None = None
    color_role: Note | None = None


class ColorAnchor(Record):
    id: Id
    region: Note
    appearance: Note
    kind: Literal["chromatic", "neutral"]
    evidence_id: Id


class Subject(Record):
    id: Id
    category: Literal["person", "animal", "building", "object"]
    importance: Literal["primary", "important", "secondary", "omittable"]
    anchors: tuple[Note, ...] = Field(min_length=1)
    quantity: Positive
    bounds: Bounds | None = None
    occlusion: Note | None = None
    allowed_changes: tuple[Note, ...] = ()
    forbidden_changes: tuple[Note, ...] = Field(min_length=1)
    evidence_ids: tuple[Id, ...] = Field(min_length=1)
    color_anchors: tuple[ColorAnchor, ...] = ()


class Relationship(Record):
    subject_ids: tuple[Id, ...] = Field(min_length=2)
    description: Note
    evidence_ids: tuple[Id, ...] = Field(min_length=1)


def unique(values, label: str) -> set:
    if len(values) != len(set(values)):
        raise ValueError(f"duplicate {label}")
    return set(values)


class SourceAnalysis(Record):
    source_hash: Sha256
    facts: tuple[Fact, ...] = Field(min_length=3, max_length=8)
    subject_inventory: tuple[Subject, ...]
    protected_subject_ids: tuple[Id, ...]
    relationships: tuple[Relationship, ...] = ()

    @model_validator(mode="after")
    def validate_references(self) -> Self:
        observations = {fact.id for fact in self.facts if fact.kind == "observation"}
        unique([fact.id for fact in self.facts], "facts")
        subjects = unique([subject.id for subject in self.subject_inventory], "subjects")
        protected = {item.id for item in self.subject_inventory if item.importance in {"primary", "important"}}
        if unique(self.protected_subject_ids, "protected subjects") != protected:
            raise ValueError("protected IDs must cover all primary and important subjects exactly")
        for item in (*self.subject_inventory, *self.relationships):
            if not unique(item.evidence_ids, "evidence IDs") <= observations:
                raise ValueError("subject and relationship evidence must reference observed facts")
        for subject in self.subject_inventory:
            unique([anchor.id for anchor in subject.color_anchors], "subject color anchors")
            if any(anchor.evidence_id not in subject.evidence_ids for anchor in subject.color_anchors):
                raise ValueError("color anchors must reference an observed fact for the same subject")
        for relation in self.relationships:
            if not unique(relation.subject_ids, "relationship subjects") <= subjects:
                raise ValueError("unknown relationship subject")
        return self


class SubjectMapping(Record):
    subject_id: Id
    representation: Representation
    anchors: tuple[Note, ...] = Field(min_length=1)


class Omission(Record):
    subject_id: Id
    reason: Note


class PanelPlan(Record):
    id: Id
    evidence_ids: tuple[Id, ...] = Field(min_length=1)
    subject_mapping: tuple[SubjectMapping, ...]
    omission_plan: tuple[Omission, ...] = ()
    direction: Note
    layout: Note
    color: Note
    constraints: tuple[Note, ...] = ()


class Candidate(Record):
    id: Id
    reason: Note
    panels: tuple[PanelPlan, ...] = Field(min_length=1)


class ArtPlan(Record):
    skill_id: Id
    skill_version: Version
    source_hash: Sha256
    protected_subject_ids: tuple[Id, ...]
    creative_seed: UInt32
    algorithm: Literal["mpba-seed-v1"] = "mpba-seed-v1"
    candidates: tuple[Candidate, ...] = Field(min_length=1)
    selected_id: Id
    selected_reason: Note


class StyleReference(Record):
    id: Id
    sha256: Sha256
    role: Literal["style_reference"] = "style_reference"


class ReferenceEntry(StyleReference):
    skill_id: Id
    tags: tuple[Id, ...] = Field(min_length=1)


class ReferenceSet(Record):
    skill_id: Id
    source_hash: Sha256
    styles: tuple[StyleReference, ...] = Field(default=(), max_length=3)

    @model_validator(mode="after")
    def distinct(self) -> Self:
        unique([style.id for style in self.styles], "style IDs")
        digests = unique([style.sha256 for style in self.styles], "style hashes")
        if self.source_hash in digests:
            raise ValueError("content source cannot also be a style reference")
        return self


class ReviewEvidence(Record):
    candidate_hash: Sha256
    source_hash: Sha256
    panel_hashes: tuple[tuple[Id, Sha256], ...]
    reviewer: Note
    method: Literal["human", "vision-model"]
    evidence: Note
    verdict: Verdict


class ColorCheck(Record):
    anchor_id: Id
    verdict: Verdict
    observed: Note


class SubjectCheck(Record):
    panel_id: Id
    subject_id: Id
    representation: Representation
    visible_anchors: tuple[Note, ...] = Field(min_length=1)
    identity: Verdict
    quantity_and_relationships: Verdict
    verdict: Verdict
    reason: Note
    color_checks: tuple[ColorCheck, ...] = ()


class SubjectReview(ReviewEvidence):
    checks: tuple[SubjectCheck, ...]
    panel_integrity: tuple[tuple[Id, Verdict], ...]
    omissions: tuple[tuple[Id, Omission], ...] = ()
