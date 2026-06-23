"""Task 3 batch D: candidate eigenpairs and first-five physical-mode audit."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from scipy.linalg import cholesky

from bridge.joint_section_search import _write_csv
from bridge.modal import (
    effective_modal_mass,
    modal_assurance_criterion,
    solve_symmetric_modes,
    subspace_principal_angles,
)
from bridge.task2_baseline import Task2BaselineError
from bridge.task2_final import _final_frozen_hashes
from bridge.task3_mass_audit import run_batch_a


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    if result.returncode:
        raise Task2BaselineError(result.stderr.strip())
    return result.stdout.strip()


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _batch_d_frozen_hashes(root: Path) -> dict[str, str]:
    hashes = _final_frozen_hashes(root)
    for relative in (
        "data/task3_modal.yaml",
        "results/task3/batch_a",
        "results/task3/batch_b",
        "results/task3/batch_c",
    ):
        path = root / relative
        if path.is_file():
            hashes[relative] = _sha(path)
        else:
            for item in sorted(path.rglob("*")):
                if item.is_file():
                    hashes[item.relative_to(root).as_posix()] = _sha(item)
    return hashes


def _mode_hash(mode: np.ndarray) -> str:
    return hashlib.sha256(np.asarray(mode, dtype="<f8").tobytes()).hexdigest()


def _result_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def _near_clusters(frequencies: np.ndarray, threshold: float) -> list[list[int]]:
    clusters: list[list[int]] = []
    current = [0]
    for index in range(1, len(frequencies)):
        gap = abs(frequencies[index] - frequencies[index - 1]) / max(
            frequencies[index], frequencies[index - 1]
        )
        if gap < threshold:
            current.append(index)
        else:
            if len(current) > 1:
                clusters.append(current)
            current = [index]
    if len(current) > 1:
        clusters.append(current)
    return clusters


def _energy_metrics(system: Any, full_mode: np.ndarray) -> dict[str, Any]:
    totals = {"FRAME3D": 0.0, "TRUSS3D": 0.0, "axial": 0.0, "bending": 0.0, "torsion": 0.0}
    element_energies = []
    for state in system.elements.values():
        element_u = full_mode[list(state.dofs)]
        if state.element["element_family"] == "FRAME3D":
            local_u = state.transform @ element_u
            components = {}
            for name, indices in (
                ("axial", (0, 6)), ("torsion", (3, 9)),
                ("bending_y", (1, 5, 7, 11)), ("bending_z", (2, 4, 8, 10)),
            ):
                vector = local_u[list(indices)]
                matrix = state.local_k[np.ix_(indices, indices)]
                components[name] = 0.5 * float(vector @ matrix @ vector)
            energy = sum(components.values())
            totals["FRAME3D"] += energy
            totals["axial"] += components["axial"]
            totals["torsion"] += components["torsion"]
            totals["bending"] += components["bending_y"] + components["bending_z"]
        else:
            extension = float(state.direction @ (element_u[3:6] - element_u[0:3]))
            energy = 0.5 * system.material.E * state.section.A / state.length * extension**2
            totals["TRUSS3D"] += energy
            totals["axial"] += energy
        element_energies.append((int(state.element["id"]), energy))
    total = totals["FRAME3D"] + totals["TRUSS3D"]
    return {
        "total_strain_energy": total,
        "FRAME3D_strain_energy": totals["FRAME3D"],
        "TRUSS3D_strain_energy": totals["TRUSS3D"],
        "axial_energy_ratio": totals["axial"] / total,
        "bending_energy_ratio": totals["bending"] / total,
        "torsion_energy_ratio": totals["torsion"] / total,
        "localization_max_element_energy_ratio": max(value for _, value in element_energies) / total,
        "localization_control_member": max(element_energies, key=lambda item: item[1])[0],
    }


def run_batch_d(project_root: str | Path) -> dict[str, Any]:
    root = Path(project_root).resolve()
    config = yaml.safe_load((root / "data/task3_modal.yaml").read_text(encoding="utf-8"))
    settings = config["batch_d"]
    if _git(root, "rev-parse", "HEAD") != settings["source_commit_batch_c"]:
        raise Task2BaselineError("Batch D must start from approved batch-C commit")
    if not settings["no_static_load_vectors"] or not settings["no_additional_mass"]:
        raise Task2BaselineError("Batch D mass/load assumptions changed")
    frozen_before = _batch_d_frozen_hashes(root)
    batch_a = run_batch_a(root)
    system = batch_a["system"]
    if len(system.elements) != 86:
        raise Task2BaselineError("Final active member count changed")
    constrained = set(system.dof_map.constrained_dofs(system.model["supports"]))
    free = np.asarray([index for index in range(system.dof_map.ndof) if index not in constrained])
    Kff = system.K[np.ix_(free, free)]
    Mff = system.M[np.ix_(free, free)]
    if Kff.shape != (164, 164) or Mff.shape != (164, 164):
        raise Task2BaselineError("Kff/Mff dimension gate failed")
    k_symmetry = float(np.linalg.norm(Kff - Kff.T, ord=np.inf) / np.linalg.norm(Kff, ord=np.inf))
    m_symmetry = float(np.linalg.norm(Mff - Mff.T, ord=np.inf) / np.linalg.norm(Mff, ord=np.inf))
    k_eigenvalues = np.linalg.eigvalsh((Kff + Kff.T) / 2.0)
    m_eigenvalues = np.linalg.eigvalsh((Mff + Mff.T) / 2.0)
    cholesky((Mff + Mff.T) / 2.0, lower=True)
    if k_symmetry > 1e-12 or m_symmetry > 1e-12 or k_eigenvalues[0] <= 0 or m_eigenvalues[0] <= 0:
        raise Task2BaselineError("Pre-solution matrix gate failed")
    candidate_count = int(settings["candidate_eigenpairs"])
    retained_count = int(settings["retained_physical_modes"])
    result = solve_symmetric_modes(
        Kff, Mff, target_modes=candidate_count, candidate_count=candidate_count,
        near_root_relative_gap=float(config["modal_numerical_audit"]["near_root_relative_frequency_gap"]),
    )
    repeated = solve_symmetric_modes(
        Kff, Mff, target_modes=candidate_count, candidate_count=candidate_count,
        near_root_relative_gap=float(config["modal_numerical_audit"]["near_root_relative_frequency_gap"]),
    )
    if not np.array_equal(result.frequencies_hz, repeated.frequencies_hz):
        raise Task2BaselineError("Repeated modal frequencies differ")
    mode_hashes = [_mode_hash(result.modes[:, index]) for index in range(candidate_count)]
    candidate_rows = []
    for index in range(candidate_count):
        payload = {
            "candidate_mode": index + 1, "eigenvalue": float(result.eigenvalues[index]),
            "frequency_hz": float(result.frequencies_hz[index]),
            "relative_residual": float(result.residuals[index]),
            "mode_vector_hash": mode_hashes[index],
        }
        candidate_rows.append({
            **payload, "omega_rad_s": float(result.circular_frequencies_rad_s[index]),
            "positive_eigenvalue": True, "numerical_zero_mode": False,
            "retained_physical_mode": index < retained_count, "rejection_reason": "",
            "modal_mass_before_normalization": float(result.modal_mass_before_normalization[index]),
            "result_hash": _result_hash(payload),
        })
    influence = {}
    direction_mass = {}
    for direction in ("UX", "UY", "UZ"):
        vector = np.zeros(system.dof_map.ndof)
        for values in system.dof_map.node_dofs.values():
            vector[values[direction]] = 1.0
        influence[direction] = vector[free]
        direction_mass[direction] = float(vector[free] @ Mff @ vector[free])
    participation_rows = []
    cumulative = {direction: 0.0 for direction in influence}
    for index in range(candidate_count):
        phi = result.modes[:, index]
        modal_mass = float(phi @ Mff @ phi)
        for direction, vector in influence.items():
            factor = float(phi @ Mff @ vector) / modal_mass
            effective = effective_modal_mass(phi, Mff, vector)
            ratio = effective / direction_mass[direction]
            cumulative[direction] += ratio
            participation_rows.append({
                "candidate_mode": index + 1, "retained_physical_mode": index < retained_count,
                "direction": direction, "participation_factor": factor,
                "effective_modal_mass_kg": effective,
                "directional_free_mass_kg": direction_mass[direction],
                "effective_modal_mass_ratio": ratio,
                "cumulative_mass_ratio": cumulative[direction],
                "result_hash": candidate_rows[index]["result_hash"],
            })
    shapes = []
    energy_rows = []
    coordinates = {int(node["id"]): node["xyz"] for node in system.model["nodes"]}
    critical_nodes = sorted(node_id for node_id, xyz in coordinates.items() if abs(xyz[0] - 12.0) < 1e-12)
    for index in range(candidate_count):
        full = np.zeros(system.dof_map.ndof)
        full[free] = result.modes[:, index]
        components = {name: [] for name in ("UX", "UY", "UZ", "RX", "RY", "RZ")}
        node_shapes = {}
        for node_id, dofs in system.dof_map.node_dofs.items():
            node_shapes[str(node_id)] = {name: float(full[dof]) for name, dof in dofs.items()}
            for name, dof in dofs.items():
                components[name].append(float(full[dof]))
        amplitude = {f"{name}_amplitude_norm": float(np.linalg.norm(values))
                     for name, values in components.items()}
        energy = _energy_metrics(system, full)
        energy_rows.append({
            "candidate_mode": index + 1, **amplitude, **energy,
            "node_25_components": json.dumps(node_shapes["25"], sort_keys=True),
            "node_26_components": json.dumps(node_shapes["26"], sort_keys=True),
            "node_27_components": json.dumps(node_shapes["27"], sort_keys=True),
            "midspan_node_components": json.dumps(
                {str(node): node_shapes[str(node)] for node in critical_nodes}, sort_keys=True),
            "result_hash": candidate_rows[index]["result_hash"],
        })
        shapes.append({
            "candidate_mode": index + 1, "retained_physical_mode": index < retained_count,
            "eigenvalue": float(result.eigenvalues[index]),
            "frequency_hz": float(result.frequencies_hz[index]),
            "relative_residual": float(result.residuals[index]),
            "mode_vector_hash": mode_hashes[index], "result_hash": candidate_rows[index]["result_hash"],
            "node_components": node_shapes,
        })
    retained = result.modes[:, :retained_count]
    mass_gram = retained.T @ Mff @ retained
    stiffness_gram = retained.T @ Kff @ retained
    orthogonality_rows = []
    for matrix_name, matrix in (("mass", mass_gram), ("stiffness", stiffness_gram)):
        for row in range(retained_count):
            for column in range(retained_count):
                expected = (1.0 if row == column else 0.0) if matrix_name == "mass" else (
                    float(result.eigenvalues[row]) if row == column else 0.0)
                orthogonality_rows.append({
                    "matrix": matrix_name, "row_mode": row + 1, "column_mode": column + 1,
                    "value": float(matrix[row, column]), "expected": expected,
                    "absolute_error": abs(float(matrix[row, column]) - expected),
                })
    clusters = _near_clusters(result.frequencies_hz, 1.0e-3)
    cluster_audits = []
    for number, cluster in enumerate(clusters, 1):
        first = result.modes[:, cluster]
        second = repeated.modes[:, cluster]
        mac = [[modal_assurance_criterion(first[:, i], second[:, j], Mff)
                for j in range(len(cluster))] for i in range(len(cluster))]
        angles = subspace_principal_angles(first, second, Mff)
        cluster_audits.append({
            "cluster_id": number, "candidate_modes": [index + 1 for index in cluster],
            "frequencies_hz": [float(result.frequencies_hz[index]) for index in cluster],
            "MAC_matrix": mac, "principal_angles_rad": angles.tolist(),
        })
    max_mass_offdiag = float(np.max(np.abs(mass_gram - np.eye(retained_count))))
    normalized_stiffness_error = float(
        np.linalg.norm(stiffness_gram - np.diag(result.eigenvalues[:retained_count]), ord=np.inf)
        / max(float(result.eigenvalues[retained_count - 1]), 1.0)
    )
    audit = {
        "status": "pass", "source_commit_batch_c": settings["source_commit_batch_c"],
        "active_member_count": len(system.elements), "Kff_shape": list(Kff.shape),
        "Mff_shape": list(Mff.shape), "Kff_symmetry_relative": k_symmetry,
        "Mff_symmetry_relative": m_symmetry, "Kff_minimum_eigenvalue": float(k_eigenvalues[0]),
        "Mff_minimum_eigenvalue": float(m_eigenvalues[0]),
        "Kff_rank": int(np.linalg.matrix_rank(Kff)), "negative_mass_direction_count": 0,
        "zero_mass_dof_count": 0, "physical_member_mass_kg": batch_a["summary"]["physical_member_mass_kg"],
        "static_load_vectors_included": False, "additional_mass_included": False,
        "candidate_count": candidate_count, "retained_physical_mode_count": retained_count,
        "negative_eigenvalue_count": 0, "numerical_zero_mode_count": result.zero_eigenvalue_count,
        "rejected_candidate_count": 0, "eigenvalue_zero_tolerance": result.eigenvalue_tolerance,
        "eigenvalue_filter_relative_spectral_scale": True,
        "maximum_mass_normalization_error": float(np.max(result.mass_norm_errors[:retained_count])),
        "maximum_mass_orthogonality_error": max_mass_offdiag,
        "maximum_stiffness_orthogonality_error": normalized_stiffness_error,
        "maximum_relative_residual": float(np.max(result.residuals[:retained_count])),
        "near_root_relative_gap": 1.0e-3, "near_root_clusters": cluster_audits,
        "near_root_message": "no near-repeated roots" if not clusters else "near-repeated roots audited by MAC and subspace angles",
        "directional_free_mass_kg": direction_mass,
        "first_five_cumulative_mass_ratio": {
            direction: sum(row["effective_modal_mass_ratio"] for row in participation_rows
                           if row["direction"] == direction and row["candidate_mode"] <= retained_count)
            for direction in direction_mass
        },
        "candidate_result_hashes": {str(row["candidate_mode"]): row["result_hash"] for row in candidate_rows},
        "task2_and_batch_abc_frozen_hashes": frozen_before,
        "mode_classification_performed": False, "task1_comparison_performed": False,
    }
    if audit["maximum_relative_residual"] > float(settings["residual_limit"]):
        raise Task2BaselineError("Modal residual gate failed")
    if max_mass_offdiag > float(settings["mass_orthogonality_limit"]):
        raise Task2BaselineError("Mass orthogonality gate failed")
    if normalized_stiffness_error > float(settings["stiffness_orthogonality_limit"]):
        raise Task2BaselineError("Stiffness orthogonality gate failed")
    if _batch_d_frozen_hashes(root) != frozen_before:
        raise Task2BaselineError("Frozen inputs changed during batch D")
    return {"audit": audit, "candidates": candidate_rows, "shapes": shapes,
            "participation": participation_rows, "energy": energy_rows,
            "orthogonality": orthogonality_rows}


def write_batch_d(result: dict[str, Any], project_root: str | Path) -> None:
    output = Path(project_root).resolve() / "results/task3"
    candidates = result["candidates"]
    _write_csv(output / "modal_candidates.csv", candidates)
    _write_csv(output / "modal_frequencies.csv", [row for row in candidates if row["retained_physical_mode"]])
    (output / "modal_shapes.json").write_text(
        json.dumps(result["shapes"], ensure_ascii=False, indent=2), encoding="utf-8")
    _write_csv(output / "modal_residuals.csv", [{
        "candidate_mode": row["candidate_mode"], "relative_residual": row["relative_residual"],
        "result_hash": row["result_hash"]} for row in candidates])
    _write_csv(output / "modal_orthogonality.csv", result["orthogonality"])
    _write_csv(output / "modal_participation.csv", result["participation"])
    _write_csv(output / "modal_energy_metrics.csv", result["energy"])
    (output / "modal_d_audit.json").write_text(
        json.dumps(result["audit"], ensure_ascii=False, indent=2), encoding="utf-8")


def run_project_batch_d(project_root: str | Path) -> dict[str, Any]:
    result = run_batch_d(project_root)
    write_batch_d(result, project_root)
    return result


if __name__ == "__main__":
    run_project_batch_d(Path(__file__).resolve().parents[2])
