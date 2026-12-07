from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from mpba.composition import CropChoice, compose, cover_source
from mpba.delivery import finalize
from mpba.images import check_source, decode, digest, lock_source, safe_path
from mpba.pipeline import plan_art, prepare_request, select_references
from mpba.providers import Asset, GeneratedPanel, ImageCapabilities, SeedRange, model_seed
from mpba.schema import (
    Bounds, Candidate, ColorAnchor, ColorCheck, Fact, Omission, PanelPlan, ReferenceEntry, ReferenceSet,
    ReviewEvidence, SourceAnalysis, StyleReference,
    Subject, SubjectCheck, SubjectMapping, SubjectReview,
)
from mpba.seed import creative_seed, derive_creative, derive_model, select_id
from mpba.skills import SKILL_IDS, load_skill
from mpba.validation import validate_candidate

ROOT = Path(__file__).resolve().parents[1]
COLORS = ("red", "green", "blue")


def solid(size, color, mode="RGB", fmt="PNG", **options):
    buffer = BytesIO()
    Image.new(mode, size, color).save(buffer, format=fmt, **options)
    return buffer.getvalue()


def analysis_for(source_hash):
    return SourceAnalysis(
        source_hash=source_hash,
        facts=tuple(Fact(id=key, text=text, kind="observation", confidence=1, source="test data")
                    for key, text in (("person", "Person in a red jacket"), ("wall", "Wall behind person"),
                                      ("light", "Bright edge on the right"))),
        subject_inventory=(
            Subject(id="person", category="person", importance="primary", anchors=("red jacket",), quantity=1,
                    bounds=Bounds(left=0.4, top=0.4, right=0.6, bottom=0.6),
                    forbidden_changes=("replacement",), evidence_ids=("person",)),
        ),
        protected_subject_ids=("person",),
    )


def candidate_for(skill):
    return Candidate(
        id="test-candidate", reason="exercise panel mapping",
        panels=tuple(PanelPlan(id=key, evidence_ids=("person", "wall", "light"),
                               subject_mapping=(SubjectMapping(
                                   subject_id="person", representation="preserved" if key == "source" else "stylized",
                                   anchors=("red jacket",)),),
                               direction="Respect the source", layout="Center the subject", color="red")
                     for key in skill.panels),
    )


def capabilities(**updates):
    defaults = dict(provider="test-tool", model_id="test-model", endpoint="isolated-test", availability="ready",
                    seed="unknown", max_input_images=2, supports_reference_images=True, supports_image_edit=False)
    return ImageCapabilities(**(defaults | updates))


def test_explicit_lookup_loads_only_requested_skill(tmp_path):
    folder = tmp_path / SKILL_IDS[0]
    folder.mkdir()
    filename = folder / "style.json"
    filename.write_bytes((ROOT / "skills" / SKILL_IDS[0] / "style.json").read_bytes())
    (tmp_path / SKILL_IDS[1]).mkdir()
    (tmp_path / SKILL_IDS[1] / "style.json").write_text("invalid")
    assert load_skill(tmp_path, SKILL_IDS[0]).id == SKILL_IDS[0]
    with pytest.raises(ValueError, match="unknown Skill"):
        load_skill(tmp_path, "../spatial-echo")
    assert tuple(load_skill(ROOT / "skills", key).id for key in SKILL_IDS) == SKILL_IDS


@pytest.mark.parametrize("seed, expected", [(0, 3859646464), (4294967295, 2342489885)])
def test_seed_vectors(seed, expected):
    assert creative_seed(seed) == seed
    derived = derive_creative(seed, "poetic-frame", "0.1.0", "abstraction", "layout")
    assert derived == expected
    assert select_id(["z", "a", "m"], derived) == select_id(["m", "a", "z"], derived)
    assert derive_model(seed, "poetic-frame", "0.1.0", "abstraction") != derived


@pytest.mark.parametrize("value", [-1, 2**32, True, "0", 1.0])
def test_invalid_creative_seed(value):
    with pytest.raises(ValueError):
        creative_seed(value)


@pytest.mark.parametrize("support", ["unknown", "unsupported"])
def test_model_seed_keeps_unconfirmed_value_empty(support):
    cap = capabilities(seed=support)
    assert model_seed(cap, None, "poetic-frame", "0.1.0", "abstraction").request_fields() == {}
    with pytest.raises(ValueError, match="unavailable"):
        model_seed(cap, 0, "poetic-frame", "0.1.0", "abstraction")
    confirmed_cap = capabilities(seed="supported", seed_evidence="test capability",
                                 seed_range=SeedRange(minimum=10, maximum=30, step=7))
    resolved = model_seed(confirmed_cap, 0, "poetic-frame", "0.1.0", "abstraction")
    assert resolved.requested in {10, 17, 24} and resolved.used is None


