"""Compatibility entrypoint for AI.Camera.web_api."""
import importlib as _importlib
import os as _os
import sys as _sys
_module = _importlib.import_module('AI.Camera.web_api')
if __name__ == '__main__':
    _module.app.run(host="127.0.0.1", port=int(_os.getenv("CAMERA_SERVICE_PORT", "5100")), debug=False, use_reloader=False)
else:
    _sys.modules[__name__] = _module
