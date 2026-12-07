import json
import os
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image

from mpba.skills import SKILL_IDS, load_skill
from scripts.build_skills import build, build_skill
from scripts.install_skill import install

ROOT = Path(__file__).resolve().parents[1]


def test_installer_rejects_windows_special_paths(tmp_path):
    artifact = tmp_path / "invalid.zip"
    with ZipFile(artifact, "w") as archive:
        archive.writestr("poetic-frame/style.json:stream", "{}")
    with pytest.raises(ValueError, match="invalid archive member"):
        install(artifact, tmp_path / "skills")


def invoke(cwd, launcher, *args):
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    return subprocess.run([sys.executable, str(launcher), *args], cwd=cwd, env=environment,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)


@pytest.mark.parametrize("skill_id", SKILL_IDS)
def test_p0_package_runs_without_monorepo(skill_id, tmp_path):
    artifact = build(ROOT, skill_id, tmp_path / "archives")
    isolated = tmp_path / "isolated"
    with ZipFile(artifact) as archive:
        assert [name for name in archive.namelist() if name.endswith("/style.json")] == [f"skills/{skill_id}/style.json"]
        assert archive.read("uv.lock") == (ROOT / "uv.lock").read_bytes()
        assert archive.read("LICENSE") == (ROOT / "LICENSE").read_bytes()
        archive.extractall(isolated)
    launcher = isolated / "mpba_cli.py"
    checked = invoke(isolated, launcher, "check-installation")
    assert checked.returncode == 0, checked.stderr
    assert skill_id in checked.stdout
    assert invoke(isolated, launcher, "check-installation", "--skill", "unknown").returncode == 2


def test_cli_requires_explicit_skill_and_locks_input(tmp_path):
    image = tmp_path / "original photo.png"
    Image.new("RGB", (20, 16), "blue").save(image)
    launcher = ROOT / "scripts/mpba_cli.py"
    rejected = invoke(tmp_path, launcher, "init", "--source", str(image))
    assert rejected.returncode == 2
    initialized = invoke(tmp_path, launcher, "init", "--skill", "poetic-frame", "--source", str(image))
    assert initialized.returncode == 0, initialized.stderr
    job_id, source_hash, _ = initialized.stdout.split()
    verified = invoke(tmp_path, launcher, "verify-source", "--job", job_id)
    assert verified.returncode == 0, verified.stderr
    assert invoke(tmp_path, launcher, "verify-source", "--job", "..").returncode == 2
    facts = [dict(id=key, text=f"Fixture {key}", kind="observation", confidence=1, source="fixture")
             for key in ("color", "edge", "square")]
    analysis = tmp_path / "analysis.json"
    analysis.write_text(json.dumps(dict(source_hash=source_hash, facts=facts,
                                       subject_inventory=[], protected_subject_ids=[])), encoding="utf-8")
    imported = invoke(tmp_path, launcher, "import-analysis", "--job", job_id, "--file", str(analysis))
    assert imported.returncode == 0, imported.stderr
    candidates = tmp_path / "candidates.json"
    panels = [dict(id=key, evidence_ids=["color"], subject_mapping=[], direction="Fixture",
                   layout="Centered", color="blue") for key in ("source", "abstraction")]
    candidates.write_text(json.dumps([dict(id="fixture", reason="exercise CLI", panels=panels)]), encoding="utf-8")
    planned = invoke(tmp_path, launcher, "plan", "--job", job_id, "--candidates", str(candidates), "--seed", "0")
    assert planned.returncode == 0 and "Creative Seed 0" in planned.stdout, planned.stderr
    composed = invoke(tmp_path, launcher, "compose", "--job", job_id, "--panel", f"abstraction={image}")
    assert composed.returncode == 0 and "Unreviewed candidate" in composed.stdout, composed.stderr
    job = tmp_path / "work/jobs" / job_id
    candidate, = job.glob("preview-*/candidate.png")
    with Image.open(candidate) as preview:
        assert preview.size == (20, 32)
    assert not (job / "final.png").exists()


