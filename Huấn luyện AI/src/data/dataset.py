from __future__ import annotations

import random
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageEnhance, ImageOps
from torch.utils.data import Dataset

from src.utils.io import read_jsonl, sha256_file


class IdentityImageDataset(Dataset):
    def __init__(self, manifest: str | Path, image_root: str | Path,
                 identity_to_index: dict[str, int] | None = None,
                 augment: dict | None = None):
        self.manifest = Path(manifest)
        self.image_root = Path(image_root).resolve()
        self.rows = read_jsonl(self.manifest)
        if not self.rows:
            raise ValueError(f"Dataset manifest is empty: {self.manifest}")
        identities = sorted({str(row["identity"]) for row in self.rows})
        self.identity_to_index = identity_to_index or {name: index for index, name in enumerate(identities)}
        if len(self.identity_to_index) < 2:
            raise ValueError("ArcFace training needs at least two identity labels")
        self.augment = augment or {}
        for row in self.rows:
            if row.get("identity") not in self.identity_to_index:
                raise ValueError(f"Unknown identity in manifest: {row.get('identity')}")
            image = self._resolve(row["path"])
            if not image.is_file():
                raise FileNotFoundError(f"Dataset image listed in manifest is missing: {image}")
            expected_hash = row.get("processed_sha256")
            if expected_hash and sha256_file(image) != expected_hash:
                raise ValueError(f"Processed dataset image hash mismatch: {image}")

    def _resolve(self, relative: str) -> Path:
        path = (self.image_root / relative).resolve()
        if self.image_root not in path.parents:
            raise ValueError(f"Dataset path escapes its configured root: {relative}")
        return path

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, index: int):
        row = self.rows[index]
        path = self._resolve(row["path"])
        with Image.open(path) as image_file:
            image = image_file.convert("RGB")
        if image.size != (112, 112):
            raise ValueError(f"Expected aligned 112x112 image at {path}, got {image.size}")
        if self.augment:
            if random.random() < float(self.augment.get("horizontal_flip_probability", 0.0)):
                image = ImageOps.mirror(image)
            for key, enhancer in (("brightness", ImageEnhance.Brightness),
                                  ("contrast", ImageEnhance.Contrast),
                                  ("saturation", ImageEnhance.Color)):
                amount = float(self.augment.get(key, 0.0))
                if amount > 0:
                    image = enhancer(image).enhance(random.uniform(1.0 - amount, 1.0 + amount))
        array = np.asarray(image, dtype=np.float32)
        array = (array - 127.5) / 127.5
        tensor = torch.from_numpy(np.ascontiguousarray(array.transpose(2, 0, 1)))
        return tensor, torch.tensor(self.identity_to_index[str(row["identity"])], dtype=torch.long)
