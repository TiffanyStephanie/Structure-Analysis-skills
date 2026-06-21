"""Fixed-section Task-1 sensitivity cases; no section selection is permitted."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from bridge.assembly import assemble_system
from bridge.config import load_project_inputs
from bridge.design import MemberLoadCase, evaluate_member_design
from bridge.design_groups import load_task1_design
from bridge.loads import structural_self_weight
from bridge.model_variant import load_effective_model
from bridge.properties import Material
from bridge.sections import CHSSection, load_chs_catalogue
from bridge.static import equilibrium_residuals, solve_static
from bridge.task1_iteration import monotonic_candidate_chain, section_vector_hash


@dataclass(frozen=True)
class SensitivityResult:
    cases: tuple[dict[str, Any], ...]
    fixed_section_indices: dict[str, int]
    fixed_section_vector_hash: str
    total_mass_kg: float


def _material(analysis: Mapping[str, Any]) -> Material:
    values = analysis["material"]
    return Material(
        E=float(values["E"]),
        nu=float(values["nu"]),
        rho=float(values["rho"]),
        name=str(values["name"]),
    )


def run_fixed_section_sensitivity(
    model: dict[str, Any],
    analysis: Mapping[str, Any],
    task1_config: Mapping[str, Any],
    catalogue: tuple[CHSSection, ...],
    fixed_section_indices: Mapping[str, int],
) -> SensitivityResult:
    """Run exactly four configured cases without changing any section index."""

    chain = monotonic_candidate_chain(catalogue)
    if set(fixed_section_indices) != set(task1_config["design_groups"]):
        raise ValueError("Fixed sensitivity sections must cover all 26 design groups")
    frozen_indices = dict(fixed_section_indices)
    group_sections = {
        group_id: chain[index] for group_id, index in frozen_indices.items()
    }
    element_sections = {
        element_id: group_sections[group_id].kernel_section()
        for group_id, member_ids in task1_config["design_groups"].items()
        for element_id in member_ids
    }
    material = _material(analysis)
    system = assemble_system(model, material, element_sections)
    gravity = float(analysis["material"]["g"])
    self_weight = structural_self_weight(
        system, gravity_vector_m_s2=(0.0, -gravity, 0.0)
    )
    load_case = MemberLoadCase(
        case_id="fixed_section_sensitivity",
        frame_local_line_loads=self_weight.frame_local_line_loads,
        frame_local_equivalent_loads=self_weight.frame_local_equivalent_vectors,
    )
    section_hash = section_vector_hash(frozen_indices)
    results: list[dict[str, Any]] = []
    for configured_case in task1_config["sensitivity_cases"]:
        case_id = str(configured_case["case_id"])
        nodal_load = float(configured_case["vertical_load_per_node_N"])
        effective_k = float(configured_case["effective_length_factor_K"])
        loads = self_weight.global_vector.copy()
        for node_id in task1_config["design_basis"]["load_nodes"]:
            loads[system.dof_map.node_dofs[node_id]["UY"]] += nodal_load
        static = solve_static(system, loads)
        balance = equilibrium_residuals(system, loads, static)
        design = evaluate_member_design(
            system,
            static.displacements,
            task1_config,
            group_sections,
            load_case,
            K=effective_k,
        )
        strength = max(design.members, key=lambda record: record["strength_utilization"])
        compression = [
            record for record in design.members if record["stability_utilization"] is not None
        ]
        stability = max(compression, key=lambda record: record["stability_utilization"])
        vertical = {
            node_id: abs(float(static.displacements[dofs["UY"]]))
            for node_id, dofs in system.dof_map.node_dofs.items()
        }
        control_node = max(vertical, key=vertical.get)
        results.append(
            {
                "case_id": case_id,
                "vertical_load_per_node_N": nodal_load,
                "effective_length_factor_K": effective_k,
                "section_vector_hash": section_hash,
                "total_mass_kg": self_weight.total_mass_kg,
                "maximum_vertical_displacement_m": vertical[control_node],
                "maximum_vertical_node_id": control_node,
                "maximum_strength_utilization": float(strength["strength_utilization"]),
                "maximum_strength_member_id": int(strength["member_id"]),
                "maximum_stability_utilization": float(stability["stability_utilization"]),
                "maximum_stability_member_id": int(stability["member_id"]),
                "maximum_governing_utilization": design.maximum_utilization,
                "maximum_governing_member_id": design.controlling_member_id,
                "Kff_size": int(static.diagnostics["size"]),
                "Kff_rank": int(static.diagnostics["rank"]),
                "force_balance_error": float(balance["relative_force_residual"]),
                "moment_balance_error": float(balance["relative_moment_residual"]),
                "all_strength_checks_pass": all(
                    record["strength_utilization"] <= 1.0 for record in design.members
                ),
                "all_stability_checks_pass": all(
                    record["stability_utilization"] is None
                    or record["stability_utilization"] <= 1.0
                    for record in design.members
                ),
                "deflection_check_pass": vertical[control_node]
                <= float(task1_config["design_basis"]["vertical_deflection_limit_m"]),
            }
        )
        if frozen_indices != dict(fixed_section_indices):
            raise RuntimeError("Sensitivity analysis modified the fixed section assignment")
    return SensitivityResult(
        cases=tuple(results),
        fixed_section_indices=frozen_indices,
        fixed_section_vector_hash=section_hash,
        total_mass_kg=self_weight.total_mass_kg,
    )


def write_sensitivity_results(result: SensitivityResult, output_directory: str | Path) -> None:
    output = Path(output_directory)
    output.mkdir(parents=True, exist_ok=True)
    with (output / "sensitivity_results.csv").open(
        "w", encoding="utf-8", newline=""
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=list(result.cases[0]))
        writer.writeheader()
        writer.writerows(result.cases)
    payload = {
        "schema_version": 1,
        "fixed_sections": True,
        "redesign_performed": False,
        "fixed_section_vector_hash": result.fixed_section_vector_hash,
        "total_mass_kg": result.total_mass_kg,
        "cases": result.cases,
    }
    (output / "sensitivity_results.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def run_project_sensitivity(project_root: str | Path) -> SensitivityResult:
    root = Path(project_root)
    inputs = load_project_inputs(root / "data/model.json", root / "data/analysis_config.yaml")
    model = load_effective_model(
        root / "data/model.json", root / "data/model_variants/m1.json"
    )
    config = load_task1_design(root / "data/task1_design.yaml")
    catalogue = load_chs_catalogue(
        root / "data/chs_candidates.csv",
        rho_kg_m3=float(inputs.analysis["material"]["rho"]),
    )
    raw = json.loads(
        (root / "results/task1/task1_design_raw.json").read_text(encoding="utf-8")
    )
    final_indices = raw["iteration_history"][-1]["section_indices"]
    expected_hash = raw["iteration_history"][-1]["section_vector_hash"]
    result = run_fixed_section_sensitivity(
        model, inputs.analysis, config, catalogue, final_indices
    )
    if result.fixed_section_vector_hash != expected_hash:
        raise ValueError("Sensitivity section vector differs from the converged Task-1 design")
    if not np.isclose(result.total_mass_kg, raw["summary"]["total_mass_kg"], rtol=1.0e-12):
        raise ValueError("Sensitivity mass differs from the converged Task-1 mass")
    write_sensitivity_results(result, root / "results/task1")
    return result


if __name__ == "__main__":
    run_project_sensitivity(Path(__file__).resolve().parents[2])
