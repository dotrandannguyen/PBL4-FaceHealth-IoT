"""Fine-tune MobileViT-v2 on GPU (RTX 2050) using clean subject-disjoint crops."""

from __future__ import annotations

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import random
import time

import numpy as np
import onnx
from PIL import Image
import timm
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler
from torchvision import transforms

V2_RUN_DIR = Path(__file__).resolve().parents[2] / ".pbl4-run" / "ai2-v2"
BASE_CKPT = V2_RUN_DIR / "mosesb" / "best_model.pt"
FT_ROOT = V2_RUN_DIR / "finetuned"
DATA_ROOT = FT_ROOT / "data"
CROPS_DIR = DATA_ROOT / "crops"

CLASS_TO_IDX = {"Fatigue": 0, "Normal": 1}  # Matches mosesb: 0=Drowsy, 1=Non Drowsy


class RandomBacklightHaze:
    """Simulate window backlight glare, haze, and gamma shifts seen on indoor webcams."""

    def __init__(self, p: float = 0.45):
        self.p = p

    def __call__(self, img: Image.Image) -> Image.Image:
        if random.random() >= self.p:
            return img
        arr = np.asarray(img, dtype=np.float32) / 255.0
        h, w = arr.shape[:2]
        gamma = random.uniform(0.75, 1.35)
        arr = np.power(np.clip(arr, 1e-4, 1.0), gamma)

        # Add uniform veil + directional glare gradient from a random edge/corner
        veil = random.uniform(0.05, 0.22)
        side = random.choice(("left", "right", "top", "none"))
        if side == "left":
            grad = np.linspace(1.0, 0.0, w, dtype=np.float32)[None, :, None]
        elif side == "right":
            grad = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :, None]
        elif side == "top":
            grad = np.linspace(1.0, 0.0, h, dtype=np.float32)[:, None, None]
        else:
            grad = np.zeros((1, 1, 1), dtype=np.float32)
        glare = random.uniform(0.10, 0.30) * np.power(grad, 1.6)
        alpha = np.clip(veil + glare, 0.0, 0.48)
        out = arr * (1.0 - alpha) + alpha
        return Image.fromarray((np.clip(out, 0.0, 1.0) * 255.0).astype(np.uint8))


class CropDataset(Dataset):
    def __init__(self, rows: list[dict], transform):
        self.rows = rows
        self.transform = transform

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, idx):
        row = self.rows[idx]
        img = Image.open(CROPS_DIR / row["crop_path"]).convert("RGB")
        return self.transform(img), CLASS_TO_IDX[row["label"]]


def _roc_auc_binary(y_true_pos1: np.ndarray, scores: np.ndarray) -> float:
    pos = scores[y_true_pos1 == 1]
    neg = scores[y_true_pos1 == 0]
    if len(pos) == 0 or len(neg) == 0:
        return 0.5
    diff = pos[:, None] - neg[None, :]
    return float((np.sum(diff > 0) + 0.5 * np.sum(diff == 0)) / (len(pos) * len(neg)))


@torch.no_grad()
def evaluate_loader(model: nn.Module, loader: DataLoader, device: torch.device) -> dict:
    model.eval()
    probs_f, targets_f = [], []
    for x, y in loader:
        x = x.to(device, non_blocking=True)
        with torch.amp.autocast("cuda"):
            logits = model(x)
            probs = torch.softmax(logits.float(), dim=1)[:, 0]  # class 0 = Fatigue
        probs_f.append(probs.cpu().numpy())
        targets_f.append((y.numpy() == 0).astype(np.int64))
    p = np.concatenate(probs_f)
    y_true = np.concatenate(targets_f)
    pred = (p >= 0.50).astype(np.int64)
    tp = int(np.sum((pred == 1) & (y_true == 1)))
    fn = int(np.sum((pred == 0) & (y_true == 1)))
    fp = int(np.sum((pred == 1) & (y_true == 0)))
    tn = int(np.sum((pred == 0) & (y_true == 0)))
    rec_f = tp / max(1, tp + fn)
    spec = tn / max(1, tn + fp)
    return {
        "accuracy": float((tp + tn) / max(1, len(y_true))),
        "balanced_accuracy": float(0.5 * (rec_f + spec)),
        "recall_fatigue": float(rec_f),
        "fpr": float(fp / max(1, fp + tn)),
        "roc_auc": _roc_auc_binary(y_true, p),
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
    }


