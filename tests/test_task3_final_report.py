from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from bridge.task3_final_report import BATCH_D_FILES, NUMERICAL_TOLERANCE, run_batch_e

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results" / "task3"


@pytest.fixture(scope="session")
def final_report_result():
    return run_batch_e(ROOT)


def _csv(name: str) -> list[dict[str, str]]:
    with (RESULTS / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _json(name: str):
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def test_batch_d_formal_files_are_read_only_and_frequency_hashes_unchanged(final_report_result) -> None:
    audit = final_report_result["audit"]
    assert audit["batch_d_file_hashes_before"] == audit["batch_d_file_hashes_after"]
    assert set(audit["batch_d_file_hashes_before"]) == set(BATCH_D_FILES)
    assert audit["batch_d_frequencies_hz"] == pytest.approx([
        6.663961104104659,
        6.691778332179082,
        8.919306671254873,
        9.769640004398978,
        10.019342247703111,
    ], abs=1.0e-15)
    assert audit["final_negative_eigenvalue_count"] == 0
    assert audit["final_numerical_zero_mode_count"] == 0


def test_final_mode_classification_covers_first_five_and_mode_1_2_not_near_root(
    final_report_result,
) -> None:
    rows = _csv("final_mode_classification.csv")
    assert [int(row["mode"]) for row in rows] == [1, 2, 3, 4, 5]
    for row in rows:
        assert row["primary_classification"]
        assert row["secondary_classification"]
        assert row["classification_confidence"] in {"low", "medium", "high"}
        evidence = json.loads(row["classification_evidence"])
        assert {"translation_mass_ratios", "energy_components", "node_25_components"} <= set(evidence)
    mode12 = final_report_result["audit"]["final_mode_1_2_audit"]
    assert mode12["relative_frequency_gap"] == pytest.approx(0.004156926110456624)
    assert mode12["relative_frequency_gap"] > mode12["near_root_threshold"] == 1.0e-3
    assert mode12["near_root"] is False
    assert 0.0 <= mode12["translation_MAC_1_2"] <= 1.0
    assert mode12["mode_1_dominant_translation"]
    assert mode12["mode_2_dominant_translation"]
    assert mode12["mode_1_energy"] != mode12["mode_2_energy"]


def test_m1_matrix_and_modal_gates_use_same_solver_conventions(final_report_result) -> None:
    audit = final_report_result["audit"]
    m1 = audit["m1_matrix_audit"]
    assert m1["Kff_shape"] == m1["Mff_shape"]
    assert m1["Kff_symmetry_relative"] <= 1.0e-12
    assert m1["Mff_symmetry_relative"] <= 1.0e-12
    assert m1["Kff_minimum_eigenvalue"] > 0.0
    assert m1["Mff_minimum_eigenvalue"] > 0.0
    assert m1["zero_mass_dof_count"] == 0
    assert audit["m1_negative_eigenvalue_count"] == 0
    assert audit["m1_numerical_zero_mode_count"] == 0
    assert audit["m1_candidate_count"] == 15
    assert audit["m1_retained_physical_mode_count"] == 5
    assert m1["physical_member_mass_kg"] == pytest.approx(3697.3522012636263)
    versions = audit["shared_algorithm_versions"]
    assert versions["solver"] == "solve_symmetric_modes"
    assert versions["normalization"] == "phiT_M_phi_equals_1"
    assert versions["eigenvalue_filter"] == "relative_spectral_scale"
    assert versions["classification"] == "task3-batch-e-classification-v1"
    assert m1["maximum_relative_residual"] <= 1.0e-9
    assert m1["maximum_mass_normalization_error"] <= 1.0e-12
    assert m1["maximum_mass_orthogonality_error"] <= 1.0e-8
    assert m1["maximum_stiffness_orthogonality_error"] <= 1.0e-8


def test_m1_participation_uses_directional_free_mass_and_stays_physical(
    final_report_result,
) -> None:
    rows = _csv("m1_modal_participation.csv")
    assert len(rows) == 45
    by_direction: dict[str, list[float]] = {"UX": [], "UY": [], "UZ": []}
    for row in rows:
        effective = float(row["effective_modal_mass_kg"])
        ratio = float(row["effective_modal_mass_ratio"])
        cumulative = float(row["cumulative_mass_ratio"])
        denominator = float(row["directional_free_mass_kg"])
        assert effective >= -NUMERICAL_TOLERANCE
        assert -NUMERICAL_TOLERANCE <= ratio <= 1.0 + NUMERICAL_TOLERANCE
        assert -NUMERICAL_TOLERANCE <= cumulative <= 1.0 + NUMERICAL_TOLERANCE
        assert ratio == pytest.approx(effective / denominator)
        by_direction[row["direction"]].append(cumulative)
    for values in by_direction.values():
        assert all(values[index] + NUMERICAL_TOLERANCE >= values[index - 1] for index in range(1, len(values)))
    assert final_report_result["audit"]["participation_denominator"] == "direction_specific_rT_Mff_r"


def test_translation_mac_alignment_pairing_and_frequency_change(final_report_result) -> None:
    mac_rows = _csv("modal_mac_comparison.csv")
    pair_rows = _csv("modal_pairing.csv")
    assert len(mac_rows) == 225
    assert len(pair_rows) == 5
    assert {row["MAC_type"] for row in mac_rows} == {"common_translation_UX_UY_UZ"}
    assert {row["dof_alignment_rule"] for row in mac_rows} == {"common_node_id_then_UX_UY_UZ"}
    assert {int(row["common_translation_dof_count"]) for row in mac_rows} == {87}
    for row in mac_rows:
        assert -NUMERICAL_TOLERANCE <= float(row["MAC"]) <= 1.0 + NUMERICAL_TOLERANCE
    assert len({row["optimized_mode"] for row in pair_rows}) == len(pair_rows)
    assert any(row["pairing_status"] == "paired_shared_baseline" for row in pair_rows)
    assert any(row["pairing_confidence"] in {"low", "medium"} for row in pair_rows)
    mode5 = next(row for row in pair_rows if row["optimized_mode"] == "5")
    assert mode5["baseline_mode"] == "3"
    assert float(mode5["MAC"]) > 0.80
    assert mode5["reliable_frequency_change"] == "False"
    for row in pair_rows:
        baseline = float(row["baseline_frequency_hz"])
        optimized = float(row["optimized_frequency_hz"])
        expected = (optimized - baseline) / baseline * 100.0
        assert float(row["frequency_change_percent"]) == pytest.approx(expected)
        evidence = json.loads(row["pairing_evidence"])
        assert evidence["not_frequency_only"] is True
        assert evidence["best_15x15_candidate"] is True
        assert evidence["translation_dof_labels"][0] == ["1", "UX"]
    assert final_report_result["audit"]["mac_rule"]["full_dof_mac_computed"] is False


def test_csv_json_report_are_consistent_and_frozen_hashes_stable(final_report_result) -> None:
    audit = _json("task3_final_audit.json")
    assert audit["status"] == "pass"
    assert audit["mode_classification_performed"] is True
    assert audit["task1_comparison_performed"] is True
    assert audit["batch_d_file_hashes_before"] == audit["batch_d_file_hashes_after"]
    assert audit["task2_and_batch_abcd_frozen_hashes"] == final_report_result["audit"][
        "task2_and_batch_abcd_frozen_hashes"
    ]
    report = (ROOT / "docs" / "TASK3_MODAL_REPORT.md").read_text(encoding="utf-8")
    for row in _csv("final_mode_classification.csv"):
        assert f"{float(row['frequency_hz']):.12f}" in report
        assert row["primary_classification"] in report
    for row in _csv("m1_modal_frequencies.csv"):
        assert f"{float(row['frequency_hz']):.12f}" in report
    for row in _csv("modal_pairing.csv"):
        assert row["baseline_classification"] in report
        assert row["optimized_classification"] in report