def test_lock_normalizes_exif_and_copies_signature(tmp_path):
    exif = Image.Exif()
    exif[274] = 6
    original = tmp_path / "photo.bin"
    original.write_bytes(solid((12, 8), "blue", fmt="JPEG", exif=exif))
    job = tmp_path / "job"
    job.mkdir()
    manifest = lock_source(job, original)
    assert manifest.format == "JPEG" and manifest.exif_orientation == 6 and manifest.size == (8, 12)
    locked = job / "source/original.jpg"
    assert locked.read_bytes() == original.read_bytes()
    assert check_source(job, manifest).size == (8, 12)
    with pytest.raises(FileExistsError):
        lock_source(job, original)
    locked.write_bytes(solid((12, 8), "red"))
    with pytest.raises(ValueError, match="hash changed"):
        check_source(job, manifest)


def test_image_limits_and_paths(tmp_path):
    with pytest.raises(ValueError, match="unreadable"):
        decode(b"invalid")
    good = solid((4, 4), "white")
    with pytest.raises(ValueError, match="pixel limit"):
        decode(good, max_pixels=15)
    webp = solid((4, 4), "white", fmt="WEBP")
    assert decode(webp)[1].format == "WEBP"
    with pytest.raises(ValueError, match="transparent"):
        decode(solid((4, 4), (255, 0, 0, 120), mode="RGBA"))
    with pytest.raises(ValueError, match="unsafe"):
        safe_path(tmp_path, "..", "private.png")
    source = tmp_path / "source.png"
    source.write_bytes(good)
    with pytest.raises(ValueError, match="bytes"):
        lock_source(tmp_path, source, max_bytes=8)


@pytest.mark.parametrize("skill_id", SKILL_IDS)
def test_all_layouts_preserve_pixels_and_order(skill_id):
    skill = load_skill(ROOT / "skills", skill_id)
    if skill.layout == "fixed-stack":
        skill = skill.model_copy(update={"size": (16, 9) if skill_id == "memory-spectrum" else
                                       (20, 10) if skill_id == "visual-odyssey" else (15, 20)})
    base_size = skill.size or (20, 16)
    source = decode(solid(base_size, "black"))[0]
    panel_size = base_size if skill.size else (40, 40)
    panels = {key: solid(panel_size, color) for key, color in zip(skill.generated, COLORS)}
    source_analysis = analysis_for("0" * 64)
    result, crop = compose(skill, source, panels, source_analysis)
    assert result == compose(skill, source, panels, source_analysis)[0]
    composite = decode(result)[0]
    offset = 0
    for key in skill.panels:
        panel = source if key == "source" else decode(panels[key])[0]
        height = panel.height if key == "source" or skill.size else round(source.width * panel.height / panel.width)
        region = composite.crop((0, offset, source.width, offset + height))
        assert region.tobytes() == panel.resize((source.width, height)).tobytes()
        offset += height
    assert composite.size == (source.width, offset)
    assert bool(crop) == (skill.layout == "fixed-stack" and "source" in skill.panels)
    report = validate_candidate(skill, source, panels, source_analysis, result)
    assert report.candidate_hash == digest(result) and bool(report.source_pixel_hash) == ("source" in skill.panels)
    with pytest.raises(ValueError, match="differs"):
        validate_candidate(skill, source, panels, source_analysis, solid(composite.size, "yellow"))
    if skill.size:
        panels[skill.generated[0]] = solid((18, 7), "blue")
        with pytest.raises(ValueError, match="stretching"):
            compose(skill, source, panels, source_analysis)


def test_crop_requires_approval_and_protected_bounds():
    source = Image.new("RGB", (100, 100))
    analysis = analysis_for("0" * 64)
    with pytest.raises(ValueError, match="approved|approval"):
        cover_source(source, (40, 20), analysis, CropChoice())
    with pytest.raises(ValueError, match="protected"):
        cover_source(source, (40, 20), analysis, CropChoice(focus=(0.5, 0), approval="explicit focus"))
    panel, record = cover_source(source, (40, 20), analysis, CropChoice(approval="test approval"))
    assert panel.size == (40, 20) and record.box == (0, 25, 100, 75)


@pytest.mark.parametrize(("update", "message"), [
    ({"evidence_ids": ("invented",)}, "evidence"),
    ({"subject_mapping": ()}, "mapping"),
    ({"omission_plan": (Omission(subject_id="person", reason="style"),)}, "omission"),
])
def test_invalid_plan_candidate(update, message):
    skill = load_skill(ROOT / "skills", "poetic-frame")
    candidate = candidate_for(skill)
    broken = candidate.model_copy(update={"panels": (candidate.panels[0], candidate.panels[1].model_copy(update=update))})
    with pytest.raises(ValueError, match=message):
        plan_art(skill, analysis_for("0" * 64), (broken,), 0)
    with pytest.raises(ValueError, match="every configured panel"):
        plan_art(skill, analysis_for("0" * 64), (candidate.model_copy(update={"panels": (candidate.panels[1],)}),), 0)


