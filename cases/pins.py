"""Reading the pins file is the only I/O that belongs next to the pure code."""

import hashlib
import tomllib
from pathlib import Path

PINS = Path(__file__).resolve().parent.parent / "refs" / "pins.toml"


def load_pins(path: Path = PINS) -> dict:
    return tomllib.loads(path.read_text())


def pins_sha(path: Path = PINS) -> str:
    """Pinned per case at intake, so a later edit to pins.toml cannot silently
    change what a patient already in flight is computed against."""
    return hashlib.sha256(path.read_bytes()).hexdigest()
