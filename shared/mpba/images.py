import hashlib
import io
import os
import tempfile
from pathlib import Path
from typing import Literal

from PIL import Image, ImageOps

from .schema import Positive, Record, Sha256, Size

FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}
MAX_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 40_000_000


class SourceManifest(Record):
    sha256: Sha256
    pixel_sha256: Sha256
    format: Literal["JPEG", "PNG", "WEBP"]
    size: Size
    exif_orientation: int
    byte_length: Positive


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pixel_digest(image: Image.Image) -> str:
    return digest(f"{image.width}x{image.height}:{image.mode}:".encode("ascii") + image.tobytes())


def read_limited(path: Path, max_bytes: int = MAX_BYTES) -> bytes:
    if not path.is_file():
        raise ValueError("expected a regular image file")
    with path.open("rb") as stream:
        data = stream.read(max_bytes + 1)
    if not 0 < len(data) <= max_bytes:
        raise ValueError(f"image exceeds {max_bytes} bytes or is empty")
    return data


def decode(data: bytes, max_pixels: int = MAX_PIXELS) -> tuple[Image.Image, SourceManifest]:
    try:
        with Image.open(io.BytesIO(data), formats=list(FORMATS)) as identified:
            if identified.width * identified.height > max_pixels:
                raise ValueError("image exceeds decoded pixel limit")
            if getattr(identified, "n_frames", 1) != 1:
                raise ValueError("animated images are not accepted")
            fmt = identified.format
            identified.verify()
        with Image.open(io.BytesIO(data), formats=list(FORMATS)) as opened:
            orientation = opened.getexif().get(274, 1)
            if not isinstance(orientation, int) or not 1 <= orientation <= 8:
                raise ValueError("invalid EXIF orientation")
            if "A" in opened.getbands() or "transparency" in opened.info:
                if opened.convert("RGBA").getchannel("A").getextrema()[0] < 255:
                    raise ValueError("transparent images are not accepted")
            rgb = ImageOps.exif_transpose(opened).convert("RGB")
            rgb.info.clear()
    except (OSError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValueError("unreadable or unsupported image") from error
    return rgb, SourceManifest(sha256=digest(data), pixel_sha256=pixel_digest(rgb), format=fmt, size=rgb.size,
                               exif_orientation=orientation, byte_length=len(data))


def safe_path(root: Path, *parts: str) -> Path:
    if not parts or any(not part or part in {".", ".."} or any(mark in part for mark in "/\\:") for part in parts):
        raise ValueError("unsafe file path")
    base = root.resolve()
    path = base.joinpath(*parts)
    for item in (path, *path.parents):
        if item == base:
            break
        if item.is_symlink() or item.resolve() != item:
            raise ValueError("linked workspace paths are not accepted")
    return path


def write_once(path: Path, data: bytes) -> None:
    """Publish a fully written file atomically, without replacing an existing file."""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.link(temp, path)
        finally:
            stream.close()
            temp.unlink(missing_ok=True)


def lock_source(job: Path, input_path: Path, *, max_bytes: int = MAX_BYTES,
                max_pixels: int = MAX_PIXELS) -> SourceManifest:
    data = read_limited(input_path, max_bytes)
    _, manifest = decode(data, max_pixels)
    source = safe_path(job, "source")
    source.mkdir()
    write_once(safe_path(job, "source", f"original.{FORMATS[manifest.format]}"), data)
    write_once(safe_path(job, "source", "manifest.json"), manifest.model_dump_json(indent=2).encode("utf-8"))
    return manifest


def check_source(job: Path, manifest: SourceManifest, *, max_bytes: int = MAX_BYTES,
                 max_pixels: int = MAX_PIXELS) -> Image.Image:
    path = safe_path(job, "source", f"original.{FORMATS[manifest.format]}")
    data = read_limited(path, max_bytes)
    if digest(data) != manifest.sha256:
        raise ValueError("locked source hash changed")
    image, actual = decode(data, max_pixels)
    if actual != manifest:
        raise ValueError("locked source metadata changed")
    return image
