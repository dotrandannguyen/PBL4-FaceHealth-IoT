from pathlib import Path

from scripts.generate_report import junit_counts, summarize


def test_junit_counts_aggregates_testsuites_children(tmp_path: Path):
    report = tmp_path / "pytest.xml"
    report.write_text(
        "<testsuites tests=\"3\" failures=\"1\" errors=\"0\" skipped=\"1\">"
        "<testsuite tests=\"2\" failures=\"1\" errors=\"0\" skipped=\"0\"/>"
        "<testsuite tests=\"1\" failures=\"0\" errors=\"0\" skipped=\"1\"/>"
        "</testsuites>", encoding="utf-8"
    )
    assert junit_counts(report) == {"tests": 3, "failures": 1, "errors": 0, "skipped": 1}


def test_junit_counts_accepts_single_testsuite_root(tmp_path: Path):
    report = tmp_path / "pytest.xml"
    report.write_text(
        "<testsuite tests=\"4\" failures=\"0\" errors=\"1\" skipped=\"2\"/>",
        encoding="utf-8"
    )
    assert junit_counts(report) == {"tests": 4, "failures": 0, "errors": 1, "skipped": 2}


def test_report_metrics_separate_no_decisions_and_use_probe_denominators():
    result = summarize({
        "predictions": [
            {"truth": "known-a", "prediction": "known-a", "best_identity": "known-a"},
            {"truth": "known-b", "prediction": "UNKNOWN", "best_identity": "known-b"},
            {"truth": "known-c", "prediction": "known-a", "best_identity": "known-a"},
            {"truth": "known-d", "prediction": "NO_DECISION", "best_identity": None},
            {"truth": "UNKNOWN", "prediction": "known-a", "best_identity": "known-a"},
            {"truth": "UNKNOWN", "prediction": "UNKNOWN", "best_identity": "known-a"},
            {"truth": "UNKNOWN", "prediction": "NO_DECISION", "best_identity": None},
        ]
    })
    assert result["far"] == 1 / 3
    assert result["reject_rate"] == 1 / 3
    assert result["frr"] == 1 / 4
    assert result["wrong_rate"] == 1 / 4
    assert result["nd"] == 2
    assert result["open"] == 2 / 7
