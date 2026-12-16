from __future__ import annotations

from pathlib import Path
import sys
import unittest

import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.training.optimization import accumulation_window_sample_count, weighted_mean_microbatch_loss


class GradientAccumulationTests(unittest.TestCase):
    def test_window_counts_include_short_final_batch(self):
        counts = [accumulation_window_sample_count(5, 2, 3, index, 2)
                  for index in (1, 2, 3)]
        self.assertEqual(counts, [(4, False), (4, True), (1, True)])

    def test_weighted_microbatch_gradients_match_full_batch_mean(self):
        full = torch.nn.Linear(1, 1, bias=False)
        accumulated = torch.nn.Linear(1, 1, bias=False)
        with torch.no_grad():
            full.weight.fill_(0.25)
            accumulated.weight.copy_(full.weight)
        inputs = torch.tensor([[1.0], [2.0], [3.0]])
        target = torch.tensor([[0.0], [1.0], [0.5]])
        full_loss = torch.nn.functional.mse_loss(full(inputs), target)
        full_loss.backward()
        for start, end in ((0, 2), (2, 3)):
            loss = torch.nn.functional.mse_loss(accumulated(inputs[start:end]), target[start:end])
            weighted_mean_microbatch_loss(loss, end-start, len(inputs)).backward()
        self.assertTrue(torch.allclose(full.weight.grad, accumulated.weight.grad, atol=1e-7, rtol=1e-7))


if __name__ == '__main__':
    unittest.main()
