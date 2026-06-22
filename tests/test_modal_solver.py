from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
import pytest

from bridge.modal import (
    effective_modal_mass,
    modal_assurance_criterion,
    solve_symmetric_modes,
    subspace_principal_angles,
)
from bridge.task2_final import _final_frozen_hashes

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results/task3/batch_c"


def test_diagonal_generalized_eigenproblem_and_frequency_order():
    K = np.diag([8.0, 18.0, 40.0])
    M = np.diag([2.0, 2.0, 2.5])
    result = solve_symmetric_modes(K, M, target_modes=3, candidate_count=3)
    assert np.allclose(result.eigenvalues, [4.0, 9.0, 16.0])
    assert np.allclose(result.frequencies_hz, np.array([2.0, 3.0, 4.0]) / (2 * np.pi))


def test_known_two_dof_generalized_eigenvalues():
    K = np.array([[6.0, -2.0], [-2.0, 4.0]])
    M = np.array([[2.0, 0.5], [0.5, 1.0]])
    result = solve_symmetric_modes(K, M, target_modes=2, candidate_count=2)
    expected = np.sort(np.roots([np.linalg.det(M), -16.0, np.linalg.det(K)]))
    assert np.allclose(result.eigenvalues, expected)


def test_mass_normalization_orthogonality_and_residuals():
    K = np.array([[10.0, -2.0, 0.0], [-2.0, 7.0, -1.0], [0.0, -1.0, 5.0]])
    M = np.array([[3.0, 0.2, 0.0], [0.2, 2.0, 0.1], [0.0, 0.1, 1.5]])
    result = solve_symmetric_modes(K, M, target_modes=3, candidate_count=3)
    assert np.max(result.mass_norm_errors) <= 1e-12
    assert result.mass_orthogonality_error <= 1e-12
    assert result.stiffness_orthogonality_error <= 1e-12
    assert np.max(result.residuals) <= 1e-12


def test_effective_modal_mass_uses_general_unnormalized_formula():
    mode = np.array([2.0, 0.0])
    mass = np.diag([3.0, 4.0])
    influence = np.ones(2)
    assert effective_modal_mass(mode, mass, influence) == pytest.approx(3.0)


def test_near_repeated_roots_use_subspace_metrics():
    K = np.diag([1.0, 1.0 + 1e-8, 4.0])
    M = np.eye(3)
    result = solve_symmetric_modes(K, M, target_modes=3, candidate_count=3)
    assert result.near_repeated[:2] == (True, True)
    first = np.eye(3)[:, :2]
    angle = 0.71
    rotation = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    second = first @ rotation
    assert np.max(subspace_principal_angles(first, second, M)) <= 2e-8
    assert modal_assurance_criterion(first[:, 0], second[:, 0], M) < 1.0


def test_repeated_runs_are_reproducible_for_nonrepeated_modes():
    K = np.diag([2.0, 5.0, 11.0])
    M = np.array([[2.0, 0.1, 0.0], [0.1, 1.5, 0.1], [0.0, 0.1, 1.0]])
    first = solve_symmetric_modes(K, M, target_modes=3, candidate_count=3)
    second = solve_symmetric_modes(K, M, target_modes=3, candidate_count=3)
    assert np.array_equal(first.eigenvalues, second.eigenvalues)
    assert np.array_equal(first.modes, second.modes)


def test_non_positive_definite_mass_is_rejected_without_pseudoinverse():
    with pytest.raises(np.linalg.LinAlgError):
        solve_symmetric_modes(np.eye(2), np.diag([1.0, 0.0]), target_modes=1)


def test_analytical_validation_and_mesh_convergence():
    with (OUT / "analytical_validation.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 9
    for case_id in {row["case_id"] for row in rows}:
        case = sorted((row for row in rows if row["case_id"] == case_id),
                      key=lambda row: int(row["elements"]))
        errors = [float(row["relative_error"]) for row in case]
        assert all(float(row["relative_error_ratio"]) == pytest.approx(float(row["relative_error"]))
                   for row in case)
        assert all(float(row["relative_error_percent"]) == pytest.approx(100.0 * float(row["relative_error_ratio"]))
                   for row in case)
        assert errors[2] < errors[1] < errors[0]
        assert errors[2] <= 5e-3


def test_batch_c_did_not_solve_final_bridge_and_preserved_frozen_hashes():
    summary = json.loads((OUT / "solver_validation.json").read_text(encoding="utf-8"))
    assert summary["status"] == "pass"
    assert summary["final_bridge_modal_solution_performed"] is False
    assert summary["uses_inverse_M_times_K"] is False
    assert summary["relative_residual_formula"] == (
        "norm(K*phi-lambda*M*phi)/(norm(K*phi)+abs(lambda)*norm(M*phi))"
    )
    assert summary["eigenvalue_filter_is_relative_to_spectral_scale"] is True
    assert summary["maximum_refined_relative_error_percent"] == pytest.approx(
        100.0 * summary["maximum_refined_relative_error_ratio"]
    )
    freeze = json.loads(
        (ROOT / "results/task3/batch_a/input_freeze.json").read_text(encoding="utf-8")
    )
    assert _final_frozen_hashes(ROOT) == freeze["frozen_file_hashes"]
    assert not (ROOT / "results/task3/frequencies.csv").exists()
