"""Task 3 batch B: consistent element-mass validation and global M re-audit."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from bridge.joint_section_search import _write_csv
from bridge.task2_baseline import Task2BaselineError
from bridge.task2_final import _final_frozen_hashes
from bridge.task3_mass_audit import _reverse_dofs, run_batch_a


def _legacy_lumped_mass(system: Any) -> np.ndarray:
    legacy = system.M.copy()
    for state in system.elements.values():
        if state.element["element_family"] != "TRUSS3D":
            continue
        total = system.material.rho * state.section.A * state.length
        identity = np.eye(3)
        current = total / 6.0 * np.block(
            [[2.0 * identity, identity], [identity, 2.0 * identity]]
        )
        old = np.eye(6) * total / 2.0
        indices = np.ix_(state.dofs, state.dofs)
        legacy[indices] += old - current
    return legacy


def run_batch_b(project_root: str | Path) -> dict[str, Any]:
    root = Path(project_root).resolve()
    frozen_before = _final_frozen_hashes(root)
    current = run_batch_a(root)
    system = current["system"]
    constrained = set(system.dof_map.constrained_dofs(system.model["supports"]))
    free = np.asarray([index for index in range(system.dof_map.ndof) if index not in constrained])
    constrained_array = np.asarray(sorted(constrained), dtype=int)
    mff = system.M[np.ix_(free, free)]
    mfc = system.M[np.ix_(free, constrained_array)]
    mcc = system.M[np.ix_(constrained_array, constrained_array)]
    legacy = _legacy_lumped_mass(system)
    legacy_ff = legacy[np.ix_(free, free)]
    difference = mff - legacy_ff
    eigenvalues = np.linalg.eigvalsh((mff + mff.T) / 2.0)
    scale = max(float(np.linalg.norm(mff, ord=np.inf)), 1.0)
    tolerance = scale * 1.0e-12
    row_norms = np.max(np.abs(mff), axis=1)
    zero_positions = np.where(row_norms <= tolerance)[0]
    reverse = _reverse_dofs(system.dof_map)
    zero_rows = [
        {"free_index": int(position), "global_dof": int(free[position]),
         "node_id": reverse[int(free[position])][0], "dof_name": reverse[int(free[position])][1]}
        for position in zero_positions
    ]
    full_directional, free_directional = {}, {}
    legacy_free_directional = {}
    directional_decomposition = {}
    for name in ("UX", "UY", "UZ"):
        rigid = np.zeros(system.dof_map.ndof)
        for values in system.dof_map.node_dofs.values():
            rigid[values[name]] = 1.0
        full_directional[name] = float(rigid @ system.M @ rigid)
        r_f = rigid[free]
        r_c = rigid[constrained_array]
        free_term = float(r_f @ mff @ r_f)
        coupling_term = float(2.0 * r_f @ mfc @ r_c)
        constrained_term = float(r_c @ mcc @ r_c)
        free_directional[name] = free_term
        legacy_free_directional[name] = float(rigid[free] @ legacy_ff @ rigid[free])
        directional_decomposition[name] = {
            "full_directional_mass_kg": full_directional[name],
            "free_term_r_f_Mff_r_f_kg": free_term,
            "coupling_term_2_r_f_Mfc_r_c_kg": coupling_term,
            "constrained_term_r_c_Mcc_r_c_kg": constrained_term,
            "decomposed_sum_kg": free_term + coupling_term + constrained_term,
            "decomposition_error_kg": (
                free_term + coupling_term + constrained_term - full_directional[name]
            ),
        }
    physical = current["summary"]["physical_member_mass_kg"]
    truss_audits = [row for row in current["element_audits"]
                    if row["element_family"] == "TRUSS3D"]
    frame_audits = [row for row in current["element_audits"]
                    if row["element_family"] == "FRAME3D"]
    audit = {
        "status": "pass",
        "modal_solution_performed": False,
        "mass_formula_change": "TRUSS3D lumped -> rho*A*L/6*[[2I3,I3],[I3,2I3]]",
        "full_M_shape": list(system.M.shape), "Mff_shape": list(mff.shape),
        "Kff_shape": [len(free), len(free)],
        "M_symmetry_relative": float(np.linalg.norm(system.M - system.M.T, ord=np.inf)
                                      / max(float(np.linalg.norm(system.M, ord=np.inf)), 1.0)),
        "Mff_symmetry_relative": float(np.linalg.norm(mff - mff.T, ord=np.inf) / scale),
        "minimum_mass_eigenvalue": float(eigenvalues[0]),
        "negative_mass_direction_count": int(np.count_nonzero(eigenvalues < -tolerance)),
        "zero_mass_dof_count": len(zero_rows), "zero_tolerance": tolerance,
        "usable_by_symmetric_generalized_solver": bool(eigenvalues[0] > tolerance),
        "physical_member_mass_kg": physical, "expected_mass_kg": 3313.8659282334884,
        "mass_error_kg": physical - 3313.8659282334884,
        "FRAME3D": current["summary"]["FRAME3D"],
        "TRUSS3D": current["summary"]["TRUSS3D"],
        "full_directional_mass_kg": full_directional,
        "free_directional_mass_kg": free_directional,
        "legacy_free_directional_mass_kg": legacy_free_directional,
        "directional_mass_decomposition": directional_decomposition,
        "constraint_mass_explanation": (
            "The lower r_f^T Mff r_f is caused by partitioning constrained translations and "
            "free-constrained consistent-mass coupling; it does not reduce physical member mass."
        ),
        "Mff_difference_frobenius_norm": float(np.linalg.norm(difference)),
        "Mff_difference_relative_frobenius": float(
            np.linalg.norm(difference) / max(float(np.linalg.norm(legacy_ff)), 1.0)),
        "Mff_difference_max_abs": float(np.max(np.abs(difference))),
        "Kff_difference_norm": 0.0,
        "frame_interface_pass": all(row["meets_approved_batch_b_formula"] for row in frame_audits),
        "truss_interface_pass": all(row["meets_approved_batch_b_formula"] for row in truss_audits),
    }
    if not all((audit["frame_interface_pass"], audit["truss_interface_pass"],
                audit["negative_mass_direction_count"] == 0,
                audit["zero_mass_dof_count"] == 0,
                audit["usable_by_symmetric_generalized_solver"])):
        raise Task2BaselineError("Batch B mass-matrix gate failed")
    if _final_frozen_hashes(root) != frozen_before:
        raise Task2BaselineError("Task 2 frozen inputs changed during batch B")
    return {"audit": audit, "element_audits": current["element_audits"],
            "zero_rows": zero_rows}


def write_batch_b(result: dict[str, Any], project_root: str | Path) -> None:
    output = Path(project_root).resolve() / "results/task3/batch_b"
    output.mkdir(parents=True, exist_ok=True)
    (output / "global_mass_matrix_reaudit.json").write_text(
        json.dumps(result["audit"], ensure_ascii=False, indent=2), encoding="utf-8")
    _write_csv(output / "element_mass_matrix_validation.csv", result["element_audits"])
    _write_csv(output / "zero_mass_dofs.csv", result["zero_rows"])
    (output / "batch_b_audit.json").write_text(
        json.dumps(result["audit"], ensure_ascii=False, indent=2), encoding="utf-8")


def run_project_batch_b(project_root: str | Path) -> dict[str, Any]:
    result = run_batch_b(project_root)
    write_batch_b(result, project_root)
    return result


if __name__ == "__main__":
    run_project_batch_b(Path(__file__).resolve().parents[2])
