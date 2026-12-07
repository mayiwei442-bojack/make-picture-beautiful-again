from collections.abc import Mapping
from io import BytesIO
from math import gcd

from PIL import Image, ImageDraw, ImageFont, ImageOps
from pydantic import Field

from .images import decode, pixel_digest
from .schema import Fraction, Record, Sha256, Size, SourceAnalysis
from .skills import Skill


class CropChoice(Record):
    focus: tuple[Fraction, Fraction] = (0.5, 0.5)
    approval: str | None = Field(default=None, min_length=1)


class CropRecord(Record):
    box: tuple[int, int, int, int]
    target: Size
    baseline_hash: Sha256
    choice: CropChoice


def cover_source(source: Image.Image, target: Size, analysis: SourceAnalysis,
                 choice: CropChoice) -> tuple[Image.Image, CropRecord]:
    width, height = source.size
    divisor = gcd(*target)
    ratio_x, ratio_y = (dimension // divisor for dimension in target)
    units = min(width // ratio_x, height // ratio_y)
    if units < 1:
        raise ValueError("source is too small for the target crop")
    crop_width, crop_height = ratio_x * units, ratio_y * units
    left = max(0, min(width - crop_width, round(choice.focus[0] * width - crop_width / 2)))
    top = max(0, min(height - crop_height, round(choice.focus[1] * height - crop_height / 2)))
    box = (left, top, left + crop_width, top + crop_height)
    if box != (0, 0, width, height):
        if not choice.approval or not choice.approval.strip():
            raise ValueError("source crop requires recorded approval")
        for subject in analysis.subject_inventory:
            if subject.id not in analysis.protected_subject_ids:
                continue
            bounds = subject.bounds
            if bounds is None or not (left <= bounds.left * width and top <= bounds.top * height
                                      and box[2] >= bounds.right * width and box[3] >= bounds.bottom * height):
                raise ValueError(f"crop could lose protected subject {subject.id}")
    panel = source.crop(box).resize(target, Image.Resampling.LANCZOS)
    return panel, CropRecord(box=box, target=target, baseline_hash=pixel_digest(panel), choice=choice)


def compose(skill: Skill, source: Image.Image, generated: Mapping[str, bytes],
            analysis: SourceAnalysis, crop: CropChoice = CropChoice(), *,
            fit_host: bool = False, source_matte: bool = False,
            caption: str | None = None) -> tuple[bytes, CropRecord | None]:
    if set(generated) != set(skill.generated):
        raise ValueError("generated panel IDs do not match the selected Skill")
    if source.mode != "RGB":
        raise ValueError("expected normalized RGB source")
    images = {key: decode(data)[0] for key, data in generated.items()}
    crop_record = None
    if skill.layout == "native-double":
        key, = skill.generated
        images["source"] = source
        original = images[key]
        height = max(1, round(source.width * original.height / original.width))
        low, high = skill.height_bounds
        if not low <= height / source.height <= high:
            raise ValueError("generated panel height is outside the Skill range")
        panel = original.resize((source.width, height), Image.Resampling.LANCZOS)
        images[key] = draw_caption(panel, caption)
    else:
        assert skill.size is not None
        images = {key: fit_artwork(image, skill.size, fit_host) for key, image in images.items()}
        if "source" in skill.panels:
            if source_matte:
                images["source"] = matte_source(source, skill.size)
            else:
                images["source"], crop_record = cover_source(source, skill.size, analysis, crop)
    width = images[skill.panels[0]].width
    height = sum(images[key].height for key in skill.panels)
    canvas = Image.new("RGB", (width, height))
    top = 0
    for key in skill.panels:
        canvas.paste(images[key], (0, top))
        top += images[key].height
    buffer = BytesIO()
    canvas.save(buffer, format="PNG")
    return buffer.getvalue(), crop_record


def fit_artwork(image: Image.Image, target: Size, fit_host: bool) -> Image.Image:
    if image.size == target:
        return image
    width, height = target
    # A model may round an otherwise correct aspect ratio by one source pixel.
    if not fit_host or abs(image.width * height - image.height * width) > max(width, height):
        raise ValueError("generated panels must have the exact output size or a compatible host aspect; stretching is prohibited")
    return ImageOps.fit(image, target, Image.Resampling.LANCZOS)


def matte_source(source: Image.Image, target: Size) -> Image.Image:
    fitted = ImageOps.contain(source, target, Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", target, (237, 232, 222))
    canvas.paste(fitted, ((target[0] - fitted.width) // 2, (target[1] - fitted.height) // 2))
    return canvas


def draw_caption(panel: Image.Image, caption: str | None) -> Image.Image:
    if caption is None:
        return panel
    if not caption.strip() or len(caption) > 100 or not caption.isascii() or not caption.isprintable():
        raise ValueError("caption must be one printable ASCII line of up to 100 characters")
    margin = max(4, round(min(panel.size) * 0.05))
    font = ImageFont.load_default(size=max(8, min(44, round(panel.width * 0.035))))
    draw = ImageDraw.Draw(panel)
    _, top, right, bottom = draw.textbbox((0, 0), caption, font=font)
    if right + 2 * margin > panel.width or bottom - top + 2 * margin > panel.height:
        raise ValueError("caption does not fit in the lower panel")
    x, y = margin, panel.height - margin - bottom
    pixel = panel.getpixel((x, min(panel.height - 1, y + top)))
    ink = (35, 35, 35) if sum(pixel) >= 384 else (245, 245, 245)
    draw.text((x, y), caption, font=font, fill=ink)
    return panel
