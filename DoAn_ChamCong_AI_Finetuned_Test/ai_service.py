"""Compatibility entrypoint for AI.Service.ai_service."""
import importlib as _importlib
import os as _os
import sys as _sys
_module = _importlib.import_module('AI.Service.ai_service')
if __name__ == '__main__':
    _module.main()
else:
    _sys.modules[__name__] = _module
