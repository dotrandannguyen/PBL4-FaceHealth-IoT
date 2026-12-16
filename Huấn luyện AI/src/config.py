from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


def load_yaml(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Configuration file not found: {path}")
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Configuration root must be a YAML mapping: {path}")
    return value


def validate_train_config(config: dict[str, Any]) -> None:
    required = ("seed", "device", "dataset_root", "split_root", "original_weights",
                "compatibility_report", "epochs", "batch_size", "optimizer",
                "weight_decay", "freeze_mode", "train_from")
    missing = [key for key in required if key not in config]
    if "learning_rate" not in config and "backbone_learning_rate" not in config:
        missing.append("learning_rate or backbone_learning_rate")
    if missing:
        raise ValueError(f"Missing training configuration keys: {missing}")
    if int(config["epochs"]) < 1 or int(config["batch_size"]) < 1:
        raise ValueError("epochs and batch_size must be positive")
    if int(config.get("validation_every_epochs", 1)) < 1:
        raise ValueError("validation_every_epochs must be positive")
    if int(config.get("gradient_accumulation_steps", 1)) < 1:
        raise ValueError("gradient_accumulation_steps must be >= 1")
    if not isinstance(config.get("mixed_precision", False), bool):
        raise ValueError("mixed_precision must be a boolean")
    backbone_lr = float(config.get("backbone_learning_rate", config.get("learning_rate", 0)))
    head_lr = float(config.get("arcface_head_learning_rate", config.get("learning_rate", backbone_lr)))
    if backbone_lr <= 0 or head_lr <= 0 or float(config["weight_decay"]) < 0:
        raise ValueError("backbone/head learning rates must be positive and weight_decay nonnegative")
    if "train_embedding_neck" in config and not isinstance(config["train_embedding_neck"], bool):
        raise ValueError("train_embedding_neck must be a boolean")
    if config["optimizer"] not in {"adamw", "sgd"}:
        raise ValueError("optimizer must be adamw or sgd")
    if config["freeze_mode"] not in {"partial", "full"}:
        raise ValueError("freeze_mode must be partial or full")
    if config["train_from"] not in {"layer1", "layer2", "layer3", "layer4", "full"}:
        raise ValueError("train_from must be layer1, layer2, layer3, layer4, or full")
    if config["device"] not in {"auto", "cpu", "cuda"}:
        raise ValueError("device must be auto, cpu, or cuda")
