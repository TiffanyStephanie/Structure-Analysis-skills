"""Deterministic monotonic Task-1 section/self-weight iteration."""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from bridge.assembly import assemble_system
from bridge.config import load_project_inputs
from bridge.design import MemberDesignResult, MemberLoadCase, evaluate_member_design
from bridge.design_groups import audit_design_groups, load_task1_design
from bridge.loads import structural_self_weight
from bridge.model_variant import load_effective_model
from bridge.properties import Material
from bridge.sections import CHSSection, load_chs_catalogue
from bridge.static import equilibrium_residuals, solve_static


class Task1IterationError(RuntimeError):
    """Raised when the fixed Task-1 problem cannot meet its acceptance gates."""


@dataclass(frozen=True)
class IterationAnalysis:
    section_indices: dict[str, int]
    total_mass_kg: float
    maximum_vertical_displacement_m: float
    maximum_vertical_node_id: int
    maximum_strength_utilization: float
    maximum_strength_member_id: int
    maximum_stability_utilization: float
    maximum_stability_member_id: int | None
    design: MemberDesignResult
    rank_Kff: int
    size_Kff: int
    condition_number_Kff: float
    force_balance_error: float
    moment_balance_error: float
    self_weight_force_error: float


@dataclass(frozen=True)
class Task1IterationResult:
    converged: bool
    iterations: tuple[dict[str, Any], ...]
    final_analysis: IterationAnalysis
    final_sections: dict[str, CHSSection]
    candidate_chain: tuple[CHSSection, ...]


def monotonic_candidate_chain(catalogue: tuple[CHSSection, ...]) -> tuple[CHSSection, ...]:
    """Build a deterministic chain whose every property strictly increases."""

    ordered = sorted(
        catalogue,
        key=lambda section: (
            section.mass_kg_per_m,
            section.D_m,
            section.t_m,
            section.section_id,
        ),
    )
    attributes = ("A_m2", "Imin_m4", "Wy_m3", "Wz_m3", "J_m4", "mass_kg_per_m")
    chain: list[CHSSection] = []
    for section in ordered:
        if not chain or all(
            getattr(section, attribute) > getattr(chain[-1], attribute)
            for attribute in attributes
        ):
            chain.append(section)
    if not chain or chain[-1].section_id != "CHS-480x20":
        raise Task1IterationError("Monotonic candidate chain must end at CHS-480x20")
    return tuple(chain)


