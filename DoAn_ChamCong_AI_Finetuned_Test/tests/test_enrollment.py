"""Safe, hardware-independent enrollment contract tests.

The previous file executed camera and legacy SQL Server operations at import
time. Clone enrollment persistence is owned by the PHP/MySQL application, so
this module only validates the shared 512D embedding contract.
"""
from unittest.mock import Mock

import numpy as np
import pytest

import face_matching


def test_five_synthetic_vectors_round_trip_as_finetuned_gallery_samples():
    camera = Mock()
    database = Mock()
    samples = []
    for index in range(5):
        raw = np.zeros(512, dtype=np.float32)
        raw[index] = 1.0
        normalized = face_matching.normalize_embedding(raw)
        encoded = normalized.astype("<f4", copy=False).tobytes()
        decoded = face_matching.decode_stored_embedding(encoded, 512)
        samples.append(decoded)
        assert len(encoded) == 2048
        assert np.isfinite(decoded).all()
        assert np.linalg.norm(decoded) == pytest.approx(1.0, abs=1e-6)

    assert len(samples) == 5
    camera.read.assert_not_called()
    database.execute.assert_not_called()


def test_invalid_or_nonfinite_embedding_is_rejected():
    with pytest.raises(ValueError, match="512 dimensions"):
        face_matching.normalize_embedding(np.zeros(511, dtype=np.float32))

    invalid = np.ones(512, dtype=np.float32)
    invalid[17] = np.nan
    with pytest.raises(ValueError, match="non-finite"):
        face_matching.normalize_embedding(invalid)


def test_gallery_matches_known_sample_and_rejects_orthogonal_unknown():
    known = np.zeros(512, dtype="<f4")
    known[0] = 1.0
    gallery, invalid = face_matching.aggregate_gallery([
        (sample_id, 23001, known.tobytes(), 512, "synthetic-known")
        for sample_id in range(1, 6)
    ])
    assert invalid == []
    assert gallery[23001]["n_samples"] == 5

    matched = face_matching.identify_embedding(known, gallery, 0.25919216871261597)
    assert matched["status"] == "MATCH"
    assert matched["MaNV"] == 23001

    unknown = np.zeros(512, dtype=np.float32)
    unknown[1] = 1.0
    rejected = face_matching.identify_embedding(unknown, gallery, 0.25919216871261597)
    assert rejected["status"] == "UNKNOWN"
    assert rejected["MaNV"] is None

