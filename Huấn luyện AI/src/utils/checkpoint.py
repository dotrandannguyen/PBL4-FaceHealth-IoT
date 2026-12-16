from __future__ import annotations

import os
import tempfile
from pathlib import Path

import torch


def save_checkpoint_atomic(path: str | Path, payload: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name, suffix=".tmp", dir=path.parent)
    os.close(fd)
    try:
        torch.save(payload, temporary)
        os.replace(temporary, path)
    except OSError as exc:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        if getattr(exc, "errno", None) == 28:
            raise OSError("Disk full while writing checkpoint; free space and resume from latest.pt") from exc
        raise
