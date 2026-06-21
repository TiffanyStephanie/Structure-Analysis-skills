"""Side-effect-free Task-2 candidate evaluation and Batch-A reproduction gate."""

from __future__ import annotations

import copy
import hashlib
import json
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping

from bridge.assembly import assemble_system
from bridge.config import load_project_inputs
from bridge.design import MemberLoadCase, evaluate_member_design
from bridge.loads import structural_self_weight
from bridge.model_variant import load_effective_model
from bridge.properties import Material
from bridge.static import equilibrium_residuals, solve_static
from bridge.task1_iteration import section_vector_hash
from bridge.task2_baseline import (
    GroupSectionAssignment,
    Task2Baseline,
    Task2BaselineError,
    load_task2_baseline,
    load_task2_config,
)


@dataclass(frozen=True)
class CandidateEvaluation:
    total_mass_kg: float
    max_strength_utilization: float
    max_strength_member_id: int
    max_stability_utilization: float
    max_stability_member_id: int
    max_abs_UY_m: float
    max_abs_UY_node_id: int
    member_record_count: int
    group_control_count: int
    rank_Kff: int
    size_Kff: int
    minimum_singular_value: float
    force_balance_error: float
    moment_balance_error: float
    feasible: bool
    rejection_reasons: tuple[str, ...]
    section_vector_hash: str
    result_hash: str


@dataclass(frozen=True)
class CandidateAnalysis:
    summary: CandidateEvaluation
    member_checks_json: tuple[str, ...]
    group_controls_json: tuple[str, ...]


def _material(analysis: Mapping[str, Any]) -> Material:
    values = analysis["material"]
    return Material(
        E=float(values["E"]),
        nu=float(values["nu"]),
        rho=float(values["rho"]),
        name=str(values["name"]),
    )


