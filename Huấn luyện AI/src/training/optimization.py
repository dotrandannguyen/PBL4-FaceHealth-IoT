from __future__ import annotations

import math

import torch


def accumulation_window_sample_count(dataset_size: int, batch_size: int,
                                     batch_count: int, batch_index: int,
                                     accumulation_steps: int) -> tuple[int, bool]:
    """Return sample count and whether this microbatch ends its optimizer window.

    batch_index is one-based, matching enumerate(DataLoader, start=1). The count
    accounts for a short final batch so accumulated mean loss is unbiased.
    """
    if dataset_size < 1 or batch_size < 1 or batch_count < 1 or accumulation_steps < 1:
        raise ValueError("Dataset size, batch size, batch count and accumulation must be positive")
    if not 1 <= batch_index <= batch_count:
        raise ValueError("batch_index is outside the epoch")
    expected_count = math.ceil(dataset_size / batch_size)
    if batch_count != expected_count:
        raise ValueError("batch_count does not match dataset_size and batch_size")
    group_start_index = ((batch_index - 1) // accumulation_steps) * accumulation_steps
    group_batch_count = min(accumulation_steps, batch_count - group_start_index)
    group_samples = min(group_batch_count * batch_size,
                        dataset_size - group_start_index * batch_size)
    group_end = batch_index == group_start_index + group_batch_count
    if group_samples <= 0:
        raise RuntimeError("Accumulation window has no samples")
    return group_samples, group_end


def weighted_mean_microbatch_loss(loss: torch.Tensor, microbatch_samples: int,
                                  window_samples: int) -> torch.Tensor:
    if microbatch_samples < 1 or window_samples < microbatch_samples:
        raise ValueError("Invalid microbatch/window sample counts")
    return loss * (microbatch_samples / window_samples)
