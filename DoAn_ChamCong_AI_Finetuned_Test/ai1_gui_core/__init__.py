"""Compatibility package; implementations live under AI/."""
from pathlib import Path as _Path
__path__ = [str(_Path(__file__).resolve().parent), str(_Path(__file__).resolve().parent.parent / 'AI' / 'Desktop')]
