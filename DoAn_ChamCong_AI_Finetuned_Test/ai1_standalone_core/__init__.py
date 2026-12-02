"""Compatibility package; implementation lives under AI/Recognition/Standalone."""
from pathlib import Path as _Path
_base = _Path(__file__).resolve().parent.parent / "AI" / "Recognition" / "Standalone"
__path__ = [str(_Path(__file__).resolve().parent), str(_base)]