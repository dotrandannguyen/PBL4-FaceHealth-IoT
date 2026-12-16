from pathlib import Path
import tempfile
import sys
import unittest

import torch
import torch.nn.functional as F

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.model.arcface import ArcFaceHead
from src.model.iresnet import FoldedIResNet50, l2_normalize
from src.utils.checkpoint import save_checkpoint_atomic


class ModelTests(unittest.TestCase):
    def test_backbone_returns_512d_and_normalizes(self):
        torch.set_num_threads(2)
        model = FoldedIResNet50().eval()
        with torch.inference_mode():
            embeddings = model(torch.zeros(1, 3, 112, 112))
            normalized = l2_normalize(embeddings)
        self.assertEqual(tuple(embeddings.shape), (1, 512))
        self.assertTrue(torch.allclose(torch.linalg.vector_norm(normalized, dim=1), torch.ones(1), atol=1e-6))
        with self.assertRaises(ValueError):
            model(torch.zeros(1, 3, 96, 96))

    def test_arcface_loss_backpropagates_and_updates_head(self):
        torch.manual_seed(11)
        embeddings = torch.randn(4, 512, requires_grad=True)
        labels = torch.tensor([0, 0, 1, 1], dtype=torch.long)
        head = ArcFaceHead(512, 2)
        before = head.weight.detach().clone()
        optimizer = torch.optim.SGD([embeddings, *head.parameters()], lr=0.001)
        loss = F.cross_entropy(head(embeddings, labels), labels)
        loss.backward()
        self.assertTrue(torch.isfinite(loss))
        self.assertIsNotNone(embeddings.grad)
        optimizer.step()
        self.assertFalse(torch.equal(before, head.weight.detach()))

    def test_real_backbone_state_checkpoint_round_trip_is_technical_only(self):
        torch.set_num_threads(2)
        first = FoldedIResNet50().eval()
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "technical_state.pt"
            save_checkpoint_atomic(path, {
                "state": "TECHNICAL_TEST_ONLY_NOT_TRAINED",
                "backbone_state_dict": first.state_dict(),
            })
            loaded = torch.load(path, map_location="cpu", weights_only=False)
            second = FoldedIResNet50().eval()
            second.load_state_dict(loaded["backbone_state_dict"], strict=True)
            self.assertTrue(torch.equal(first.fc.bias, second.fc.bias))
            self.assertTrue(torch.equal(first.layer4[2].conv2.weight,
                                        second.layer4[2].conv2.weight))


if __name__ == "__main__":
    unittest.main()
