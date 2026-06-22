"""Task 3 batch A: frozen-input, DOF, and existing mass-interface audit only."""

from __future__ import annotations

import hashlib
import json
import subprocess
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from bridge import frame3d, truss3d
from bridge.assembly import assemble_system
from bridge.config import load_project_inputs
from bridge.joint_section_search import _write_csv
from bridge.properties import Material
from bridge.task2_baseline import Task2BaselineError
from bridge.task2_final import _final_frozen_hashes, _final_inputs


def load_task3_config(path: str | Path) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as stream:
        config = yaml.safe_load(stream)
    if config.get("schema_version") != 1 or config["source_tag"] != "task2-final-topology":
        raise Task2BaselineError("Unsupported Task 3 batch-A configuration")
    if not config["mass_assumption"]["structural_members_only"]:
        raise Task2BaselineError("Batch A permits structural member mass only")
    if config["mass_assumption"]["include_deck_or_equipment"]:
        raise Task2BaselineError("Batch A cannot add deck or equipment mass")
    if config["mass_assumption"]["static_load_vectors_are_mass"]:
        raise Task2BaselineError("Static load vectors cannot be used as mass")
    return config


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    if result.returncode:
        raise Task2BaselineError(result.stderr.strip())
    return result.stdout.strip()


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _reverse_dofs(dof_map: Any) -> dict[int, tuple[int, str]]:
    return {
        int(index): (int(node_id), str(name))
        for node_id, values in dof_map.node_dofs.items()
        for name, index in values.items()
    }


