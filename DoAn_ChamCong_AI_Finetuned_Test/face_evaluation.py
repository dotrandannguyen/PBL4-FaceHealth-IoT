"""Backward-compatible import for the AI package module."""
import importlib as _importlib
import sys as _sys
_module = _importlib.import_module('AI.Recognition.face_evaluation')
_sys.modules[__name__] = _module
