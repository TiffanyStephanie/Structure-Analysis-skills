from __future__ import annotations

import csv
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _git(*args: str) -> str:
    result = subprocess.run(
        ["git", "-c", "safe.directory=E:/HOMEWORK_FOR_TEACHER_YAO/nianyuwan_bridge_codex_pack_v2", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def _json(path: str):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def _csv(path: str) -> list[dict[str, str]]:
    with (ROOT / path).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def test_final_tags_point_to_approved_commits() -> None:
    assert _git("rev-parse", "task2-final-topology") == "8424563ecdca38267ba3a0db3e1d44be0afe8bab"
    assert _git("rev-parse", "task3-final-modal") == "c8e1adc2d29a6c34fe74f6ea443de5ffb954e075"
    assert _git("rev-parse", "task1-baseline-m1") == "7cf80541d7877243720f1b6744ce71fc220562d8"


def test_final_project_summary_matches_task_reports_and_results() -> None:
    summary = _json("results/final/project_summary.json")
    task1 = _json("results/task1/final_audit.json")
    task2 = _json("results/task2/final/final_audit.json")
    task3 = _json("results/task3/task3_final_audit.json")
    assert summary["task1"]["M_Task1_kg"] == pytest.approx(task1["M_Task1_kg"])
    assert summary["task2"]["active_members"] == 86
    assert summary["task2"]["M_topology_kg"] == pytest.approx(task2["M_topology_kg"])
    assert summary["task2"]["total_reduction_percent"] == pytest.approx(task2["total_reduction_percent"])
    assert summary["task3"]["final_frequencies_hz"] == pytest.approx(task3["batch_d_frequencies_hz"])
    assert summary["task2"]["final_deleted_members"] == [17, 19, 22, 24, 41, 43, 46, 48]


def test_task3_classification_pairing_and_reports_are_consistent() -> None:
    summary = _json("results/final/project_summary.json")
    final_classes = _csv("results/task3/final_mode_classification.csv")
    pairings = _csv("results/task3/modal_pairing.csv")
    final_report = (ROOT / "docs/FINAL_PROJECT_REPORT.md").read_text(encoding="utf-8")
    task3_report = (ROOT / "docs/TASK3_MODAL_REPORT.md").read_text(encoding="utf-8")
    assert [row["classification"] for row in summary["task3"]["mode_classification"]] == [
        row["primary_classification"] for row in final_classes
    ]
    assert len(pairings) == 5
    reliable = [row for row in pairings if row["reliable_frequency_change"] == "True"]
    shared = [row for row in pairings if row["pairing_status"] == "paired_shared_baseline"]
    assert {(row["baseline_mode"], row["optimized_mode"]) for row in reliable} == {
        ("1", "1"),
        ("2", "2"),
        ("6", "4"),
    }
    assert {(row["baseline_mode"], row["optimized_mode"]) for row in shared} == {
        ("3", "3"),
        ("3", "5"),
    }
    for freq in summary["task3"]["final_frequencies_hz"]:
        assert f"{freq:.12f}" in final_report
        assert f"{freq:.12f}" in task3_report
    assert "paired_shared_baseline" in final_report
    assert "paired_shared_baseline" in task3_report


def test_frozen_artifact_hashes_preserve_task_hashes() -> None:
    frozen = _json("results/final/frozen_artifacts.json")
    task3 = _json("results/task3/task3_final_audit.json")
    assert frozen["batch_d_formal_result_hashes_before"] == frozen["batch_d_formal_result_hashes_after"]
    assert task3["batch_d_file_hashes_before"] == task3["batch_d_file_hashes_after"]
    assert frozen["task3_final_hashes"] == task3["task2_and_batch_abcd_frozen_hashes"]


def test_final_key_results_csv_contains_required_summary_rows() -> None:
    rows = _csv("results/final/key_results.csv")
    keys = {(row["category"], row["metric"]) for row in rows}
    assert ("Task1", "M_Task1") in keys
    assert ("Task2", "M_topology") in keys
    assert ("Task2", "total_reduction_percent") in keys
    for mode in range(1, 6):
        assert ("Task3", f"frequency_mode_{mode}") in keys
        assert ("Task3", f"mode_{mode}_classification") in keys