@pytest.mark.parametrize(("skill_id", "target"), [
    ("poetic-frame", (320, 240)),
    ("spatial-echo", (320, 300)),
    ("reality-glitch", (1536, 2048)),
    ("memory-spectrum", (1920, 1080)),
    ("visual-odyssey", (1600, 800)),
])
def test_compile_host_uses_selected_skill_panel_and_locked_source(tmp_path, skill_id, target):
    launcher = ROOT / "scripts/mpba_cli.py"
    skill = load_skill(ROOT / "skills", skill_id)
    original, reference = tmp_path / "photo.png", tmp_path / "style.png"
    Image.new("RGB", (320, 240), "navy").save(original)
    Image.new("RGB", (40, 40), "gray").save(reference)
    initialized = invoke(tmp_path, launcher, "init", "--skill", skill.id, "--source", str(original))
    assert initialized.returncode == 0, initialized.stderr
    job_id, source_hash, _ = initialized.stdout.split()
    job = tmp_path / "work/jobs" / job_id

    if skill.id == "spatial-echo":
        snapshot = json.loads((job / "skill.json").read_bytes())
        snapshot.pop("default_height_ratio")
        (job / "skill.json").write_text(json.dumps(snapshot), encoding="utf-8")

    facts = [dict(id=key, text=f"Fixture {key}", kind="observation", confidence=1, source="fixture")
             for key in ("blue", "light", "edge")]
    observations = tmp_path / "analysis.json"
    observations.write_text(json.dumps(dict(source_hash=source_hash, facts=facts,
                                            subject_inventory=[], protected_subject_ids=[])), encoding="utf-8")
    imported = invoke(tmp_path, launcher, "import-analysis", "--job", job_id, "--file", str(observations))
    assert imported.returncode == 0, imported.stderr
    panels = [dict(id=key, evidence_ids=["blue"], subject_mapping=[], direction=f"Plan for {key}",
                   layout="Centered", color="blue") for key in skill.panels]
    candidates = tmp_path / "candidates.json"
    candidates.write_text(json.dumps([dict(id="fixture", reason="exercise CLI", panels=panels)]), encoding="utf-8")
    planned = invoke(tmp_path, launcher, "plan", "--job", job_id, "--candidates", str(candidates), "--seed", "0")
    assert planned.returncode == 0, planned.stderr

    def compile_panel(panel_id, *extra):
        return invoke(tmp_path, launcher, "compile-host", "--job", job_id, "--panel", panel_id, *extra)

    original_panel = compile_panel("source")
    assert original_panel.returncode == 2 and "is not generated" in original_panel.stderr
    wrong_skill = next(key for key in SKILL_IDS if key != skill.id)
    cross_reference = compile_panel(skill.generated[0], "--style-reference", str(ROOT / "skills" / wrong_skill / "style.json"))
    assert cross_reference.returncode == 2 and "different Skill" in cross_reference.stderr

    compiled = []
    for panel_id in skill.generated:
        result = compile_panel(panel_id, "--style-reference", str(reference))
        assert result.returncode == 0, result.stderr
        request = json.loads((job / f"prompts/{panel_id}-0.json").read_bytes())
        assert (request["skill_id"], request["panel_id"], tuple(request["size"])) == (skill.id, panel_id, target)
        template_name = "generation-prompt.md" if len(skill.generated) == 1 else f"generation-prompt-{panel_id}.md"
        template = (ROOT / "skills" / skill.id / "references" / template_name).read_text(encoding="utf-8").strip()
        assert template in request["prompt"]
        assert f"Plan for {panel_id}" in request["prompt"]
        assert request["model_seed"] is None
        assert [asset["role"] for asset in request["assets"]] == ["content_source", "style_reference"]
        assert request["assets"][0]["sha256"] == source_hash
        assert Path(request["assets"][0]["path"]) == job / "source/original.png"
        compiled.append(request["prompt_hash"])
    assert len(set(compiled)) == len(skill.generated)
    assert {path.name for path in (job / "prompts").iterdir()} == {f"{key}-0.json" for key in skill.generated}


