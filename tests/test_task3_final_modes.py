import csv
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results" / "task3"


def _json(name: str):
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def _csv(name: str):
    with (RESULTS / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def test_batch_d_frozen_model_and_matrix_gates():
    audit = _json("modal_d_audit.json")
    assert audit["status"] == "pass"
    assert audit["source_commit_batch_c"] == "08ae71e0beef631abe42bf2ec7e1df2aecd723f6"
    assert audit["active_member_count"] == 86
    assert audit["Kff_shape"] == audit["Mff_shape"] == [164, 164]
    assert audit["Kff_rank"] == 164
    assert audit["Kff_symmetry_relative"] <= 1e-12
    assert audit["Mff_symmetry_relative"] <= 1e-12
    assert audit["Mff_minimum_eigenvalue"] > 0.0
    assert audit["negative_mass_direction_count"] == 0
    assert audit["zero_mass_dof_count"] == 0
    assert audit["physical_member_mass_kg"] == pytest.approx(3313.8659282334884, abs=1e-9)
    assert audit["static_load_vectors_included"] is False
    assert audit["additional_mass_included"] is False


def test_candidate_filtering_and_frequency_order():
    audit = _json("modal_d_audit.json")
    rows = _csv("modal_candidates.csv")
    assert len(rows) == audit["candidate_count"] == 15
    assert audit["retained_physical_mode_count"] == 5
    assert sum(row["retained_physical_mode"] == "True" for row in rows) == 5
    assert audit["negative_eigenvalue_count"] == 0
    assert audit["numerical_zero_mode_count"] == 0
    assert audit["rejected_candidate_count"] == 0
    values = [float(row["eigenvalue"]) for row in rows]
    frequencies = [float(row["frequency_hz"]) for row in rows]
    assert all(value > 0.0 for value in values)
    assert values == sorted(values)
    assert frequencies == sorted(frequencies)
    assert audit["eigenvalue_filter_relative_spectral_scale"] is True


def test_normalization_orthogonality_and_residuals():
    audit = _json("modal_d_audit.json")
    candidates = _csv("modal_candidates.csv")
    assert max(abs(float(row["modal_mass_before_normalization"]) - 1.0) for row in candidates) <= 1e-12
    assert audit["maximum_mass_normalization_error"] <= 1e-12
    assert audit["maximum_mass_orthogonality_error"] <= 1e-8
    assert audit["maximum_stiffness_orthogonality_error"] <= 1e-8
    assert audit["maximum_relative_residual"] <= 1e-9


def test_effective_modal_mass_uses_directional_free_mass():
    audit = _json("modal_d_audit.json")
    rows = _csv("modal_participation.csv")
    assert len(rows) == 45
    for row in rows:
        direction = row["direction"]
        gamma = float(row["participation_factor"])
        effective = float(row["effective_modal_mass_kg"])
        directional_mass = float(row["directional_free_mass_kg"])
        assert directional_mass == pytest.approx(audit["directional_free_mass_kg"][direction])
        assert effective == pytest.approx(gamma * gamma, rel=1e-12, abs=1e-20)
        assert float(row["effective_modal_mass_ratio"]) == pytest.approx(effective / directional_mass)
    for direction in ("UX", "UY", "UZ"):
        selected = [row for row in rows if row["direction"] == direction]
        cumulative = [float(row["cumulative_mass_ratio"]) for row in selected]
        assert cumulative == sorted(cumulative)
        assert cumulative[4] == pytest.approx(audit["first_five_cumulative_mass_ratio"][direction])


def test_near_root_audit_is_explicit():
    audit = _json("modal_d_audit.json")
    assert audit["near_root_relative_gap"] == pytest.approx(1e-3)
    assert audit["near_root_clusters"] == []
    assert audit["near_root_message"] == "no near-repeated roots"


def test_cross_file_candidate_identity_is_consistent():
    audit = _json("modal_d_audit.json")
    candidates = _csv("modal_candidates.csv")
    frequencies = _csv("modal_frequencies.csv")
    residuals = _csv("modal_residuals.csv")
    expected = {
        row["candidate_mode"]: (
            row["eigenvalue"], row["frequency_hz"], row["relative_residual"], row["result_hash"]
        )
        for row in candidates
    }
    for row in frequencies:
        reference = expected[row["candidate_mode"]]
        assert row["eigenvalue"] == reference[0]
        assert row["frequency_hz"] == reference[1]
        assert row["relative_residual"] == reference[2]
        assert row["result_hash"] == reference[3]
    for row in residuals:
        reference = expected[row["candidate_mode"]]
        assert row["relative_residual"] == reference[2]
        assert row["result_hash"] == reference[3]
    assert {mode: values[3] for mode, values in expected.items()} == audit["candidate_result_hashes"]


def test_energy_metrics_are_objective_and_not_classified():
    audit = _json("modal_d_audit.json")
    rows = _csv("modal_energy_metrics.csv")
    assert len(rows) == 15
    for row in rows:
        assert float(row["FRAME3D_strain_energy"]) >= 0.0
        assert float(row["TRUSS3D_strain_energy"]) >= 0.0
        ratio_sum = sum(float(row[key]) for key in (
            "axial_energy_ratio", "bending_energy_ratio", "torsion_energy_ratio"
        ))
        assert ratio_sum == pytest.approx(1.0, abs=1e-10)
        for key in ("node_25_components", "node_26_components", "node_27_components"):
            assert set(json.loads(row[key])) == {"UX", "UY", "UZ", "RX", "RY", "RZ"}
    assert audit["mode_classification_performed"] is False
    assert audit["task1_comparison_performed"] is False
    assert not (ROOT / "docs" / "TASK3_MODAL_REPORT.md").exists()
