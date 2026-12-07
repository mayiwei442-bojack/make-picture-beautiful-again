from decimal import Decimal
from math import ceil, floor
from pathlib import Path
from typing import Literal, Self

from pydantic import model_validator

from .schema import Id, Note, Record, Size, Version, unique

SKILL_IDS = ("poetic-frame", "spatial-echo", "reality-glitch", "memory-spectrum", "visual-odyssey")


class Skill(Record):
    id: Id
    name: Note
    version: Version
    panels: tuple[Id, ...]
    layout: Literal["native-double", "fixed-stack"]
    size: Size | None = None
    height_bounds: tuple[float, float] | None = None
    default_height_ratio: float | None = None
    research: Literal["observed", "blocked"]
    preserve_source_colors: bool = False

    @property
    def generated(self) -> tuple[str, ...]:
        return tuple(panel for panel in self.panels if panel != "source")

    @model_validator(mode="after")
    def validate_layout(self) -> Self:
        unique(self.panels, "panel ids")
        if not self.generated:
            raise ValueError("at least one generated panel required")
        if self.layout == "native-double":
            if len(self.panels) != 2 or self.panels[0] != "source" or self.size is not None:
                raise ValueError("native double requires a source followed by one generated panel")
            if self.height_bounds is None or not 0 < self.height_bounds[0] <= self.height_bounds[1] <= 2:
                raise ValueError("invalid native double height bounds")
            low, high = self.height_bounds
            if self.default_height_ratio is not None and not low <= self.default_height_ratio <= high:
                raise ValueError("default panel height must be within the native double bounds")
        elif self.size is None or self.height_bounds is not None or self.default_height_ratio is not None:
            raise ValueError("fixed stack requires a panel size")
        return self

    def host_panel_size(self, source_size: Size) -> Size:
        """Return the desired artwork size before a host's actual resolution is known."""
        if self.size is not None:
            return self.size
        width, height = source_size
        assert self.height_bounds is not None
        low, high = self.height_bounds
        minimum, maximum = ceil(height * Decimal(str(low))), floor(height * Decimal(str(high)))
        if minimum > maximum:
            raise ValueError("source is too short for this Skill's artwork height range")
        ratio = self.default_height_ratio if self.default_height_ratio is not None else 1.0
        return width, max(minimum, min(maximum, round(height * Decimal(str(ratio)))))


def load_skill(root: Path, skill_id: str) -> Skill:
    if skill_id not in SKILL_IDS:
        raise ValueError(f"unknown Skill ID {skill_id!r}")
    path = root / skill_id / "style.json"
    if not path.resolve().is_relative_to(root.resolve()) or path.resolve() != root.resolve() / skill_id / path.name:
        raise ValueError("Skill configuration must be in its own directory")
    return read_skill(path.parent, skill_id)


def read_skill(directory: Path, skill_id: str) -> Skill:
    path = directory / "style.json"
    skill = Skill.model_validate_json(path.read_bytes())
    if skill.id != skill_id:
        raise ValueError("Skill configuration does not match requested ID")
    return skill
