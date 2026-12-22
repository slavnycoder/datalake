"""Reading the pinned world off disk — the only I/O that belongs next to the
pure code."""

import hashlib
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PINS = ROOT / "refs" / "pins.toml"


def load_pins(path: Path = PINS) -> dict:
    return tomllib.loads(path.read_text())


def pins_sha(path: Path = PINS) -> str:
    """Pinned per case at intake, so a later edit to pins.toml cannot silently
    change what a patient already in flight is computed against."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def code_versions(paths, root: Path = ROOT) -> dict[str, str]:
    """path -> hash of its bytes. Changes if and only if that file changes.

    Derived rather than hand-typed: a `code_version = "design-v9"` string is
    only as good as the discipline to bump it, and the failure mode of
    forgetting is a stale result that looks fresh. No git needed, so this works
    the same in a container and on a laptop.
    """
    return {p: hashlib.sha256((root / p).read_bytes()).hexdigest()[:16] for p in sorted(set(paths))}