def test_compilation_is_deterministic_and_preserves_content_priority(tmp_path):
    skill = load_skill(ROOT / "skills", "poetic-frame")
    analysis = analysis_for("0" * 64)
    plan = plan_art(skill, analysis, (candidate_for(skill),), 0)
    style = StyleReference(id="motif", sha256="1" * 64)
    args = dict(job_id="job-test", skill=skill, analysis=analysis, plan=plan, panel_id="abstraction",
                references=ReferenceSet(skill_id=skill.id, source_hash=analysis.source_hash, styles=(style,)),
                content=Asset(id="source", sha256=analysis.source_hash, role="content_source", path=tmp_path / "source.png"),
                style_assets=(Asset(id=style.id, sha256=style.sha256, role=style.role, path=tmp_path / "style.png"),),
                size=(100, 100), template="Use a minimal motif.", capabilities=capabilities())
    result = prepare_request(**args)
    assert prepare_request(**args) == result
    assert "CONTENT SOURCE: source" in result.prompt and "STYLE REFERENCE ONLY: motif" in result.prompt
    assert "Protect person" in result.prompt and result.model_seed is None
    limited = prepare_request(**(args | {"capabilities": capabilities(max_input_images=1)}))
    assert len(limited.assets) == 1 and "STYLE REFERENCE ONLY" not in limited.prompt
    with pytest.raises(ValueError, match="condition"):
        prepare_request(**(args | {"capabilities": capabilities(supports_reference_images=False)}))
    with pytest.raises(ValueError, match="different Skill"):
        prepare_request(**(args | {"references": ReferenceSet(skill_id="spatial-echo", source_hash=analysis.source_hash)}))


def test_reference_selection_ranks_by_overlap_then_id():
    skill = load_skill(ROOT / "skills", "poetic-frame")
    analysis = analysis_for("0" * 64)
    entries = tuple(ReferenceEntry(id=key, skill_id=skill.id, sha256=str(index) * 64, tags=tags)
                    for index, (key, tags) in enumerate((
                        ("same-as-source", ("paper", "light")),
                        ("b", ("paper",)), ("a", ("paper",)), ("c", ("paper", "light")), ("none", ("water",)),
                    )))
    result = select_references(skill, analysis, ("paper", "light"), entries)
    assert tuple(item.id for item in result.styles) == ("c", "a", "b")
    assert select_references(skill, analysis, ("paper", "light"), entries[::-1]) == result
    with pytest.raises(ValueError, match="different Skill"):
        select_references(skill, analysis, ("paper",), (entries[0].model_copy(update={"skill_id": "spatial-echo"}),))


def build_delivery_case(tmp_path, skill_id):
    """Exercise verification using fabricated attestations strictly inside the isolated test."""
    size = (12, 16) if skill_id == "reality-glitch" else (16, 9)
    skill = load_skill(ROOT / "skills", skill_id).model_copy(update={"size": size})
    original = tmp_path / "image.png"
    original.write_bytes(solid(size, "black"))
    job = tmp_path / "job-test"
    job.mkdir()
    manifest = lock_source(job, original)
    analysis = analysis_for(manifest.sha256)
    if skill.preserve_source_colors:
        subject, = analysis.subject_inventory
        subject = subject.model_copy(update={"color_anchors": (
            ColorAnchor(id="jacket", region="shirt body", appearance="red", kind="chromatic", evidence_id="person"),
            ColorAnchor(id="cuff", region="cuff", appearance="white", kind="neutral", evidence_id="person"),
        )})
        analysis = SourceAnalysis.model_validate(analysis.model_dump() | {"subject_inventory": (subject,)})
    plan = plan_art(skill, analysis, (candidate_for(skill),), 0)
    panels = {key: solid(size, color) for key, color in zip(skill.generated, COLORS)}
    source = check_source(job, manifest)
    candidate = compose(skill, source, panels, analysis)[0]
    content = Asset(id="source", sha256=manifest.sha256, role="content_source", path=job / "source/original.png")
    requests = tuple(prepare_request(
        job_id=job.name, skill=skill, analysis=analysis, plan=plan,
        references=ReferenceSet(skill_id=skill.id, source_hash=manifest.sha256), content=content, style_assets=(),
        panel_id=key, size=size, template="Test-only plan", capabilities=capabilities(),
    ) for key in skill.generated)
    results = tuple(GeneratedPanel(panel_id=request.panel_id, source_hash=manifest.sha256,
                                   prompt_hash=request.prompt_hash, output_hash=digest(panels[request.panel_id]),
                                   size=size, provider=request.provider, model_id=request.model_id,
                                   provenance="service", request_id=f"synthetic-{request.panel_id}")
                    for request in requests)
    evidence = dict(candidate_hash=digest(candidate), source_hash=manifest.sha256,
                    panel_hashes=tuple((key, digest(image)) for key, image in panels.items()),
                    reviewer="test-only", method="human", evidence="Synthetic attestation for exercising logic", verdict="pass")
    subject_review = SubjectReview(
        **evidence, panel_integrity=tuple((key, "pass") for key in skill.generated),
        checks=tuple(SubjectCheck(panel_id=key, subject_id="person", representation="stylized",
                                  visible_anchors=("red jacket",), identity="pass", quantity_and_relationships="pass",
                                  verdict="pass", reason="test-only") for key in skill.generated),
    )
    return dict(job=job, skill=skill, manifest=manifest, analysis=analysis, plan=plan, panels=panels, requests=requests,
                results=results, candidate=candidate, subjects=subject_review, artwork=ReviewEvidence(**evidence))


