from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIGURES = ROOT / "results" / "final" / "figures"

EXPECTED_FIGURES = {
    "topology_comparison_isometric.png",
    "topology_comparison_xz.png",
    "deleted_members_highlight.png",
    "mass_comparison.png",
    "final_modal_frequencies.png",
    "mode_01.png",
    "mode_02.png",
    "mode_03.png",
    "mode_04.png",
    "mode_05.png",
}

EXPECTED_DELETED_MEMBERS = [17, 19, 22, 24, 41, 43, 46, 48]
EXPECTED_FREQUENCIES_HZ = [
    6.663961104104659,
    6.691778332179082,
    8.919306671254873,
    9.769640004398978,
    10.019342247703111,
]


def _json(path: str) -> dict:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def _csv(path: str) -> list[dict[str, str]]:
    with (ROOT / path).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def test_final_visualization_files_exist_and_are_pngs() -> None:
    manifest = _json("results/final/figures/figure_manifest.json")
    assert set(manifest["figures"]) == EXPECTED_FIGURES
    for figure_name in EXPECTED_FIGURES:
        figure_path = FIGURES / figure_name
        assert figure_path.exists(), figure_name
        assert figure_path.stat().st_size > 1024, figure_name
        assert figure_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"), figure_name


def test_final_visualization_manifest_sources_are_frozen_files() -> None:
    manifest = _json("results/final/figures/figure_manifest.json")
    assert manifest["no_solver_rerun"] is True
    for source_group in manifest["data_sources"].values():
        for source in source_group:
            assert (ROOT / source).exists(), source


def test_visualization_mass_and_frequency_data_match_frozen_results() -> None:
    summary = _json("results/final/project_summary.json")
    task1 = _json("results/task1/final_audit.json")
    task2 = _json("results/task2/final/final_audit.json")
    frequencies = _csv("results/task3/modal_frequencies.csv")
    assert summary["task1"]["M_Task1_kg"] == pytest.approx(3697.3522012636263)
    assert summary["task1"]["M_Task1_kg"] == pytest.approx(task1["M_Task1_kg"])
    assert summary["task2"]["M_topology_kg"] == pytest.approx(3313.8659282334884)
    assert summary["task2"]["M_topology_kg"] == pytest.approx(task2["M_topology_kg"])
    assert summary["task2"]["total_reduction_percent"] == pytest.approx(10.371916223258163)
    assert [float(row["frequency_hz"]) for row in frequencies[:5]] == pytest.approx(EXPECTED_FREQUENCIES_HZ)


def test_deleted_members_and_final_report_figure_references_are_consistent() -> None:
    deleted_rows = _csv("results/task2/final/final_deleted_members.csv")
    report = (ROOT / "docs/FINAL_PROJECT_REPORT.md").read_text(encoding="utf-8")
    deleted_members = sorted(int(row["member_id"]) for row in deleted_rows)
    assert deleted_members == EXPECTED_DELETED_MEMBERS
    for figure_name in EXPECTED_FIGURES:
        assert f"../results/final/figures/{figure_name}" in report


def test_visualization_does_not_change_frozen_hash_audits() -> None:
    final_artifacts = _json("results/final/frozen_artifacts.json")
    task3_audit = _json("results/task3/task3_final_audit.json")
    assert final_artifacts["batch_d_formal_result_hashes_before"] == final_artifacts[
        "batch_d_formal_result_hashes_after"
    ]
    assert task3_audit["batch_d_file_hashes_before"] == task3_audit["batch_d_file_hashes_after"]
    assert final_artifacts["task3_final_hashes"] == task3_audit["task2_and_batch_abcd_frozen_hashes"]
