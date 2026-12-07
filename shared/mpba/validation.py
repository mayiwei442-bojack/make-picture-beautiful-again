from collections.abc import Mapping
from io import BytesIO

from PIL import Image, ImageChops

from .composition import CropChoice, CropRecord, cover_source, draw_caption, fit_artwork, matte_source
from .images import decode, digest, pixel_digest
from .schema import Id, Record, Sha256, Size, SourceAnalysis
from .skills import Skill

PNG_END = b"\0\0\0\0IEND\xaeB\x60\x82"


class TechnicalReport(Record):
    candidate_hash: Sha256
    size: Size
    panel_hashes: tuple[tuple[Id, Sha256], ...]
    source_pixel_hash: Sha256 | None
    crop: CropRecord | None
    source_matte: bool = False
    caption: str | None = None


def validate_candidate(skill: Skill, source: Image.Image, generated: Mapping[str, bytes],
                       analysis: SourceAnalysis, candidate: bytes, crop: CropChoice = CropChoice(), *,
                       fit_host: bool = False, source_matte: bool = False,
                       caption: str | None = None) -> TechnicalReport:
    if set(generated) != set(skill.generated):
        raise ValueError("generated panel IDs do not match the selected Skill")
    if source.mode != "RGB" or not candidate.endswith(PNG_END):
        raise ValueError("candidate requires a normalized source and a complete PNG")

    expected = {key: decode(data)[0] for key, data in generated.items()}
    crop_record = None
    if skill.layout == "native-double":
        key, = skill.generated
        panel = expected[key]
        height = max(1, round(source.width * panel.height / panel.width))
        low, high = skill.height_bounds
        if not low <= height / source.height <= high:
            raise ValueError("generated panel height is outside the Skill range")
        fitted = panel.resize((source.width, height), Image.Resampling.LANCZOS)
        expected[key] = draw_caption(fitted, caption)
        expected["source"] = source
    else:
        assert skill.size is not None
        expected = {key: fit_artwork(panel, skill.size, fit_host) for key, panel in expected.items()}
        if "source" in skill.panels:
            if source_matte:
                expected["source"] = matte_source(source, skill.size)
            else:
                expected["source"], crop_record = cover_source(source, skill.size, analysis, crop)

    width = expected[skill.panels[0]].width
    size = (width, sum(expected[key].height for key in skill.panels))
    try:
        with Image.open(BytesIO(candidate), formats=["PNG"]) as opened:
            if opened.size != size or opened.mode != "RGB" or opened.info:
                raise ValueError("candidate size or RGB encoding differs from the technical baseline")
            opened.verify()
        with Image.open(BytesIO(candidate), formats=["PNG"]) as opened:
            y = 0
            for key in skill.panels:
                baseline = expected[key]
                actual = opened.crop((0, y, width, y + baseline.height))
                if ImageChops.difference(actual, baseline).getbbox() is not None:
                    raise ValueError(f"candidate region differs from the baseline for panel {key}")
                y += baseline.height
    except (OSError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValueError("candidate cannot be decoded as PNG") from error
    original = expected.get("source")
    return TechnicalReport(candidate_hash=digest(candidate), size=size, crop=crop_record, source_matte=source_matte,
                           caption=caption,
                           panel_hashes=tuple((key, digest(generated[key])) for key in skill.generated),
                           source_pixel_hash=pixel_digest(original) if original is not None else None)