@pytest.fixture
def delivery_case(tmp_path):
    return build_delivery_case(tmp_path, "memory-spectrum")


def test_reality_glitch_plan_requires_observed_colors():
    skill = load_skill(ROOT / "skills", "reality-glitch")
    other = load_skill(ROOT / "skills", "poetic-frame")
    analysis = analysis_for("0" * 64)
    with pytest.raises(ValueError, match="observed source color"):
        plan_art(skill, analysis, (candidate_for(skill),), 0)
    assert plan_art(other, analysis, (candidate_for(other),), 0).selected_id == "test-candidate"


@pytest.mark.parametrize("status", ["missing", "fail", "uncertain", "pending", "pass"])
def test_reality_glitch_requires_every_color_to_pass(tmp_path, status):
    args = build_delivery_case(tmp_path, "reality-glitch")
    request, = args["requests"]
    assert "shirt body — red; preserve hue and visible chroma" in request.prompt
    assert "cuff — white; keep the photographed neutral" in request.prompt
    review = args["subjects"]
    subject, = review.checks
    checks = (ColorCheck(anchor_id="cuff", verdict="pass", observed="white"),)
    if status != "missing":
        checks += (ColorCheck(anchor_id="jacket", verdict=status, observed="test observation"),)
    subject = subject.model_copy(update={"color_checks": checks})
    args["subjects"] = review.model_copy(update={"checks": (subject,)})
    if status == "pass":
        assert finalize(**args) == digest(args["candidate"])
    else:
        with pytest.raises(ValueError, match="source color anchors"):
            finalize(**args)
        assert not (args["job"] / "final.png").exists()


def test_finalize_is_atomic_and_does_not_overwrite(delivery_case):
    assert finalize(**delivery_case) == digest(delivery_case["candidate"])
    final = delivery_case["job"] / "final.png"
    assert final.read_bytes() == delivery_case["candidate"]
    with pytest.raises(FileExistsError):
        finalize(**delivery_case)
    assert final.read_bytes() == delivery_case["candidate"]


@pytest.mark.parametrize("defect", ["source", "candidate", "missing-panel", "missing-subject", "pending",
                                    "uncertain", "failed", "fixture", "unexpected-subject"])
def test_fail_closed_when_review_or_inputs_are_incomplete(delivery_case, defect):
    args = delivery_case
    job = args["job"]
    review = args["subjects"]
    if defect == "source":
        (job / "source/original.png").write_bytes(solid((16, 9), "white"))
    elif defect == "candidate":
        args["candidate"] += b"extra"
    elif defect == "missing-panel":
        args["panels"].pop("residue")
    elif defect == "missing-subject":
        args["subjects"] = review.model_copy(update={"checks": review.checks[:1]})
    elif defect == "uncertain" or defect == "failed":
        bad = review.checks[1].model_copy(update={"identity": "uncertain" if defect == "uncertain" else "fail"})
        args["subjects"] = review.model_copy(update={"checks": (review.checks[0], bad)})
    elif defect == "pending":
        args["artwork"] = args["artwork"].model_copy(update={"verdict": "pending"})
    elif defect == "fixture":
        result, other = args["results"]
        args["results"] = (result.model_copy(update={"provenance": "fixture"}), other)
    else:
        args["subjects"] = review.model_copy(update={"panel_integrity": (("sensation", "pass"), ("residue", "fail"))})
    with pytest.raises(ValueError):
        finalize(**args)
    assert not (job / "final.png").exists()