def section_vector_hash(section_indices: Mapping[str, int]) -> str:
    payload = json.dumps(dict(sorted(section_indices.items())), separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def choose_constraint_upgrades(
    section_indices: Mapping[str, int],
    group_metrics: Mapping[str, Mapping[str, float]],
    maximum_index: int,
) -> tuple[str, ...]:
    """Select all violating groups for exactly one-level upgrades."""

    violating = tuple(
        sorted(
            group_id
            for group_id, metrics in group_metrics.items()
            if metrics["maximum_strength_utilization"] > 1.0
            or metrics["maximum_stability_utilization"] > 1.0
        )
    )
    blocked = [group_id for group_id in violating if section_indices[group_id] >= maximum_index]
    if blocked:
        details = {group_id: dict(group_metrics[group_id]) for group_id in blocked}
        raise Task1IterationError(
            f"Maximum candidate still violates member constraints: {details}"
        )
    return violating


def select_displacement_upgrade(
    current_displacement_m: float,
    current_mass_kg: float,
    trial_results: Mapping[str, tuple[float, float]],
) -> str:
    """Select the best positive displacement reduction per added mass."""

    efficiencies = [
        (
            (current_displacement_m - trial_displacement)
            / (trial_mass - current_mass_kg),
            group_id,
        )
        for group_id, (trial_displacement, trial_mass) in trial_results.items()
        if trial_displacement < current_displacement_m and trial_mass > current_mass_kg
    ]
    if not efficiencies:
        raise Task1IterationError(
            "No one-level section upgrade reduces the controlling vertical displacement"
        )
    return max(efficiencies, key=lambda item: (item[0], item[1]))[1]


def _material(analysis_config: Mapping[str, Any]) -> Material:
    material = analysis_config["material"]
    return Material(
        E=float(material["E"]),
        nu=float(material["nu"]),
        rho=float(material["rho"]),
        name=str(material["name"]),
    )


def _sections_by_element(
    task1_config: Mapping[str, Any], group_sections: Mapping[str, CHSSection]
) -> dict[int, Any]:
    return {
        element_id: group_sections[group_id].kernel_section()
        for group_id, member_ids in task1_config["design_groups"].items()
        for element_id in member_ids
    }


def _group_metrics(
    design: MemberDesignResult, groups: Mapping[str, list[int]]
) -> dict[str, dict[str, float | int | None]]:
    metrics: dict[str, dict[str, float | int | None]] = {}
    for group_id in groups:
        records = [record for record in design.members if record["group_id"] == group_id]
        strength = max(records, key=lambda record: record["strength_utilization"])
        compression_records = [
            record for record in records if record["stability_utilization"] is not None
        ]
        stability = (
            max(compression_records, key=lambda record: record["stability_utilization"])
            if compression_records
            else None
        )
        metrics[group_id] = {
            "maximum_strength_utilization": float(strength["strength_utilization"]),
            "maximum_strength_member_id": int(strength["member_id"]),
            "maximum_stability_utilization": (
                float(stability["stability_utilization"]) if stability else 0.0
            ),
            "maximum_stability_member_id": int(stability["member_id"]) if stability else None,
        }
    return metrics


def analyze_assignment(
    model: dict[str, Any],
    analysis_config: Mapping[str, Any],
    task1_config: Mapping[str, Any],
    candidate_chain: tuple[CHSSection, ...],
    section_indices: Mapping[str, int],
) -> IterationAnalysis:
    """Rebuild and solve one baseline assignment from zero, without retained loads."""

    material = _material(analysis_config)
    group_sections = {
        group_id: candidate_chain[index] for group_id, index in section_indices.items()
    }
    system = assemble_system(model, material, _sections_by_element(task1_config, group_sections))
    gravity = float(analysis_config["material"]["g"])
    self_weight = structural_self_weight(
        system, gravity_vector_m_s2=(0.0, -gravity, 0.0)
    )
    expected_weight = -material.rho * sum(
        state.section.A * state.length for state in system.elements.values()
    ) * gravity
    actual_weight = float(np.sum([
        self_weight.global_vector[dofs["UY"]]
        for dofs in system.dof_map.node_dofs.values()
    ]))
    weight_scale = max(abs(expected_weight), 1.0)
    weight_error = abs(actual_weight - expected_weight) / weight_scale
    if weight_error > 1.0e-12:
        raise Task1IterationError(f"Self-weight resultant failed: relative error={weight_error}")

    loads = self_weight.global_vector.copy()
    nodal_load = float(task1_config["design_basis"]["baseline_vertical_load_per_node_N"])
    for node_id in task1_config["design_basis"]["load_nodes"]:
        loads[system.dof_map.node_dofs[node_id]["UY"]] += nodal_load
    static = solve_static(system, loads)
    if not static.diagnostics["full_rank"]:
        raise Task1IterationError(f"Kff is not full rank: {static.diagnostics}")
    balance = equilibrium_residuals(system, loads, static)
    if (
        balance["relative_force_residual"] > 1.0e-8
        or balance["relative_moment_residual"] > 1.0e-8
    ):
        raise Task1IterationError(f"Reaction equilibrium failed: {balance}")

    load_case = MemberLoadCase(
        case_id="task1_baseline_60k_with_self_weight",
        frame_local_line_loads=self_weight.frame_local_line_loads,
        frame_local_equivalent_loads=self_weight.frame_local_equivalent_vectors,
    )
    design = evaluate_member_design(
        system,
        static.displacements,
        task1_config,
        group_sections,
        load_case,
        K=float(task1_config["design_basis"]["effective_length_factor_K"]),
    )
    metrics = _group_metrics(design, task1_config["design_groups"])
    strength_group, strength_values = max(
        metrics.items(), key=lambda item: item[1]["maximum_strength_utilization"]
    )
    del strength_group
    stability_group, stability_values = max(
        metrics.items(), key=lambda item: item[1]["maximum_stability_utilization"]
    )
    del stability_group
    vertical = {
        node_id: abs(float(static.displacements[dofs["UY"]]))
        for node_id, dofs in system.dof_map.node_dofs.items()
    }
    control_node = max(vertical, key=vertical.get)
    return IterationAnalysis(
        section_indices=dict(section_indices),
        total_mass_kg=self_weight.total_mass_kg,
        maximum_vertical_displacement_m=vertical[control_node],
        maximum_vertical_node_id=control_node,
        maximum_strength_utilization=float(strength_values["maximum_strength_utilization"]),
        maximum_strength_member_id=int(strength_values["maximum_strength_member_id"]),
        maximum_stability_utilization=float(stability_values["maximum_stability_utilization"]),
        maximum_stability_member_id=(
            int(stability_values["maximum_stability_member_id"])
            if stability_values["maximum_stability_member_id"] is not None
            else None
        ),
        design=design,
        rank_Kff=int(static.diagnostics["rank"]),
        size_Kff=int(static.diagnostics["size"]),
        condition_number_Kff=float(static.diagnostics["condition_number"]),
        force_balance_error=float(balance["relative_force_residual"]),
        moment_balance_error=float(balance["relative_moment_residual"]),
        self_weight_force_error=weight_error,
    )


def _trial_displacement_upgrade(
    model: dict[str, Any],
    analysis_config: Mapping[str, Any],
    task1_config: Mapping[str, Any],
    candidate_chain: tuple[CHSSection, ...],
    current_indices: Mapping[str, int],
    current: IterationAnalysis,
) -> str:
    maximum_index = len(candidate_chain) - 1
    trials: dict[str, tuple[float, float]] = {}
    for group_id in sorted(current_indices):
        if current_indices[group_id] >= maximum_index:
            continue
        trial_indices = dict(current_indices)
        trial_indices[group_id] += 1
        trial = analyze_assignment(
            model, analysis_config, task1_config, candidate_chain, trial_indices
        )
        trials[group_id] = (
            trial.maximum_vertical_displacement_m,
            trial.total_mass_kg,
        )
    return select_displacement_upgrade(
        current.maximum_vertical_displacement_m,
        current.total_mass_kg,
        trials,
    )


def run_task1_iteration(
    model: dict[str, Any],
    analysis_config: Mapping[str, Any],
    task1_config: Mapping[str, Any],
    catalogue: tuple[CHSSection, ...],
    *,
    maximum_iterations: int | None = None,
) -> Task1IterationResult:
    """Run the baseline-only, monotonic section/self-weight iteration."""

    audit_design_groups(model, dict(task1_config))
    chain = monotonic_candidate_chain(catalogue)
    settings = task1_config["self_weight_iteration"]
    initial_index = int(settings["initial_section_index"])
    if initial_index < 0 or initial_index >= len(chain):
        raise Task1IterationError("Initial section index is outside the candidate chain")
    limit = int(maximum_iterations or settings["maximum_iterations"])
    if limit <= 0:
        raise Task1IterationError("maximum_iterations must be positive")
    indices = {group_id: initial_index for group_id in task1_config["design_groups"]}
    history: list[dict[str, Any]] = []
    previous: IterationAnalysis | None = None
    feasible_streak = 0
    final: IterationAnalysis | None = None

    for iteration in range(1, limit + 1):
        current = analyze_assignment(
            model, analysis_config, task1_config, chain, indices
        )
        final = current
        metrics = _group_metrics(current.design, task1_config["design_groups"])
        constraint_upgrades = choose_constraint_upgrades(indices, metrics, len(chain) - 1)
        displacement_ok = current.maximum_vertical_displacement_m <= float(
            task1_config["design_basis"]["vertical_deflection_limit_m"]
        )
        member_ok = not constraint_upgrades
        upgraded_groups: tuple[str, ...]
        if not member_ok:
            upgraded_groups = constraint_upgrades
        elif not displacement_ok:
            upgraded_groups = (
                _trial_displacement_upgrade(
                    model, analysis_config, task1_config, chain, indices, current
                ),
            )
        else:
            upgraded_groups = ()

        mass_change = (
            abs(current.total_mass_kg - previous.total_mass_kg) / previous.total_mass_kg
            if previous is not None
            else None
        )
        same_assignment = (
            previous is not None and current.section_indices == previous.section_indices
        )
        feasible = member_ok and displacement_ok
        stable = (
            feasible
            and same_assignment
            and mass_change is not None
            and mass_change < float(settings["convergence_mass_relative_tolerance"])
        )
        feasible_streak = feasible_streak + 1 if stable else (1 if feasible else 0)
        converged = feasible_streak >= int(settings["stable_assignment_iterations"])
        history.append(
            {
                "iteration": iteration,
                "total_mass_kg": current.total_mass_kg,
                "relative_mass_change": mass_change,
                "max_strength_utilization": current.maximum_strength_utilization,
                "max_stability_utilization": current.maximum_stability_utilization,
                "max_vertical_displacement_m": current.maximum_vertical_displacement_m,
                "max_vertical_node_id": current.maximum_vertical_node_id,
                "rank_Kff": current.rank_Kff,
                "size_Kff": current.size_Kff,
                "condition_number_Kff": current.condition_number_Kff,
                "force_balance_error": current.force_balance_error,
                "moment_balance_error": current.moment_balance_error,
                "self_weight_force_error": current.self_weight_force_error,
                "upgraded_groups": list(upgraded_groups),
                "section_indices": dict(sorted(current.section_indices.items())),
                "section_vector_hash": section_vector_hash(current.section_indices),
                "feasible_streak": feasible_streak,
                "converged": converged,
            }
        )
        if converged:
            final_sections = {
                group_id: chain[index] for group_id, index in current.section_indices.items()
            }
            return Task1IterationResult(True, tuple(history), current, final_sections, chain)
        if not upgraded_groups and feasible:
            previous = current
            continue
        next_indices = dict(indices)
        for group_id in upgraded_groups:
            next_indices[group_id] += 1
        if any(next_indices[group_id] < indices[group_id] for group_id in indices):
            raise Task1IterationError("Section index downgrade is forbidden")
        previous = current
        indices = next_indices

    assert final is not None
    raise Task1IterationError(
        f"Task-1 did not converge within {limit} iterations; "
        f"last displacement={final.maximum_vertical_displacement_m}, "
        f"strength={final.maximum_strength_utilization}, "
        f"stability={final.maximum_stability_utilization}"
    )


def _csv_value(value: Any) -> Any:
    return json.dumps(value, ensure_ascii=False, sort_keys=True) if isinstance(value, (dict, list)) else value


def _write_csv(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(records[0])
    fieldnames.extend(
        key
        for record in records[1:]
        for key in record
        if key not in fieldnames
    )
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(
            {key: _csv_value(record.get(key)) for key in fieldnames}
            for record in records
        )


def write_task1_raw_results(
    result: Task1IterationResult,
    task1_config: Mapping[str, Any],
    output_directory: str | Path,
) -> None:
    output = Path(output_directory)
    history = [dict(record) for record in result.iterations]
    _write_csv(output / "iteration_history.csv", history)
    assignments: list[dict[str, Any]] = []
    members_by_id = {record["member_id"]: record for record in result.final_analysis.design.members}
    for group_id, member_ids in task1_config["design_groups"].items():
        section = result.final_sections[group_id]
        assignments.append(
            {
                "group_id": group_id,
                "section_id": section.section_id,
                "member_ids": member_ids,
                "element_family": members_by_id[member_ids[0]]["element_family"],
                "area_m2": section.A_m2,
                "Imin_m4": section.Imin_m4,
                "mass_kg_per_m": section.mass_kg_per_m,
                "group_mass_kg": sum(members_by_id[element_id]["mass_kg"] for element_id in member_ids),
            }
        )
    _write_csv(output / "section_assignments.csv", assignments)
    member_records = [dict(record) for record in result.final_analysis.design.members]
    _write_csv(output / "member_checks.csv", member_records)
    controls = [
        {"group_id": group_id, **control}
        for group_id, control in result.final_analysis.design.group_controls.items()
    ]
    _write_csv(output / "group_controls.csv", controls)
    raw = {
        "schema_version": 1,
        "status": "converged" if result.converged else "failed",
        "baseline_only": True,
        "course_level_not_full_gb50017": True,
        "iteration_history": history,
        "section_assignments": assignments,
        "group_controls": controls,
        "member_checks": member_records,
        "summary": {
            "iterations": len(result.iterations),
            "total_mass_kg": result.final_analysis.total_mass_kg,
            "maximum_vertical_displacement_m": result.final_analysis.maximum_vertical_displacement_m,
            "maximum_vertical_node_id": result.final_analysis.maximum_vertical_node_id,
            "maximum_strength_utilization": result.final_analysis.maximum_strength_utilization,
            "maximum_strength_member_id": result.final_analysis.maximum_strength_member_id,
            "maximum_stability_utilization": result.final_analysis.maximum_stability_utilization,
            "maximum_stability_member_id": result.final_analysis.maximum_stability_member_id,
        },
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "task1_design_raw.json").write_text(
        json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def run_project_task1(project_root: str | Path) -> Task1IterationResult:
    root = Path(project_root)
    inputs = load_project_inputs(root / "data/model.json", root / "data/analysis_config.yaml")
    model = load_effective_model(
        root / "data/model.json", root / "data/model_variants/m1.json"
    )
    task1_config = load_task1_design(root / "data/task1_design.yaml")
    catalogue = load_chs_catalogue(
        root / "data/chs_candidates.csv",
        rho_kg_m3=float(inputs.analysis["material"]["rho"]),
    )
    result = run_task1_iteration(model, inputs.analysis, task1_config, catalogue)
    write_task1_raw_results(result, task1_config, root / "results/task1")
    return result


if __name__ == "__main__":
    run_project_task1(Path(__file__).resolve().parents[2])