def make_sampler(train_rows: list[dict]) -> WeightedRandomSampler:
    lbl_subj_counts = Counter((r["label"], r["subject_id"]) for r in train_rows)
    weights = []
    for r in train_rows:
        # Equal weight per class, and cap rare-subject upweighting at min count 5
        n_subjs = len({x["subject_id"] for x in train_rows if x["label"] == r["label"]})
        w = 1.0 / (n_subjs * max(5, lbl_subj_counts[(r["label"], r["subject_id"])]))
        weights.append(w)
    return WeightedRandomSampler(weights, num_samples=len(train_rows), replacement=True)


def set_backbone_trainable(model: nn.Module, train_all: bool):
    for name, param in model.named_parameters():
        if train_all:
            param.requires_grad = True
        else:
            param.requires_grad = name.startswith(("head.", "stages.4."))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--patience", type=int, default=3)
    args = parser.parse_args()

    if not torch.cuda.is_available():
        raise SystemExit("CUDA GPU is required for fine-tuning but torch.cuda.is_available() is False")
    device = torch.device("cuda")
    print(f"Using GPU: {torch.cuda.get_device_name(0)}", flush=True)

    random.seed(42)
    np.random.seed(42)
    torch.manual_seed(42)
    torch.cuda.manual_seed_all(42)

    with (DATA_ROOT / "manifest.csv").open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    train_rows = [r for r in rows if r["split"] == "train"]
    val_rows = [r for r in rows if r["split"] == "val"]
    test_rows = [r for r in rows if r["split"] == "test"]
    print(f"Splits: train={len(train_rows)}, val={len(val_rows)}, test={len(test_rows)}", flush=True)

    mean, std = [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]
    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(224, scale=(0.82, 1.0)),
        transforms.RandomHorizontalFlip(0.5),
        transforms.RandomRotation(15),
        transforms.ColorJitter(0.35, 0.35, 0.25, 0.05),
        RandomBacklightHaze(p=0.45),
        transforms.RandomApply([transforms.GaussianBlur(3, sigma=(0.3, 1.2))], p=0.35),
        transforms.ToTensor(),
        transforms.Normalize(mean, std),
        transforms.RandomErasing(p=0.20, scale=(0.02, 0.12)),
    ])
    eval_tf = transforms.Compose([
        transforms.Resize((224, 224)),
        transforms.ToTensor(),
        transforms.Normalize(mean, std),
    ])

    train_loader = DataLoader(
        CropDataset(train_rows, train_tf), batch_size=args.batch_size,
        sampler=make_sampler(train_rows), num_workers=2, pin_memory=True,
    )
    val_loader = DataLoader(CropDataset(val_rows, eval_tf), batch_size=args.batch_size, shuffle=False, num_workers=2)
    test_loader = DataLoader(CropDataset(test_rows, eval_tf), batch_size=args.batch_size, shuffle=False, num_workers=2)

    model = timm.create_model("mobilevitv2_200", pretrained=False, num_classes=2)
    model.load_state_dict(torch.load(BASE_CKPT, map_location="cpu", weights_only=False), strict=True)
    model.to(device)

    criterion = nn.CrossEntropyLoss(label_smoothing=0.05)
    scaler = torch.amp.GradScaler("cuda")

    val0 = evaluate_loader(model, val_loader, device)
    test0 = evaluate_loader(model, test_loader, device)
    print(f"Epoch 00 (base) | Val BalAcc={val0['balanced_accuracy']:.2%} AUC={val0['roc_auc']:.3f} FPR={val0['fpr']:.2%} | "
          f"Test BalAcc={test0['balanced_accuracy']:.2%} AUC={test0['roc_auc']:.3f}", flush=True)

    best_key = (val0["balanced_accuracy"], val0["roc_auc"])
    best_ckpt = FT_ROOT / "best_ft.pt"
    torch.save(model.state_dict(), best_ckpt)

    history = [{"epoch": 0, "train_loss": None, "val": val0, "test": test0}]
    stale = 0
    optimizer = None
    scheduler = None

    for epoch in range(1, args.epochs + 1):
        t0 = time.perf_counter()
        if epoch == 1:
            set_backbone_trainable(model, train_all=False)
            optimizer = torch.optim.AdamW(filter(lambda p: p.requires_grad, model.parameters()), lr=1e-4, weight_decay=1e-2)
            scheduler = None
        elif epoch == 3:
            set_backbone_trainable(model, train_all=True)
            optimizer = torch.optim.AdamW(model.parameters(), lr=2e-5, weight_decay=1e-2)
            scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, args.epochs - 2))

        model.train()
        total_loss, n_seen = 0.0, 0
        for x, y in train_loader:
            x = x.to(device, non_blocking=True)
            y = y.to(device, non_blocking=True)
            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast("cuda"):
                loss = criterion(model(x), y)
            scaler.scale(loss).backward()
            scaler.step(optimizer)
            scaler.update()
            total_loss += float(loss.item()) * len(y)
            n_seen += len(y)
        if scheduler is not None:
            scheduler.step()

        val_m = evaluate_loader(model, val_loader, device)
        test_m = evaluate_loader(model, test_loader, device)
        train_loss = total_loss / max(1, n_seen)
        elapsed = time.perf_counter() - t0
        print(f"Epoch {epoch:02d} ({elapsed:.1f}s) | loss={train_loss:.4f} | "
              f"Val BalAcc={val_m['balanced_accuracy']:.2%} RecF={val_m['recall_fatigue']:.2%} FPR={val_m['fpr']:.2%} AUC={val_m['roc_auc']:.3f} | "
              f"Test BalAcc={test_m['balanced_accuracy']:.2%} AUC={test_m['roc_auc']:.3f}", flush=True)
        history.append({"epoch": epoch, "train_loss": round(train_loss, 5), "val": val_m, "test": test_m})

        key = (val_m["balanced_accuracy"], val_m["roc_auc"])
        if key > best_key:
            best_key = key
            torch.save(model.state_dict(), best_ckpt)
            stale = 0
            print(f"  -> Saved new best checkpoint (Val BalAcc={val_m['balanced_accuracy']:.2%})", flush=True)
        else:
            stale += 1
            if epoch >= 4 and stale >= args.patience:
                print(f"Early stopping at epoch {epoch} (patience={args.patience})", flush=True)
                break

    # Export best checkpoint to ONNX on CPU
    model.cpu()
    model.load_state_dict(torch.load(best_ckpt, map_location="cpu", weights_only=False), strict=True)
    model.eval()
    dummy = torch.randn(1, 3, 224, 224)
    with torch.no_grad():
        pt_out = model(dummy).numpy()

    onnx_path = FT_ROOT / "drowsiness_mobilevitv2_ft.onnx"
    torch.onnx.export(
        model, dummy, str(onnx_path),
        input_names=["input"], output_names=["logits"],
        dynamic_axes={"input": {0: "batch"}, "logits": {0: "batch"}},
        opset_version=17, dynamo=False,
    )
    onnx.checker.check_model(onnx.load(str(onnx_path)))
    np.savez(FT_ROOT / "onnx_parity_ref_ft.npz", x=dummy.numpy(), pt_out=pt_out)
    (FT_ROOT / "train_history.json").write_text(json.dumps(history, indent=2), encoding="utf-8")
    print(f"Exported ONNX: {onnx_path} ({onnx_path.stat().st_size} bytes)", flush=True)


if __name__ == "__main__":
    main()
