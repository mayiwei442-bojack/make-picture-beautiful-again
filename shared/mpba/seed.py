import hashlib
import json
import secrets
from collections.abc import Sequence

from pydantic import TypeAdapter

from .schema import UInt32, unique

ALGORITHM = "mpba-seed-v1"
uint32 = TypeAdapter(UInt32)


def creative_seed(fixed: int | None = None) -> int:
    return secrets.randbits(32) if fixed is None else uint32.validate_python(fixed)


def _derive(domain: str, master: int, skill_id: str, version: str, panel: str, purpose: str, attempt: int) -> int:
    if type(attempt) is not int or attempt < 0:
        raise ValueError("attempt must be a non-negative integer")
    data = [domain, uint32.validate_python(master), skill_id, version, panel, purpose, attempt]
    encoded = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return int.from_bytes(hashlib.sha256(encoded).digest()[:4], "big")


def derive_creative(master: int, skill_id: str, version: str, panel: str, purpose: str, attempt: int = 0) -> int:
    return _derive(ALGORITHM, master, skill_id, version, panel, purpose, attempt)


def derive_model(master: int, skill_id: str, version: str, panel: str, attempt: int = 0) -> int:
    return _derive("mpba-model-seed-v1", master, skill_id, version, panel, "generation", attempt)


def select_id(ids: Sequence[str], seed: int) -> str:
    ordered = sorted(unique(ids, "candidate IDs"))
    if not ordered:
        raise ValueError("no legal candidates")
    return ordered[uint32.validate_python(seed) % len(ordered)]
