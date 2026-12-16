from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import math
import platform
import random
import re
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader

from src.config import load_yaml, validate_train_config
from src.data.dataset import IdentityImageDataset
from src.evaluation.metrics import calibrate_from_open_set, evaluate_open_set
from src.evaluation.runner import embed_rows_torch
from src.model.arcface import ArcFaceHead
from src.model.weights import import_buffalo_l_onnx
from src.training.optimization import accumulation_window_sample_count, weighted_mean_microbatch_loss
from src.utils.environment import environment_report
from src.utils.checkpoint import save_checkpoint_atomic
from src.utils.io import read_jsonl, sha256_file, write_csv, write_json_atomic

ROOT = Path(__file__).resolve().parents[2]


def _resolve(root: Path, value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False


def choose_device(name: str) -> torch.device:
    if name == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA was requested but PyTorch reports no available NVIDIA CUDA device")
    if name == "auto":
        return torch.device("cuda" if torch.cuda.is_available() else "cpu")
    return torch.device(name)


def resolve_training_run_ids(config: dict) -> tuple[str, str]:
    run_id = str(config.get("run_id") or time.strftime("%Y%m%d_%H%M%S"))
    experiment_run_id = str(config.get("experiment_run_id") or run_id)
    for label, value in (("run_id", run_id), ("experiment_run_id", experiment_run_id)):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", value):
            raise ValueError(f"{label} may contain only letters, digits, underscore, or hyphen")
    return run_id, experiment_run_id


def configure_trainable_layers(model: torch.nn.Module, mode: str, train_from: str,
                               train_embedding_neck: bool = True) -> list[str]:
    """Freeze the requested IResNet stages; optionally keep legacy neck tuning.

    ``train_embedding_neck=False`` is used by controlled layer4/layer3 sweeps so
    only the named residual stages change. The default preserves prior runs.
    """
    for parameter in model.parameters():
        parameter.requires_grad_(False)
    if mode == "full":
        for name, parameter in model.named_parameters():
            if name != "features.weight":
                parameter.requires_grad_(True)
    else:
        stages = ("layer1", "layer2", "layer3", "layer4")
        start = stages.index(train_from) if train_from != "full" else 0
        for name, parameter in model.named_parameters():
            if any(name.startswith(stage + ".") for stage in stages[start:]):
                parameter.requires_grad_(True)
            elif train_embedding_neck and (
                name.startswith("bn2.") or name.startswith("fc.") or name == "features.bias"
            ):
                parameter.requires_grad_(True)
    trainable = [name for name, parameter in model.named_parameters() if parameter.requires_grad]
    if not trainable:
        raise RuntimeError("Selected freeze mode leaves no trainable backbone parameters")
    return trainable


def build_optimizer(model: torch.nn.Module, head: torch.nn.Module, optimizer_name: str,
                    backbone_learning_rate: float, head_learning_rate: float,
                    weight_decay: float) -> torch.optim.Optimizer:
    """Use explicit backbone and ArcFace-head groups for auditable learning rates."""
    if backbone_learning_rate <= 0 or head_learning_rate <= 0 or weight_decay < 0:
        raise ValueError("Learning rates must be positive and weight decay nonnegative")
    backbone_parameters = [parameter for parameter in model.parameters() if parameter.requires_grad]
    head_parameters = list(head.parameters())
    if not backbone_parameters or not head_parameters:
        raise ValueError("Optimizer needs trainable backbone parameters and an ArcFace head")
    groups = [
        {"params": backbone_parameters, "lr": float(backbone_learning_rate)},
        {"params": head_parameters, "lr": float(head_learning_rate)},
    ]
    if optimizer_name == "adamw":
        return torch.optim.AdamW(groups, weight_decay=float(weight_decay))
    if optimizer_name == "sgd":
        return torch.optim.SGD(groups, momentum=0.9, weight_decay=float(weight_decay))
    raise ValueError("optimizer must be adamw or sgd")


def capture_training_rng_state() -> dict:
    return {
        "python": random.getstate(),
        "numpy": np.random.get_state(),
        "torch_cpu": torch.get_rng_state(),
        "torch_cuda": torch.cuda.get_rng_state_all() if torch.cuda.is_available() else None,
    }


def restore_training_rng_state(state: dict) -> None:
    random.setstate(state["python"])
    np.random.set_state(state["numpy"])
    torch.set_rng_state(state["torch_cpu"].cpu())
    cuda_states = state.get("torch_cuda")
    if cuda_states is not None:
        if not torch.cuda.is_available() or len(cuda_states) != torch.cuda.device_count():
            raise RuntimeError("Resume RNG state was saved on a different CUDA device layout")
        torch.cuda.set_rng_state_all(cuda_states)


def validation_selection_key(metrics: dict, target_far: float, epoch: int) -> tuple:
    """Maximize known-ID accuracy subject to the validation FAR target, then prefer lower FAR/FRR."""
    far = metrics.get("unknown_false_accept_rate")
    known_accuracy = metrics.get("known_identification_accuracy")
    frr = metrics.get("known_false_reject_rate")
    macro_f1 = (metrics.get("classification_metrics") or {}).get("macro_f1")
    values = (far, known_accuracy, frr, macro_f1)
    if any(value is None or not math.isfinite(float(value)) for value in values):
        raise ValueError(f"Validation selection metrics are missing/non-finite: {values}")
    return (
        int(float(far) <= float(target_far)),
        float(known_accuracy),
        -float(far),
        -float(frr),
        float(macro_f1),
        -int(epoch),
    )

def _parameter_baseline(model: torch.nn.Module) -> dict[str, torch.Tensor]:
    return {name: value.detach().cpu().clone() for name, value in model.named_parameters()}


def _parameter_change(model: torch.nn.Module, baseline: dict[str, torch.Tensor]) -> dict:
    changed = 0
    absolute_sum = 0.0
    maximum = 0.0
    for name, value in model.named_parameters():
        delta = (value.detach().cpu() - baseline[name]).abs()
        if torch.any(delta != 0):
            changed += 1
            absolute_sum += float(delta.sum())
            maximum = max(maximum, float(delta.max()))
    return {"changed_parameter_tensors": changed,
            "parameter_tensor_count": len(baseline),
            "total_absolute_parameter_delta": absolute_sum,
            "max_absolute_parameter_delta": maximum}




def validate_resume_best_payload(latest: dict, best: dict, source_weight_sha256: str,
                                 identity_to_index: dict, training_manifest_sha256: str) -> None:
    """Ensure the copied best checkpoint is exactly the validation-selected epoch in latest."""
    for label, checkpoint in (("latest", latest), ("best", best)):
        if checkpoint.get("state") != "FINE_TUNING_CHECKPOINT":
            raise ValueError(f"Resume {label} checkpoint has an invalid state")
        if checkpoint.get("source_onnx_sha256") != source_weight_sha256:
            raise ValueError(f"Resume {label} checkpoint uses different Buffalo source weights")
        if checkpoint.get("identity_to_index") != identity_to_index:
            raise ValueError(f"Resume {label} checkpoint uses different train identity labels")
        if checkpoint.get("training_data_manifest_sha256") != training_manifest_sha256:
            raise ValueError(f"Resume {label} checkpoint uses different train data")
    latest_run = latest.get("experiment_run_id")
    best_run = best.get("experiment_run_id")
    if latest_run is not None and best_run is not None and latest_run != best_run:
        raise ValueError("Resume latest/best checkpoints have different experiment run IDs")
    selected_epoch = latest.get("best_epoch")
    if selected_epoch is None or int(best.get("epoch", -1)) != int(selected_epoch) \
            or int(best.get("best_epoch", -1)) != int(selected_epoch):
        raise ValueError("resume_best_from does not match the validation-selected best_epoch in resume_from")
    if not best.get("validation_metrics"):
        raise ValueError("resume_best_from has no validation metrics for the selected epoch")

def _plot_history(history: list[dict], loss_path: Path, metric_path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    if not history:
        return
    loss_path.parent.mkdir(parents=True, exist_ok=True)
    epochs = [row["epoch"] for row in history]
    fig, axis = plt.subplots(figsize=(8, 5))
    axis.plot(epochs, [row["training_loss"] for row in history], marker="o", label="Train loss")
    axis.set_xlabel("Epoch")
    axis.set_ylabel("ArcFace cross-entropy loss")
    axis.grid(alpha=0.25)
    axis.legend()
    fig.tight_layout()
    fig.savefig(loss_path, dpi=150)
    plt.close(fig)

    metric_rows = [row for row in history if row.get("validation_macro_f1") is not None]
    if metric_rows:
        fig, axis = plt.subplots(figsize=(8, 5))
        axis.plot([row["epoch"] for row in metric_rows],
                  [row["validation_macro_f1"] for row in metric_rows],
                  marker="o", label="Validation macro F1")
        axis.plot([row["epoch"] for row in metric_rows],
                  [row["validation_known_identification_accuracy"] for row in metric_rows],
                  marker="s", label="Validation known-ID accuracy")
        axis.set_xlabel("Epoch")
        axis.set_ylabel("Validation metric")
        axis.set_ylim(0, 1)
        axis.grid(alpha=0.25)
        axis.legend()
        fig.tight_layout()
        fig.savefig(metric_path, dpi=150)
        plt.close(fig)


def train(config_path: str | Path) -> dict:
    config_path = Path(config_path).resolve()
    config = load_yaml(config_path)
    validate_train_config(config)
    weights = _resolve(ROOT, config["original_weights"])
    compatibility_path = _resolve(ROOT, config["compatibility_report"])
    if not compatibility_path.is_file():
        raise RuntimeError("Fine-tuning is blocked: run scripts/verify_weights.py first")
    compatibility = json.loads(compatibility_path.read_text(encoding="utf-8"))
    weight_hash = sha256_file(weights) if weights.is_file() else None
    if compatibility.get("state") != "VERIFIED" or compatibility.get("weights_sha256") != weight_hash:
        raise RuntimeError("Fine-tuning is blocked: current Buffalo weights do not match a VERIFIED compatibility report")

    train_manifest = _resolve(ROOT, config["split_root"]) / "train.jsonl"
    validation_manifest = _resolve(ROOT, config["split_root"]) / "validation.jsonl"
    labels_path = _resolve(ROOT, config["split_root"]) / "labels.json"
    split_summary_path = _resolve(ROOT, config["split_root"]) / "split_summary.json"
    for path in (train_manifest, validation_manifest, labels_path, split_summary_path):
        if not path.is_file():
            raise FileNotFoundError(f"Required real-data split file is missing: {path}")
    split_summary = json.loads(split_summary_path.read_text(encoding="utf-8"))
    if split_summary.get("state") not in {"READY", "READY_WITH_WARNINGS"} or not split_summary.get("split_files_written"):
        raise ValueError(f"Training is blocked by dataset split status: {split_summary}")
    train_rows = read_jsonl(train_manifest)
    validation_rows = read_jsonl(validation_manifest)
    if not train_rows or not validation_rows:
        raise ValueError("Training and validation manifests must contain real, non-empty image lists")
    labels = json.loads(labels_path.read_text(encoding="utf-8"))
    if len(labels) < 2:
        raise ValueError("Fine-tuning requires at least two training identities")
    train_ids = {row["identity"] for row in train_rows}
    validation_ids = {row["identity"] for row in validation_rows}
    if train_ids & validation_ids:
        raise ValueError("Identity leakage: a validation identity is also in the training set")

    set_seed(int(config["seed"]))
    device = choose_device(config["device"])
    amp_requested = bool(config.get("mixed_precision", False))
    if amp_requested and device.type != "cuda":
        raise ValueError("mixed_precision=true requires a CUDA device; CPU AMP is disabled for this project")
    amp_enabled = amp_requested and device.type == "cuda"
    accumulation_steps = int(config.get("gradient_accumulation_steps", 1))
    if accumulation_steps < 1:
        raise ValueError("gradient_accumulation_steps must be >= 1")
    if device.type == "cpu":
        cpu_threads = int(config.get("cpu_threads", 2))
        if cpu_threads < 1:
            raise ValueError("cpu_threads must be >= 1")
        torch.set_num_threads(cpu_threads)
    image_root = _resolve(ROOT, config["dataset_root"])
    dataset = IdentityImageDataset(train_manifest, image_root, labels,
                                   augment=config.get("augmentation", {}))
    counts = {identity: sum(row["identity"] == identity for row in train_rows) for identity in labels}
    if any(count < 2 for count in counts.values()):
        raise ValueError(f"Training identities need at least two images each: {counts}")
    loader = DataLoader(dataset, batch_size=int(config["batch_size"]), shuffle=True,
                        num_workers=int(config.get("num_workers", 0)), drop_last=False)
    model, import_metadata = import_buffalo_l_onnx(weights)
    trainable_names = configure_trainable_layers(
        model, config["freeze_mode"], config["train_from"],
        train_embedding_neck=bool(config.get("train_embedding_neck", True)),
    )
    model.to(device)
    head = ArcFaceHead(512, len(labels), float(config["arcface_scale"]),
                       float(config["arcface_margin"])).to(device)
    backbone_lr = float(config.get("backbone_learning_rate", config.get("learning_rate", 0)))
    head_lr = float(config.get("arcface_head_learning_rate",
                               config.get("learning_rate", backbone_lr)))
    optimizer = build_optimizer(model, head, config["optimizer"], backbone_lr, head_lr,
                                float(config["weight_decay"]))
    epochs = int(config["epochs"])
    scheduler_name = config.get("scheduler", "cosine")
    if scheduler_name == "cosine":
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)
    elif scheduler_name == "step":
        scheduler = torch.optim.lr_scheduler.StepLR(optimizer, step_size=int(config.get("step_size", 5)),
                                                     gamma=float(config.get("gamma", 0.5)))
    else:
        raise ValueError("scheduler must be cosine or step")
    scaler = torch.cuda.amp.GradScaler(enabled=amp_enabled)

    baseline = _parameter_baseline(model)
    start_epoch = 0
    best_score = -math.inf
    best_selection_key = None
    best_epoch = None
    stale_epochs = 0
    best_validation = None
    history = []
    optimizer_steps = 0
    resume_path = None
    resume_checkpoint = None
    resume_best_payload = None
    resume = config.get("resume_from")
    resume_best = config.get("resume_best_from")
    if resume_best and not resume:
        raise ValueError("resume_best_from requires resume_from")
    if resume:
        resume_path = _resolve(ROOT, resume)
        # CPU mapping avoids allocating a second full checkpoint on GPU during resume.
        resume_checkpoint = torch.load(resume_path, map_location="cpu", weights_only=False)
        if resume_checkpoint.get("state") != "FINE_TUNING_CHECKPOINT":
            raise ValueError("Resume file is not a completed PBL4 fine-tuning checkpoint")
        if resume_checkpoint.get("source_onnx_sha256") != weight_hash or resume_checkpoint.get("identity_to_index") != labels:
            raise ValueError("Resume checkpoint belongs to different original weights or train identity labels")
        manifest_hash = sha256_file(train_manifest)
        if resume_checkpoint.get("training_data_manifest_sha256") != manifest_hash:
            raise ValueError("Resume checkpoint does not prove it used the current train manifest")
        model.load_state_dict(resume_checkpoint["backbone_state_dict"], strict=True)
        head.load_state_dict(resume_checkpoint["arcface_head_state_dict"], strict=True)
        optimizer.load_state_dict(resume_checkpoint["optimizer_state_dict"])
        scheduler.load_state_dict(resume_checkpoint["scheduler_state_dict"])
        if resume_checkpoint.get("scaler_state_dict"):
            scaler.load_state_dict(resume_checkpoint["scaler_state_dict"])
        start_epoch = int(resume_checkpoint["epoch"])
        optimizer_steps = int(resume_checkpoint.get("optimizer_steps", start_epoch * len(loader)))
        history = list(resume_checkpoint.get("history", []))
        best_score = float(resume_checkpoint.get("best_validation_macro_f1", -math.inf))
        best_epoch = resume_checkpoint.get("best_epoch")
        best_validation = resume_checkpoint.get("best_validation_metrics") or resume_checkpoint.get("validation_metrics")
        if config.get("model_selection_policy", "macro_f1") == "far_first" and best_validation and best_epoch is not None:
            best_selection_key = resume_checkpoint.get("best_validation_selection_key") or validation_selection_key(
                best_validation, float(config.get("target_far", 0.01)), int(best_epoch))
        if best_epoch is not None:
            stale_epochs = max(0, start_epoch - int(best_epoch))
        if resume_checkpoint.get("rng_state") is not None:
            restore_training_rng_state(resume_checkpoint["rng_state"])
        if start_epoch >= epochs:
            raise ValueError(f"epochs={epochs} must be greater than resumed epoch={start_epoch}")
        best_path = _resolve(ROOT, resume_best) if resume_best else None
        if best_path is not None:
            resume_best_payload = torch.load(best_path, map_location="cpu", weights_only=False)
        elif resume_path.name.lower() == "best.pt":
            resume_best_payload = resume_checkpoint
        elif best_epoch == start_epoch:
            # The latest checkpoint itself is still the validation-selected best.
            resume_best_payload = resume_checkpoint
        else:
            raise ValueError("Resuming from latest.pt requires the matching best.pt so the selected model is preserved")
        validate_resume_best_payload(resume_checkpoint, resume_best_payload, weight_hash, labels, manifest_hash)

    checkpoint_dir = _resolve(ROOT, config["checkpoint_dir"])
    log_dir = _resolve(ROOT, config["log_dir"])
    metric_dir = _resolve(ROOT, config["metric_dir"])
    chart_dir = _resolve(ROOT, config["chart_dir"])
    run_id, experiment_run_id = resolve_training_run_ids(config)
    expected_outputs = [
        log_dir / f"{run_id}_epochs.csv",
        metric_dir / f"{run_id}_training.json",
        chart_dir / f"{run_id}_loss.png",
        chart_dir / f"{run_id}_validation.png",
    ]
    collisions = [str(path) for path in expected_outputs if path.exists()]
    if collisions:
        raise FileExistsError(f"Training outputs already exist and are preserved: {collisions}")
    if checkpoint_dir.exists():
        existing_checkpoint_files = [path for path in checkpoint_dir.iterdir() if path.is_file()]
        if existing_checkpoint_files and not resume:
            raise FileExistsError(f"Checkpoint directory already contains files; choose a new run directory: {checkpoint_dir}")
        if existing_checkpoint_files and resume_path and resume_path.resolve().parent == checkpoint_dir.resolve():
            raise FileExistsError("Resume output must use a new checkpoint_dir so the source checkpoint is preserved")
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    if resume_best_payload is not None:
        # Seed the new run's best checkpoint with the old selected checkpoint before any new epoch.
        save_checkpoint_atomic(checkpoint_dir / "best.pt", resume_best_payload)
    patience = int(config.get("early_stopping_patience", 0))
    target_far = float(config.get("target_far", 0.01))
    training_started = time.perf_counter()
    try:
        for epoch in range(start_epoch + 1, epochs + 1):
            epoch_started = time.perf_counter()
            steps_before_epoch = optimizer_steps
            model.train()
            head.train()
            for module in model.modules():
                if isinstance(module, torch.nn.modules.batchnorm._BatchNorm) and not any(
                    parameter.requires_grad for parameter in module.parameters(recurse=False)
                ):
                    module.eval()
            losses = []
            batch_count = len(loader)
            if batch_count == 0:
                raise ValueError("Training loader produced no batches")
            optimizer.zero_grad(set_to_none=True)
            for batch_index, (images, target) in enumerate(loader, start=1):
                images = images.to(device, non_blocking=(device.type == "cuda"))
                target = target.to(device, non_blocking=(device.type == "cuda"))
                if images.shape[0] == 1:
                    model.features.eval()
                group_sample_count, group_end = accumulation_window_sample_count(
                    len(dataset), int(config["batch_size"]), batch_count,
                    batch_index, accumulation_steps)
                group_start = ((batch_index - 1) // accumulation_steps) * accumulation_steps
                if batch_index == group_start + 1:
                    optimizer.zero_grad(set_to_none=True)
                with torch.autocast(device_type=device.type, dtype=torch.float16,
                                    enabled=amp_enabled):
                    embeddings = model(images)
                logits = head(embeddings.float(), target)
                loss = F.cross_entropy(logits, target)
                if not torch.isfinite(loss):
                    raise FloatingPointError(f"Loss became NaN/Inf at epoch {epoch}, batch {batch_index}")
                weighted_loss = weighted_mean_microbatch_loss(loss, images.shape[0], group_sample_count)
                scaler.scale(weighted_loss).backward()
                if group_end:
                    scaler.unscale_(optimizer)
                    for name, parameter in model.named_parameters():
                        if parameter.requires_grad and parameter.grad is not None and not torch.isfinite(parameter.grad).all():
                            raise FloatingPointError(f"Gradient became NaN/Inf for {name} at epoch {epoch}, batch {batch_index}")
                    scaler.step(optimizer)
                    scaler.update()
                    optimizer_steps += 1
                losses.append(float(loss.detach().cpu()))
            if not losses:
                raise ValueError("Training loader produced no batches")
            scheduler.step()

            val_metrics = None
            if epoch % int(config.get("validation_every_epochs", 1)) == 0 or epoch == epochs:
                embeddings, val_timing = embed_rows_torch(
                    model, validation_rows, image_root, device=str(device),
                    batch_size=max(1, int(config["batch_size"])))
                calibrated = calibrate_from_open_set(validation_rows, embeddings, target_far)
                val_metrics = evaluate_open_set(validation_rows, embeddings, calibrated["threshold"])
                val_metrics["threshold_calibration"] = calibrated
                val_metrics["embedding_timing"] = val_timing
                score = val_metrics["classification_metrics"]["macro_f1"]
                if score is None:
                    raise ValueError("Validation did not produce a model-selection metric")
                if config.get("model_selection_policy", "macro_f1") == "far_first":
                    current_selection_key = validation_selection_key(val_metrics, target_far, epoch)
                    improved = best_selection_key is None or current_selection_key > best_selection_key
                else:
                    current_selection_key = None
                    improved = score > best_score
                if improved:
                    best_score = float(score)
                    best_epoch = epoch
                    stale_epochs = 0
                    best_validation = val_metrics
                    if current_selection_key is not None:
                        best_selection_key = current_selection_key
                else:
                    stale_epochs += 1
            else:
                score = None
                improved = False

            changes = _parameter_change(model, baseline)
            if epoch == 1 and changes["changed_parameter_tensors"] == 0:
                raise RuntimeError("No backbone weight changed after the first optimizer steps")
            row = {
                "epoch": epoch,
                "training_loss": float(np.mean(losses)),
                "optimizer_steps_total": optimizer_steps,
                "optimizer_steps_this_epoch": optimizer_steps - steps_before_epoch,
                "micro_batches_this_epoch": batch_count,
                "gradient_accumulation_steps": accumulation_steps,
                "mixed_precision_enabled": amp_enabled,
                "effective_batch_size": int(config["batch_size"]) * accumulation_steps,
                "epoch_elapsed_seconds": time.perf_counter() - epoch_started,
                "learning_rate": float(optimizer.param_groups[0]["lr"]),
                "backbone_learning_rate": float(optimizer.param_groups[0]["lr"]),
                "arcface_head_learning_rate": float(optimizer.param_groups[1]["lr"]),
                "validation_macro_f1": (val_metrics["classification_metrics"]["macro_f1"]
                                         if val_metrics else None),
                "validation_known_identification_accuracy": (val_metrics["known_identification_accuracy"]
                                                              if val_metrics else None),
                "validation_unknown_false_accept_rate": (val_metrics["unknown_false_accept_rate"]
                                                          if val_metrics else None),
                "validation_threshold": (val_metrics["threshold"] if val_metrics else None),
                "validation_known_false_reject_rate": (val_metrics["known_false_reject_rate"] if val_metrics else None),
                "validation_selection_key": (list(current_selection_key) if val_metrics and current_selection_key is not None else None),
                "selected_as_best": bool(improved),
            }
            history.append(row)
            write_csv(log_dir / f"{run_id}_epochs.csv", history)
            print(json.dumps({
                "state": "EPOCH_COMPLETE", "run_id": run_id, "epoch": epoch,
                "training_loss": row["training_loss"], "optimizer_steps_total": optimizer_steps,
                "validation_macro_f1": row["validation_macro_f1"],
                "known_accuracy": row["validation_known_identification_accuracy"],
                "far": row["validation_unknown_false_accept_rate"],
                "learning_rate": row["learning_rate"],
            }, ensure_ascii=False), flush=True)
            changes = _parameter_change(model, baseline)
            if changes["changed_parameter_tensors"] == 0:
                raise RuntimeError("Backbone parameters have not changed; refusing to report a fine-tuning checkpoint")
            checkpoint_payload = {
                "project": "PBL4_ArcFace_Training",
                "state": "FINE_TUNING_CHECKPOINT",
                "run_id": run_id,
                "experiment_run_id": experiment_run_id,
                "epoch": epoch,
                "optimizer_steps": optimizer_steps,
                "best_epoch": best_epoch,
                "best_validation_macro_f1": best_score,
                "best_validation_selection_key": (list(best_selection_key) if best_selection_key is not None else None),
                "validation_metrics": val_metrics,
                "best_validation_metrics": best_validation,
                "backbone_state_dict": model.state_dict(),
                "arcface_head_state_dict": head.state_dict(),
                "optimizer_state_dict": optimizer.state_dict(),
                "scheduler_state_dict": scheduler.state_dict(),
                "scaler_state_dict": scaler.state_dict(),
                "gradient_accumulation_steps": accumulation_steps,
                "mixed_precision_enabled": amp_enabled,
                "identity_to_index": labels,
                "source_onnx_sha256": weight_hash,
                "training_data_manifest_sha256": sha256_file(train_manifest),
                "validation_data_manifest_sha256": sha256_file(validation_manifest),
                "source_weight_import": import_metadata,
                "parameter_change_summary": changes,
                "trainable_parameter_names": trainable_names,
                "training_config": config,
                "seed": int(config["seed"]),
                "rng_state": capture_training_rng_state(),
                "history": history,
            }
            save_checkpoint_atomic(checkpoint_dir / "latest.pt", checkpoint_payload)
            if improved or not (checkpoint_dir / "best.pt").exists():
                save_checkpoint_atomic(checkpoint_dir / "best.pt", checkpoint_payload)
            if patience > 0 and stale_epochs >= patience:
                break
        if _parameter_change(model, baseline)["changed_parameter_tensors"] == 0:
            raise RuntimeError("Training finished without changing backbone weights")
    except torch.cuda.OutOfMemoryError as exc:
        raise RuntimeError("CUDA ran out of memory. Lower batch_size or train fewer layers, then resume from latest.pt") from exc
    except RuntimeError as exc:
        if "out of memory" in str(exc).lower():
            raise RuntimeError("Model ran out of memory. Lower batch_size or train fewer layers, then resume from latest.pt") from exc
        raise

    summary = {
        "state": "FINE_TUNING_COMPLETED",
        "run_id": run_id,
        "experiment_run_id": experiment_run_id,
        "config_path": str(config_path),
        "config_sha256": sha256_file(config_path),
        "seed": int(config["seed"]),
        "runtime": environment_report(),
        "device_used": str(device),
        "identity_count": len(labels),
        "training_image_count": len(train_rows),
        "validation_row_count": len(validation_rows),
        "optimizer_steps": optimizer_steps,
        "gradient_accumulation_steps": accumulation_steps,
        "mixed_precision_enabled": amp_enabled,
        "effective_batch_size": int(config["batch_size"]) * accumulation_steps,
        "training_elapsed_seconds": time.perf_counter() - training_started,
        "cpu_threads": torch.get_num_threads() if device.type == "cpu" else None,
        "selected_epoch": best_epoch,
        "backbone_learning_rate": backbone_lr,
        "arcface_head_learning_rate": head_lr,
        "trainable_parameter_names": trainable_names,
        "trainable_parameter_count": sum(parameter.numel() for parameter in model.parameters()
                                          if parameter.requires_grad),
        "selected_validation_metrics": best_validation,
        "model_selection_policy": config.get("model_selection_policy", "macro_f1"),
        "best_validation_selection_key": (list(best_selection_key) if best_selection_key is not None else None),
        "checkpoint_best": str((checkpoint_dir / "best.pt").resolve()),
        "checkpoint_latest": str((checkpoint_dir / "latest.pt").resolve()),
        "source_onnx_sha256": weight_hash,
        "parameter_change_summary": _parameter_change(model, baseline),
        "history": history,
        "training_was_run_on_real_data": True,
    }
    write_json_atomic(metric_dir / f"{run_id}_training.json", summary)
    _plot_history(history, chart_dir / f"{run_id}_loss.png",
                  chart_dir / f"{run_id}_validation.png")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Fine-tune verified Buffalo L IResNet-50 with ArcFace loss")
    parser.add_argument("--config", type=Path, default=ROOT / "configs/train.yaml")
    args = parser.parse_args()
    train(args.config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