@pytest.mark.parametrize("skill_id", SKILL_IDS)
def test_standalone_skill_workflow_and_fixture_gate(tmp_path, skill_id):
    artifact = build_skill(ROOT, skill_id, tmp_path / "archives")
    installation = install(artifact, tmp_path / "personal-skills")
    assert install(artifact, tmp_path / "personal-skills") == installation
    with ZipFile(artifact) as archive:
        assert {name.split("/")[0] for name in archive.namelist()} == {skill_id}
        assert not any("/assets/references/" in name for name in archive.namelist())
    launcher = installation / "mpba_cli.py"
    skill = load_skill(ROOT / "skills", skill_id)
    run_here = tmp_path / "standalone workspace"
    run_here.mkdir()

    def cli(*args):
        result = invoke(run_here, launcher, *args)
        assert result.returncode == 0, result.stderr
        return result.stdout.strip()

    assert skill_id in cli("check-installation")
    original = run_here / "source.png"
    # Memory Spectrum exercises the letterboxed preview route using a portrait.
    sizes = {"memory-spectrum": (120, 160), "visual-odyssey": (160, 80)}
    Image.new("RGB", sizes.get(skill_id, (160, 120)), "navy").save(original)
    job_id, source_hash, _ = cli("init", "--source", str(original)).split()
    job = run_here / "work/jobs" / job_id
    observations, plans, receipts = (run_here / f"{key}.json" for key in ("analysis", "plans", "receipts"))
    facts = [dict(id=key, text=f"fixture {key}", kind="observation", confidence=1, source="fixture")
             for key in ("blue", "plane", "border")]
    observations.write_text(json.dumps(dict(source_hash=source_hash, facts=facts,
                                            subject_inventory=[], protected_subject_ids=[])), encoding="utf-8")
    panels = [dict(id=key, evidence_ids=["blue"], subject_mapping=[], direction="Fixture direction",
                   layout="Centered", color="blue") for key in skill.panels]
    plans.write_text(json.dumps([dict(id="fixture", reason="exercise installed CLI", panels=panels)]), encoding="utf-8")
    prep = ("prepare-host", "--job", job_id, "--analysis", str(observations), "--candidates", str(plans))
    paths = cli(*prep).splitlines()
    assert cli(*prep).splitlines() == paths
    assert {Path(path).name for path in paths} == {f"{key}-0.json" for key in skill.generated}
    records = []
    for key in skill.generated:
        prompt = json.loads((job / "prompts" / f"{key}-0.json").read_bytes())
        width, height = prompt["size"]
        size = (width, height) if skill.size is None else (width // 8, height // 8)
        panel = run_here / f"{key}.png"
        Image.new("RGB", size, "orange").save(panel)
        records.append(dict(panel_id=key, path=panel.name, request_id=f"fixture-{key}", provenance="fixture"))
    receipts.write_text(json.dumps(records), encoding="utf-8")
    extra = {"poetic-frame": ("--caption", "Quiet Blue"), "memory-spectrum": ("--source-matte",)}
    staged = cli("stage-host", "--job", job_id, "--receipts", str(receipts), *extra.get(skill_id, ()))
    candidate = Path(staged)
    report = json.loads((candidate.parent / "validation.json").read_bytes())
    assert report["source_matte"] == (skill_id == "memory-spectrum")
    with Image.open(candidate) as preview:
        assert list(preview.size) == report["size"]
    evidence = dict(candidate_hash=report["candidate_hash"], source_hash=source_hash,
                    panel_hashes=report["panel_hashes"], reviewer="fixture-reviewer",
                    method="human", evidence="synthetic test data", verdict="pass")
    subjects, artwork = run_here / "subjects.json", run_here / "artwork.json"
    subjects.write_text(json.dumps(evidence | dict(checks=[], panel_integrity=[(k, "pass") for k in skill.generated])),
                        encoding="utf-8")
    artwork.write_text(json.dumps(evidence), encoding="utf-8")
    publish = invoke(run_here, launcher, "publish-host", "--job", job_id, "--candidate", candidate.parent.name,
                     "--subjects", str(subjects), "--artwork", str(artwork))
    assert publish.returncode == 2
    assert ("matted source" if skill_id == "memory-spectrum" else "generation provenance") in publish.stderr
    assert not (job / "final.png").exists()