def _result_hash(values: dict[str, Any]) -> str:
    payload = json.dumps(values, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def evaluate_task2_candidate_detailed(
    baseline: Task2Baseline,
    effective_model: dict[str, Any],
    section_vector: tuple[GroupSectionAssignment, ...],
    analysis_config: Mapping[str, Any],
    K_factor: float,
) -> CandidateAnalysis:
    """Fully reanalyze one fixed-topology candidate without mutating inputs."""

    model = copy.deepcopy(effective_model)
    active_ids = frozenset(element["id"] for element in model["elements"])
    if active_ids != baseline.active_member_ids:
        raise Task2BaselineError("Candidate active members differ from frozen Batch-A baseline")
    families = Counter(element["element_family"] for element in model["elements"])
    if families != {"FRAME3D": 74, "TRUSS3D": 20}:
        raise Task2BaselineError(f"Candidate family counts changed: {families}")
    assignments = tuple(sorted(section_vector, key=lambda item: item.group_id))
    if tuple(item.group_id for item in assignments) != tuple(
        group.group_id for group in baseline.design_groups
    ):
        raise Task2BaselineError("Candidate section vector does not cover the frozen 26 groups")
    group_sections = {}
    indices = {}
    for assignment in assignments:
        section = baseline.candidate_chain[assignment.section_index]
        if section.section_id != assignment.section_id:
            raise Task2BaselineError(
                f"Candidate section index/ID mismatch for {assignment.group_id}"
            )
        group_sections[assignment.group_id] = section
        indices[assignment.group_id] = assignment.section_index
    element_sections = {
        element_id: group_sections[group.group_id].kernel_section()
        for group in baseline.design_groups
        for element_id in group.member_ids
    }
    material = _material(analysis_config)
    system = assemble_system(model, material, element_sections)
    gravity = float(analysis_config["material"]["g"])
    self_weight = structural_self_weight(
        system, gravity_vector_m_s2=(0.0, -gravity, 0.0)
    )
    loads = self_weight.global_vector.copy()
    for node_id in baseline.load_case.load_node_ids:
        loads[system.dof_map.node_dofs[node_id]["UY"]] += (
            baseline.load_case.vertical_load_per_node_N
        )
    static = solve_static(system, loads)
    balance = equilibrium_residuals(system, loads, static)
    design_config = {
        "design_groups": {
            group.group_id: list(group.member_ids) for group in baseline.design_groups
        },
        "design_basis": {
            "fy_Pa": baseline.constraints.fy_Pa,
            "effective_length_factor_K": K_factor,
        },
    }
    design = evaluate_member_design(
        system,
        static.displacements,
        design_config,
        group_sections,
        MemberLoadCase(
            case_id="task2_candidate_baseline",
            frame_local_line_loads=self_weight.frame_local_line_loads,
            frame_local_equivalent_loads=self_weight.frame_local_equivalent_vectors,
        ),
        K=K_factor,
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
    vertical_node = max(vertical, key=vertical.get)
    reasons: list[str] = []
    if strength["strength_utilization"] > baseline.constraints.strength_limit:
        reasons.append("strength_limit")
    if stability["stability_utilization"] > baseline.constraints.stability_limit:
        reasons.append("stability_limit")
    if vertical[vertical_node] > baseline.constraints.vertical_displacement_limit_m:
        reasons.append("vertical_displacement_limit")
    if not static.diagnostics["full_rank"]:
        reasons.append("Kff_not_full_rank")
    if balance["relative_force_residual"] > baseline.constraints.force_balance_tolerance:
        reasons.append("force_balance")
    if balance["relative_moment_residual"] > baseline.constraints.moment_balance_tolerance:
        reasons.append("moment_balance")
    values = {
        "total_mass_kg": self_weight.total_mass_kg,
        "max_strength_utilization": float(strength["strength_utilization"]),
        "max_strength_member_id": int(strength["member_id"]),
        "max_stability_utilization": float(stability["stability_utilization"]),
        "max_stability_member_id": int(stability["member_id"]),
        "max_abs_UY_m": vertical[vertical_node],
        "max_abs_UY_node_id": vertical_node,
        "member_record_count": len(design.members),
        "group_control_count": len(design.group_controls),
        "rank_Kff": int(static.diagnostics["rank"]),
        "size_Kff": int(static.diagnostics["size"]),
        "minimum_singular_value": float(static.diagnostics["minimum_singular_value"]),
        "force_balance_error": float(balance["relative_force_residual"]),
        "moment_balance_error": float(balance["relative_moment_residual"]),
        "feasible": not reasons,
        "rejection_reasons": tuple(reasons),
        "section_vector_hash": section_vector_hash(indices),
    }
    summary = CandidateEvaluation(**values, result_hash=_result_hash(values))
    member_checks_json = tuple(
        json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False)
        for record in sorted(design.members, key=lambda record: record["member_id"])
    )
    group_controls_json = tuple(
        json.dumps(
            {"group_id": group_id, **control},
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        for group_id, control in sorted(design.group_controls.items())
    )
    return CandidateAnalysis(summary, member_checks_json, group_controls_json)


def evaluate_task2_candidate(
    baseline: Task2Baseline,
    effective_model: dict[str, Any],
    section_vector: tuple[GroupSectionAssignment, ...],
    analysis_config: Mapping[str, Any],
    K_factor: float,
) -> CandidateEvaluation:
    """Return the immutable summary for one complete candidate analysis."""

    return evaluate_task2_candidate_detailed(
        baseline,
        effective_model,
        section_vector,
        analysis_config,
        K_factor,
    ).summary


def run_batch_a_gate(project_root: str | Path) -> dict[str, Any]:
    root = Path(project_root).resolve()
    config_path = root / "data/task2_optimization.yaml"
    config = load_task2_config(config_path)
    baseline = load_task2_baseline(root, config_path)
    inputs = load_project_inputs(root / "data/model.json", root / "data/analysis_config.yaml")
    model = load_effective_model(root / "data/model.json", root / "data/model_variants/m1.json")
    evaluation = evaluate_task2_candidate(
        baseline,
        model,
        baseline.section_assignments,
        inputs.analysis,
        baseline.constraints.K_factor,
    )
    repeated_evaluation = evaluate_task2_candidate(
        baseline,
        model,
        baseline.section_assignments,
        inputs.analysis,
        baseline.constraints.K_factor,
    )
    if evaluation.result_hash != repeated_evaluation.result_hash:
        raise Task2BaselineError(
            "Repeated baseline evaluations produced different result hashes"
        )
    reproduction_tolerance = float(
        config["numerical_tolerances"]["reproduction_relative"]
    )

    def error(actual: float, expected: float) -> dict[str, float]:
        absolute = abs(actual - expected)
        relative = absolute / max(abs(expected), 1.0)
        return {"absolute": absolute, "relative": relative}

    errors = {
        "mass": error(evaluation.total_mass_kg, baseline.baseline_mass_kg),
        "max_abs_UY": error(evaluation.max_abs_UY_m, baseline.reference_max_abs_UY_m),
        "max_strength": error(
            evaluation.max_strength_utilization,
            baseline.reference_max_strength_utilization,
        ),
        "max_stability": error(
            evaluation.max_stability_utilization,
            baseline.reference_max_stability_utilization,
        ),
    }
    if (
        errors["mass"]["absolute"] > 1.0e-6
        or errors["max_abs_UY"]["absolute"] > 1.0e-9
        or errors["max_strength"]["absolute"] > 1.0e-9
        or errors["max_stability"]["absolute"] > 1.0e-9
        or any(
            errors[key]["relative"] > reproduction_tolerance
            for key in ("max_abs_UY", "max_strength", "max_stability")
        )
    ):
        raise Task2BaselineError(f"Task-1 baseline reproduction failed: {errors}")
    if (
        not evaluation.feasible
        or evaluation.rank_Kff != evaluation.size_Kff
        or evaluation.size_Kff != 164
        or evaluation.member_record_count != 94
        or evaluation.group_control_count != 26
    ):
        raise Task2BaselineError(f"Task-1 baseline gate failed: {evaluation}")
    family_counts = Counter(family for _, family in baseline.element_families)
    evidence = {
        "schema_version": 1,
        "status": "passed",
        "source_commit": baseline.source_commit,
        "source_tag": baseline.source_tag,
        "hashes": asdict(baseline.hashes),
        "reference": {
            "mass_kg": baseline.baseline_mass_kg,
            "max_abs_UY_m": baseline.reference_max_abs_UY_m,
            "max_strength_utilization": baseline.reference_max_strength_utilization,
            "max_stability_utilization": baseline.reference_max_stability_utilization,
            "iterations": baseline.reference_iterations,
        },
        "reproduced": asdict(evaluation),
        "repeated_result_hashes": [
            evaluation.result_hash,
            repeated_evaluation.result_hash,
        ],
        "reproduction_errors": errors,
        "counts": {
            "active_members": len(baseline.active_member_ids),
            "FRAME3D": family_counts["FRAME3D"],
            "TRUSS3D": family_counts["TRUSS3D"],
            "design_groups": len(baseline.design_groups),
        },
        "inactive_member_ids": [62, 68, 93],
        "optimization_performed": False,
        "topology_optimization_enabled": False,
    }
    output = root / "results/task2/batch_a_baseline_gate.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    return evidence


if __name__ == "__main__":
    run_batch_a_gate(Path(__file__).resolve().parents[2])
