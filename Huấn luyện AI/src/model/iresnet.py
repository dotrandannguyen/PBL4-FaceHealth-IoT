"""Trainable IResNet-50 matching the inference graph in Buffalo L ONNX.

InsightFace exports its IResNet backbone with several Conv+BatchNorm pairs
folded into biased convolutions. The folded blocks below preserve that exact
inference function and keep those convolution weights differentiable. Remaining
BatchNorm layers, PReLUs, residual branches and the 512D projection retain the
official IResNet layout. See reports/02_weight_compatibility.md.
"""

from __future__ import annotations

import torch
from torch import nn
import torch.nn.functional as F


class IBasicBlock(nn.Module):
    expansion = 1

    def __init__(self, inplanes: int, planes: int, stride: int = 1):
        super().__init__()
        self.bn1 = nn.BatchNorm2d(inplanes, eps=1e-5)
        self.conv1 = nn.Conv2d(inplanes, planes, kernel_size=3, stride=1,
                               padding=1, bias=True)
        # The ONNX graph has folded these inference BatchNorms into Conv2d.
        self.bn2 = nn.Identity()
        self.prelu = nn.PReLU(planes)
        self.conv2 = nn.Conv2d(planes, planes, kernel_size=3, stride=stride,
                               padding=1, bias=True)
        self.bn3 = nn.Identity()
        self.downsample = None
        if stride != 1 or inplanes != planes:
            self.downsample = nn.Sequential(
                nn.Conv2d(inplanes, planes, kernel_size=1, stride=stride, bias=True),
                nn.Identity(),
            )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        identity = x
        out = self.bn1(x)
        out = self.conv1(out)
        out = self.bn2(out)
        out = self.prelu(out)
        out = self.conv2(out)
        out = self.bn3(out)
        if self.downsample is not None:
            identity = self.downsample(x)
        return out + identity


class FoldedIResNet50(nn.Module):
    """Buffalo L's IResNet-50 as a trainable, BN-folded PyTorch backbone."""

    def __init__(self, num_features: int = 512):
        super().__init__()
        self.inplanes = 64
        self.conv1 = nn.Conv2d(3, 64, kernel_size=3, stride=1, padding=1, bias=True)
        self.bn1 = nn.Identity()  # folded into conv1 in w600k_r50.onnx
        self.prelu = nn.PReLU(64)
        self.layer1 = self._make_layer(64, 3, stride=2)
        self.layer2 = self._make_layer(128, 4, stride=2)
        self.layer3 = self._make_layer(256, 14, stride=2)
        self.layer4 = self._make_layer(512, 3, stride=2)
        self.bn2 = nn.BatchNorm2d(512, eps=1e-5)
        self.dropout = nn.Dropout(p=0.0, inplace=True)
        self.fc = nn.Linear(512 * 7 * 7, num_features)
        self.features = nn.BatchNorm1d(num_features, eps=1e-5)
        nn.init.constant_(self.features.weight, 1.0)
        self.features.weight.requires_grad_(False)

    def _make_layer(self, planes: int, blocks: int, stride: int) -> nn.Sequential:
        layers = [IBasicBlock(self.inplanes, planes, stride)]
        self.inplanes = planes
        layers.extend(IBasicBlock(self.inplanes, planes) for _ in range(1, blocks))
        return nn.Sequential(*layers)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if not torch.onnx.is_in_onnx_export() and (x.ndim != 4 or x.shape[1:] != (3, 112, 112)):
            raise ValueError(f"Expected NCHW input (N,3,112,112), received {tuple(x.shape)}")
        x = self.conv1(x)
        x = self.bn1(x)
        x = self.prelu(x)
        x = self.layer1(x)
        x = self.layer2(x)
        x = self.layer3(x)
        x = self.layer4(x)
        x = self.bn2(x)
        x = torch.flatten(x, 1)
        x = self.dropout(x)
        x = self.fc(x)
        return self.features(x)


def l2_normalize(embeddings: torch.Tensor, eps: float = 1e-12) -> torch.Tensor:
    if embeddings.ndim != 2 or embeddings.shape[1] != 512:
        raise ValueError(f"Expected (N,512) embeddings, received {tuple(embeddings.shape)}")
    if not torch.isfinite(embeddings).all():
        raise ValueError("Embedding contains NaN or Inf")
    norms = torch.linalg.vector_norm(embeddings, ord=2, dim=1, keepdim=True)
    if torch.any(norms <= eps):
        raise ValueError("Embedding has zero norm")
    return F.normalize(embeddings, p=2, dim=1, eps=eps)
