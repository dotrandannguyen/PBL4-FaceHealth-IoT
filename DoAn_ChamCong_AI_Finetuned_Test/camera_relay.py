"""Compatibility entrypoint for AI.Camera.relay."""
import importlib as _importlib
import os as _os
import sys as _sys
_module = _importlib.import_module('AI.Camera.relay')
if __name__ == '__main__':
    _module.main()
else:
    _sys.modules[__name__] = _module
