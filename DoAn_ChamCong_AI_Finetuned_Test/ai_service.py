"""Start the local AI service, or expose its original module to importers."""

import importlib as _importlib
import json as _json
import os as _os
from pathlib import Path as _Path
import sys as _sys


def _configure_direct_start():
    # Read the same manifest as the launcher, before face_engine is imported.
    root = _Path(__file__).resolve().parent
    with (root / "models" / "model_profiles.json").open(encoding="utf-8-sig") as source:
        manifest = _json.load(source)
    profile_name = (_os.getenv("FACE_MODEL", "").strip() or str(manifest["default_profile"])).lower()
    _os.environ["FACE_MODEL"] = profile_name
    profile = manifest["profiles"].get(profile_name)
    if profile is None:
        raise RuntimeError("FACE_MODEL does not match a project model profile.")
    # Never override explicit launcher settings; the service validates them.
    if not _os.getenv("FACE_RECOGNITION_THRESHOLD", "").strip():
        _os.environ["FACE_RECOGNITION_THRESHOLD"] = str(profile["threshold_reference"])


if __name__ == "__main__":
    _configure_direct_start()
    _importlib.import_module("AI.Service.ai_service").main()
else:
    _sys.modules[__name__] = _importlib.import_module("AI.Service.ai_service")
