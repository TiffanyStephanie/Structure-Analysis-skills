"""Task 3 batch C analytical validation; never loads the final bridge model."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import numpy as np

from bridge.joint_section_search import _write_csv
from bridge.modal import solve_symmetric_modes
from bridge.task2_baseline import Task2BaselineError
from bridge.task2_final import _final_frozen_hashes


def _assemble_scalar_bar(
    elements: int, length: float, stiffness_coefficient: float, mass_coefficient: float
) -> tuple[np.ndarray, np.ndarray]:
    size = elements + 1
    K = np.zeros((size, size))
    M = np.zeros_like(K)
    element_length = length / elements
    local_k = stiffness_coefficient / element_length * np.array([[1.0, -1.0], [-1.0, 1.0]])
    local_m = mass_coefficient * element_length / 6.0 * np.array([[2.0, 1.0], [1.0, 2.0]])
    for index in range(elements):
        dofs = np.array([index, index + 1])
        K[np.ix_(dofs, dofs)] += local_k
        M[np.ix_(dofs, dofs)] += local_m
    return K[1:, 1:], M[1:, 1:]


def _assemble_cantilever_beam(
    elements: int, length: float, E: float, inertia: float, rho: float, area: float
) -> tuple[np.ndarray, np.ndarray]:
    size = 2 * (elements + 1)
    K = np.zeros((size, size))
    M = np.zeros_like(K)
    L = length / elements
    local_k = E * inertia / L**3 * np.array([
        [12.0, 6.0 * L, -12.0, 6.0 * L],
        [6.0 * L, 4.0 * L**2, -6.0 * L, 2.0 * L**2],
        [-12.0, -6.0 * L, 12.0, -6.0 * L],
        [6.0 * L, 2.0 * L**2, -6.0 * L, 4.0 * L**2],
    ])
    local_m = rho * area * L / 420.0 * np.array([
        [156.0, 22.0 * L, 54.0, -13.0 * L],
        [22.0 * L, 4.0 * L**2, 13.0 * L, -3.0 * L**2],
        [54.0, 13.0 * L, 156.0, -22.0 * L],
        [-13.0 * L, -3.0 * L**2, -22.0 * L, 4.0 * L**2],
    ])
    for index in range(elements):
        dofs = np.array([2 * index, 2 * index + 1, 2 * index + 2, 2 * index + 3])
        K[np.ix_(dofs, dofs)] += local_k
        M[np.ix_(dofs, dofs)] += local_m
    return K[2:, 2:], M[2:, 2:]


def _frequency(K: np.ndarray, M: np.ndarray) -> tuple[float, dict[str, float]]:
    result = solve_symmetric_modes(K, M, target_modes=1, candidate_count=min(3, len(K)))
    return float(result.frequencies_hz[0]), {
        "residual": float(result.residuals[0]),
        "mass_norm_error": float(result.mass_norm_errors[0]),
        "mass_orthogonality_error": result.mass_orthogonality_error,
        "stiffness_orthogonality_error": result.stiffness_orthogonality_error,
    }


def run_analytical_validation(project_root: str | Path) -> dict[str, object]:
    root = Path(project_root).resolve()
    frozen_before = _final_frozen_hashes(root)
    E, nu, rho = 206.0e9, 0.3, 7850.0
    G = E / (2.0 * (1.0 + nu))
    length, area, inertia, polar = 5.0, 0.002, 3.0e-6, 6.0e-6
    beta = 1.875104068711961
    cases: list[tuple[str, float, Callable[[int], tuple[np.ndarray, np.ndarray]]]] = [
        ("fixed_free_axial_bar", np.sqrt(E / rho) / (4.0 * length),
         lambda n: _assemble_scalar_bar(n, length, E * area, rho * area)),
        ("cantilever_euler_bernoulli_bending",
         beta**2 / (2.0 * np.pi) * np.sqrt(E * inertia / (rho * area * length**4)),
         lambda n: _assemble_cantilever_beam(n, length, E, inertia, rho, area)),
        ("fixed_free_uniform_torsion_shaft", np.sqrt(G * polar / (rho * polar)) / (4.0 * length),
         lambda n: _assemble_scalar_bar(n, length, G * polar, rho * polar)),
    ]
    rows = []
    for case_id, analytical, builder in cases:
        previous_error = None
        for elements in (2, 4, 8):
            computed, diagnostics = _frequency(*builder(elements))
            error = abs(computed - analytical) / analytical
            rows.append({
                "case_id": case_id, "elements": elements,
                "analytical_frequency_hz": analytical, "fe_frequency_hz": computed,
                "relative_error": error, "relative_error_ratio": error,
                "relative_error_percent": error * 100.0,
                "error_decreased_from_previous_mesh": (
                    None if previous_error is None else error < previous_error
                ), **diagnostics,
            })
            previous_error = error
    if any(row["elements"] > 2 and not row["error_decreased_from_previous_mesh"] for row in rows):
        raise Task2BaselineError("Analytical modal error did not decrease under mesh refinement")
    if any(row["elements"] == 8 and row["relative_error"] > 5.0e-3 for row in rows):
        raise Task2BaselineError("Refined analytical modal error exceeded tolerance")
    if any(row["residual"] > 1.0e-9 for row in rows):
        raise Task2BaselineError("Analytical modal residual exceeded tolerance")
    if _final_frozen_hashes(root) != frozen_before:
        raise Task2BaselineError("Task 2 frozen inputs changed during batch C")
    summary = {
        "status": "pass", "final_bridge_modal_solution_performed": False,
        "solver": "scipy.linalg.eigh symmetric generalized",
        "uses_inverse_M_times_K": False, "target_modes_in_validation": 1,
        "near_root_relative_gap": 1.0e-3,
        "mass_normalization": "phi^T M phi = 1",
        "effective_modal_mass_formula": "(phi^T M r)^2 / (phi^T M phi)",
        "validation_case_count": 3, "mesh_levels": [2, 4, 8],
        "maximum_refined_relative_error": max(
            row["relative_error_ratio"] for row in rows if row["elements"] == 8),
        "maximum_refined_relative_error_ratio": max(
            row["relative_error_ratio"] for row in rows if row["elements"] == 8),
        "maximum_refined_relative_error_percent": max(
            row["relative_error_percent"] for row in rows if row["elements"] == 8),
        "maximum_residual": max(row["residual"] for row in rows),
        "relative_residual_formula": (
            "norm(K*phi-lambda*M*phi)/(norm(K*phi)+abs(lambda)*norm(M*phi))"
        ),
        "eigenvalue_zero_tolerance": (
            "max(n*eps, 1e-12) * max_abs_candidate_eigenvalue"
        ),
        "eigenvalue_filter_is_relative_to_spectral_scale": True,
    }
    return {"rows": rows, "summary": summary}


def write_validation(result: dict[str, object], project_root: str | Path) -> None:
    output = Path(project_root).resolve() / "results/task3/batch_c"
    output.mkdir(parents=True, exist_ok=True)
    _write_csv(output / "analytical_validation.csv", result["rows"])
    (output / "solver_validation.json").write_text(
        json.dumps(result["summary"], ensure_ascii=False, indent=2), encoding="utf-8")


def run_project_batch_c(project_root: str | Path) -> dict[str, object]:
    result = run_analytical_validation(project_root)
    write_validation(result, project_root)
    return result


if __name__ == "__main__":
    run_project_batch_c(Path(__file__).resolve().parents[2])