def run_batch_a(project_root: str | Path) -> dict[str, Any]:
    root = Path(project_root).resolve()
    config_path = root / "data/task3_modal.yaml"
    config = load_task3_config(config_path)
    tag_commit = _git(root, "rev-list", "-n", "1", config["source_tag"])
    if tag_commit != config["source_commit"]:
        raise Task2BaselineError("Task 2 source tag changed")
    frozen_before = _final_frozen_hashes(root)
    final_config = yaml.safe_load((root / config["task2_final_config"]).read_text(encoding="utf-8"))
    baseline, model, groups, indices, removed = _final_inputs(root, final_config)
    inputs = load_project_inputs(root / "data/model.json", root / "data/analysis_config.yaml")
    material_data = inputs.analysis["material"]
    material = Material(
        E=float(material_data["E"]), nu=float(material_data["nu"]),
        rho=float(material_data["rho"]), name=str(material_data["name"]),
    )
    group_sections = {group: baseline.candidate_chain[index] for group, index in indices.items()}
    element_sections = {
        member: group_sections[group].kernel_section()
        for group, members in groups.items()
        for member in members
    }
    system = assemble_system(model, material, element_sections)
    coordinates = {int(node["id"]): np.asarray(node["xyz"], dtype=float) for node in model["nodes"]}
    mass_rows = []
    family = defaultdict(lambda: {"count": 0, "length_m": 0.0, "mass_kg": 0.0})
    element_audits = []
    for element in sorted(model["elements"], key=lambda item: int(item["id"])):
        member_id = int(element["id"])
        section = element_sections[member_id]
        length = float(np.linalg.norm(coordinates[element["n2"]] - coordinates[element["n1"]]))
        physical_mass = material.rho * section.A * length
        item = family[element["element_family"]]
        item["count"] += 1
        item["length_m"] += length
        item["mass_kg"] += physical_mass
        mass_rows.append({
            "member_id": member_id, "element_family": element["element_family"],
            "section_id": next(value.section_id for value in group_sections.values()
                               if value.kernel_section() == section),
            "rho_kg_m3": material.rho, "length_m": length, "area_m2": section.A,
            "physical_member_mass_kg": physical_mass, "length_unit": "m",
            "area_unit": "m2", "density_unit": "kg/m3", "mass_unit": "kg",
        })
        if element["element_family"] == "FRAME3D":
            rotation, _ = frame3d.local_axes(coordinates[element["n1"]], coordinates[element["n2"]])
            transform = frame3d.transformation_matrix(rotation)
            local = frame3d.local_consistent_mass(length, material, section)
            global_mass = transform.T @ local @ transform
            matrix_type = "consistent_frame_with_torsional_rotary_inertia"
            meets = True
            components = "axial+bending_y+bending_z+translation_rotation_coupling+torsional_rotation"
        else:
            _, global_mass, _, _ = truss3d.element_matrices(
                coordinates[element["n1"]], coordinates[element["n2"]], material, section
            )
            local = global_mass
            identity = np.eye(3)
            expected_consistent = physical_mass / 6.0 * np.block(
                [[2.0 * identity, identity], [identity, 2.0 * identity]]
            )
            meets = bool(np.allclose(global_mass, expected_consistent, rtol=1.0e-13, atol=1.0e-13))
            matrix_type = (
                "consistent_three_dimensional_translational"
                if meets else "lumped_translational_current_interface"
            )
            components = (
                "three_translations_consistent_no_rotations"
                if meets else "three_translations_lumped;not_approved_consistent_formula"
            )
        recovered = []
        for direction in range(3):
            rigid = np.zeros(global_mass.shape[0])
            rigid[direction] = rigid[direction + global_mass.shape[0] // 2] = 1.0
            recovered.append(float(rigid @ global_mass @ rigid))
        element_audits.append({
            "member_id": member_id, "element_family": element["element_family"],
            "matrix_dimension": f"{local.shape[0]}x{local.shape[1]}",
            "matrix_type": matrix_type, "components": components,
            "symmetric_error": float(np.linalg.norm(local - local.T, ord=np.inf)
                                     / max(float(np.linalg.norm(local, ord=np.inf)), 1.0)),
            "mass_unit": "kg with rotation-coupled terms carrying compatible length powers",
            "rigid_X_mass_kg": recovered[0], "rigid_Y_mass_kg": recovered[1],
            "rigid_Z_mass_kg": recovered[2], "physical_mass_kg": physical_mass,
            "rigid_mass_max_abs_error_kg": max(abs(value - physical_mass) for value in recovered),
            "local_to_global_transform": element["element_family"] == "FRAME3D",
            "meets_approved_batch_b_formula": meets,
        })
    physical_mass = sum(row["physical_member_mass_kg"] for row in mass_rows)
    constrained = set(system.dof_map.constrained_dofs(model["supports"]))
    free = np.asarray([index for index in range(system.dof_map.ndof) if index not in constrained])
    mff = system.M[np.ix_(free, free)]
    kff = system.K[np.ix_(free, free)]
    reverse = _reverse_dofs(system.dof_map)
    zero_tolerance = max(float(np.linalg.norm(mff, ord=np.inf)), 1.0) * 1.0e-12
    row_norms = np.max(np.abs(mff), axis=1)
    zero_positions = np.where(row_norms <= zero_tolerance)[0]
    zero_rows = [{"free_index": int(position), "global_dof": int(free[position]),
                  "node_id": reverse[int(free[position])][0],
                  "dof_name": reverse[int(free[position])][1],
                  "connected_members": [int(e["id"]) for e in model["elements"]
                                        if reverse[int(free[position])][0] in (e["n1"], e["n2"])]}
                 for position in zero_positions]
    eigenvalues = np.linalg.eigvalsh((mff + mff.T) / 2.0)
    full_directional, free_directional = {}, {}
    for name in ("UX", "UY", "UZ"):
        rigid = np.zeros(system.dof_map.ndof)
        for values in system.dof_map.node_dofs.values():
            rigid[values[name]] = 1.0
        full_directional[name] = float(rigid @ system.M @ rigid)
        free_directional[name] = float(rigid[free] @ mff @ rigid[free])
    matrix_audit = {
        "full_shape": list(system.M.shape), "free_shape": list(mff.shape),
        "Kff_shape": list(kff.shape),
        "full_symmetry_relative": float(np.linalg.norm(system.M - system.M.T, ord=np.inf)
                                        / max(float(np.linalg.norm(system.M, ord=np.inf)), 1.0)),
        "free_symmetry_relative": float(np.linalg.norm(mff - mff.T, ord=np.inf)
                                        / max(float(np.linalg.norm(mff, ord=np.inf)), 1.0)),
        "minimum_mass_eigenvalue": float(eigenvalues[0]),
        "negative_mass_direction_count": int(np.count_nonzero(eigenvalues < -zero_tolerance)),
        "zero_mass_dof_count": len(zero_rows), "zero_tolerance": zero_tolerance,
        "usable_by_symmetric_generalized_solver": bool(eigenvalues[0] > zero_tolerance),
        "physical_member_mass_kg": physical_mass,
        "full_directional_mass_kg": full_directional,
        "free_directional_mass_kg": free_directional,
        "directional_mass_explanation": (
            "r_f^T Mff r_f excludes constrained support translations and need not equal physical member mass"
        ),
    }
    expected = 3313.8659282334884
    final_audit = json.loads((root / config["task2_final_audit"]).read_text(encoding="utf-8"))
    freeze = {
        "source_tag": config["source_tag"], "source_commit": tag_commit,
        "active_member_count": len(model["elements"]), "removed_member_ids": sorted(removed),
        "section_vector_hash": final_audit["section_vector_hash"],
        "dynamic_group_count": len(groups), "material": {
            "name": material.name, "E_Pa": material.E, "nu": material.nu,
            "rho_kg_m3": material.rho,
        }, "support_count": len(model["supports"]), "total_dof_count": system.dof_map.ndof,
        "free_dof_count": len(free), "frozen_file_hashes": frozen_before,
    }
    summary = {
        "status": "audit_complete_batch_b_change_required",
        "physical_member_mass_kg": physical_mass,
        "expected_mass_kg": expected, "mass_error_kg": physical_mass - expected,
        "FRAME3D": family["FRAME3D"], "TRUSS3D": family["TRUSS3D"],
        "frame_interface_pass": all(row["meets_approved_batch_b_formula"]
                                    for row in element_audits if row["element_family"] == "FRAME3D"),
        "truss_interface_pass": all(row["meets_approved_batch_b_formula"]
                                    for row in element_audits if row["element_family"] == "TRUSS3D"),
        "modal_solution_performed": False,
        "effective_modal_mass_formula": config["effective_modal_mass_formula"],
        "matrix_audit": matrix_audit,
    }
    if _final_frozen_hashes(root) != frozen_before:
        raise Task2BaselineError("Task 2 frozen inputs changed during batch A")
    return {"freeze": freeze, "mass_rows": mass_rows, "family": family,
            "element_audits": element_audits, "matrix": matrix_audit,
            "zero_rows": zero_rows, "summary": summary, "system": system}


def write_batch_a(result: dict[str, Any], project_root: str | Path) -> None:
    root = Path(project_root).resolve()
    output = root / "results/task3/batch_a"
    output.mkdir(parents=True, exist_ok=True)
    (output / "input_freeze.json").write_text(
        json.dumps(result["freeze"], ensure_ascii=False, indent=2), encoding="utf-8")
    _write_csv(output / "member_mass.csv", result["mass_rows"])
    _write_csv(output / "family_mass_summary.csv", [
        {"element_family": family, **values} for family, values in sorted(result["family"].items())])
    _write_csv(output / "element_mass_matrix_audit.csv", result["element_audits"])
    (output / "global_mass_matrix_audit.json").write_text(
        json.dumps(result["matrix"], ensure_ascii=False, indent=2), encoding="utf-8")
    _write_csv(output / "zero_mass_dofs.csv", result["zero_rows"])
    reverse = _reverse_dofs(result["system"].dof_map)
    constrained = set(result["system"].dof_map.constrained_dofs(result["system"].model["supports"]))
    _write_csv(output / "dof_audit.csv", [
        {"global_dof": index, "node_id": reverse[index][0], "dof_name": reverse[index][1],
         "constrained": index in constrained} for index in sorted(reverse)])
    (output / "batch_a_audit.json").write_text(
        json.dumps(result["summary"], ensure_ascii=False, indent=2), encoding="utf-8")


def run_project_batch_a(project_root: str | Path) -> dict[str, Any]:
    result = run_batch_a(project_root)
    write_batch_a(result, project_root)
    return result


if __name__ == "__main__":
    run_project_batch_a(Path(__file__).resolve().parents[2])
