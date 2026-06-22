"""Dynamic section analysis and deterministic reoptimization for one deleted topology."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from itertools import combinations
from typing import Any, Mapping

import numpy as np

from bridge.assembly import AssembledSystem, assemble_system
from bridge.design import MemberLoadCase, evaluate_member_design
from bridge.loads import structural_self_weight
from bridge.properties import Material
from bridge.sections import CHSSection
from bridge.static import equilibrium_residuals, solve_static, stiffness_diagnostics
from bridge.task1_iteration import section_vector_hash


@dataclass(frozen=True)
class DynamicAnalysis:
    section_indices: tuple[tuple[str, int], ...]
    section_vector_hash: str
    total_mass_kg: float
    max_strength_utilization: float
    strength_member_id: int
    max_stability_utilization: float
    stability_member_id: int | None
    max_abs_UY_m: float
    displacement_node_id: int
    controlling_design_case: str
    member_envelopes_json: tuple[str, ...]
    section_assignments_json: tuple[str, ...]
    load_case_results_json: tuple[str, ...]
    matrix_diagnostics: dict[str, Any]
    stiffness_gates: dict[str, Any]
    force_balance_error: float
    moment_balance_error: float
    solve_residual_error: float
    feasible: bool
    rejection_reasons: tuple[str, ...]
    result_hash: str


@dataclass(frozen=True)
class ReoptimizationResult:
    converged: bool
    stop_reason: str
    final_analysis: DynamicAnalysis
    repair_vector: tuple[tuple[str, int], ...]
    history: tuple[dict[str, Any], ...]
    assignment_evaluations: int
    cache_hits: int


class AssignmentCache:
    def __init__(self) -> None:
        self.values: dict[str, DynamicAnalysis] = {}
        self.hits = 0
        self.evaluations = 0

    def get(self, key: str) -> DynamicAnalysis | None:
        value = self.values.get(key)
        if value is not None:
            self.hits += 1
        return value

    def put(self, key: str, value: DynamicAnalysis) -> None:
        self.values[key] = value
        self.evaluations += 1


def _material(analysis: Mapping[str, Any]) -> Material:
    item = analysis["material"]
    return Material(
        E=float(item["E"]), nu=float(item["nu"]), rho=float(item["rho"]), name=str(item["name"])
    )


def _element_sections(
    groups: Mapping[str, tuple[int, ...]],
    indices: Mapping[str, int],
    chain: tuple[CHSSection, ...],
) -> tuple[dict[str, CHSSection], dict[int, Any]]:
    group_sections = {group_id: chain[indices[group_id]] for group_id in groups}
    element_sections = {
        member_id: group_sections[group_id].kernel_section()
        for group_id, members in groups.items()
        for member_id in members
    }
    return group_sections, element_sections


def _diagnostic_loads(system: AssembledSystem, load_nodes: tuple[int, ...]) -> dict[str, np.ndarray]:
    coordinates = {int(node["id"]): node["xyz"] for node in system.model["nodes"]}
    cases: dict[str, np.ndarray] = {}
    transverse = np.zeros(system.dof_map.ndof)
    torsion = np.zeros(system.dof_map.ndof)
    for node_id in load_nodes:
        transverse[system.dof_map.node_dofs[node_id]["UZ"]] = 1.0
        torsion[system.dof_map.node_dofs[node_id]["UY"]] = (
            -1.0 if coordinates[node_id][2] == 0.0 else 1.0
        )
    cases["unit_transverse"] = transverse
    cases["unit_torsion"] = torsion
    for node_id in (25, 26, 27):
        for direction in ("UX", "UY", "UZ"):
            load = np.zeros(system.dof_map.ndof)
            load[system.dof_map.node_dofs[node_id][direction]] = 1.0
            cases[f"node_{node_id}_{direction}"] = load
    return cases


def _matrix_and_stiffness_gates(
    system: AssembledSystem,
    t0_rules: Mapping[str, Any],
    gates: Mapping[str, Any],
    load_nodes: tuple[int, ...],
) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    constrained = set(system.dof_map.constrained_dofs(system.model["supports"]))
    free = np.asarray([index for index in range(system.dof_map.ndof) if index not in constrained])
    kff = system.K[np.ix_(free, free)]
    diagnostics = stiffness_diagnostics(kff)
    k_norm = max(float(np.linalg.norm(system.K, ord=np.inf)), 1.0)
    m_norm = max(float(np.linalg.norm(system.M, ord=np.inf)), 1.0)
    k_symmetry = float(np.linalg.norm(system.K - system.K.T, ord=np.inf) / k_norm)
    m_symmetry = float(np.linalg.norm(system.M - system.M.T, ord=np.inf) / m_norm)
    row_norms = np.linalg.norm(kff, ord=np.inf, axis=1)
    isolated = [int(free[index]) for index, value in enumerate(row_norms) if value <= diagnostics["zero_tolerance"]]
    matrix = {
        **diagnostics,
        "total_dof_count": system.dof_map.ndof,
        "free_dof_count": len(free),
        "K_symmetry_relative": k_symmetry,
        "M_symmetry_relative": m_symmetry,
        "isolated_free_dofs": isolated,
    }
    reasons: list[str] = []
    if not diagnostics["full_rank"]:
        reasons.append("Kff_not_full_rank")
    if diagnostics["zero_mode_count"]:
        reasons.append("zero_stiffness_modes")
    if isolated:
        reasons.append("isolated_free_dofs")
    if k_symmetry > float(gates["matrix_symmetry_relative"]):
        reasons.append("K_not_symmetric")
    if m_symmetry > float(gates["matrix_symmetry_relative"]):
        reasons.append("M_not_symmetric")
    if diagnostics["minimum_singular_value"] < float(gates["minimum_singular_value"]):
        reasons.append("minimum_singular_value_90_percent")
    stiffness: dict[str, Any] = {
        "minimum_singular_value": diagnostics["minimum_singular_value"],
        "minimum_singular_value_ratio": (
            diagnostics["minimum_singular_value"]
            / float(t0_rules["fixed_baseline"]["stiffness_diagnostics"]["minimum_singular_value"])
        ),
    }
    if diagnostics["full_rank"] and not isolated:
        cases = _diagnostic_loads(system, load_nodes)
        flexibilities = {}
        solutions = {}
        for name, load in cases.items():
            result = solve_static(system, load)
            solutions[name] = result
            flexibilities[name] = float(load @ result.displacements)
        limits = t0_rules["hard_gates_for_future_candidates"]["flexibility_limits"]
        ratios = {
            name: value / float(limits[name]["baseline"])
            for name, value in flexibilities.items()
        }
        for name, value in flexibilities.items():
            if value > float(limits[name]["maximum_candidate"]):
                reasons.append(f"flexibility_limit:{name}")
        lateral = cases["unit_transverse"]
        cross = float(lateral @ solutions["unit_torsion"].displacements)
        gamma_signed = cross / np.sqrt(
            flexibilities["unit_transverse"] * flexibilities["unit_torsion"]
        )
        gamma = abs(float(gamma_signed))
        if gamma > float(gates["coupling_limit_relative_10_percent"]):
            reasons.append("lateral_torsional_coupling_limit")
        stiffness.update(
            {
                "flexibilities": flexibilities,
                "flexibility_ratios": ratios,
                "worst_local_flexibility_ratio": max(
                    value for name, value in ratios.items() if name.startswith("node_")
                ),
                "lateral_flexibility_ratio": ratios["unit_transverse"],
                "torsional_flexibility_ratio": ratios["unit_torsion"],
                "coupling_signed": float(gamma_signed),
                "coupling_absolute": gamma,
                "coupling_ratio": gamma / float(gates["coupling_baseline"]),
            }
        )
    return matrix, stiffness, reasons


def _envelope_members(case_members: Mapping[str, tuple[dict[str, Any], ...]]) -> tuple[str, ...]:
    case_ids = tuple(case_members)
    member_ids = sorted(record["member_id"] for record in case_members[case_ids[0]])
    by_case = {
        case_id: {record["member_id"]: record for record in records}
        for case_id, records in case_members.items()
    }
    rows = []
    force_fields = (
        "N_max_N", "N_min_N", "Vy_abs_max_N", "Vz_abs_max_N", "T_abs_max_Nm",
        "My_abs_max_Nm", "Mz_abs_max_Nm",
    )
    for member_id in member_ids:
        records = {case_id: by_case[case_id][member_id] for case_id in case_ids}
        governing_case = max(records, key=lambda name: records[name]["governing_utilization"])
        strength_case = max(records, key=lambda name: records[name]["strength_utilization"])
        compression = {
            name: record for name, record in records.items()
            if record["stability_utilization"] is not None
        }
        stability_case = (
            max(compression, key=lambda name: compression[name]["stability_utilization"])
            if compression else None
        )
        envelope = dict(records[governing_case])
        for field in force_fields:
            values = [record[field] for record in records.values() if record.get(field) is not None]
            if values:
                envelope[field] = max(values, key=abs) if field.startswith("N_") else max(values)
        envelope.update(
            {
                "governing_design_case": governing_case,
                "strength_control_case": strength_case,
                "stability_control_case": stability_case,
                "strength_utilization": float(records[strength_case]["strength_utilization"]),
                "stability_utilization": (
                    float(compression[stability_case]["stability_utilization"])
                    if stability_case else None
                ),
                "governing_utilization": max(
                    float(records[strength_case]["strength_utilization"]),
                    float(compression[stability_case]["stability_utilization"])
                    if stability_case else 0.0,
                ),
                "case_results": records,
            }
        )
        rows.append(json.dumps(envelope, sort_keys=True, separators=(",", ":"), allow_nan=False))
    return tuple(rows)


def analyze_dynamic_assignment(
    model: dict[str, Any],
    groups: Mapping[str, tuple[int, ...]],
    indices: Mapping[str, int],
    chain: tuple[CHSSection, ...],
    analysis_config: Mapping[str, Any],
    design_cases: Mapping[str, tuple[int, ...]],
    vertical_load_per_node_N: float,
    t0_rules: Mapping[str, Any],
    gates: Mapping[str, Any],
    K_factor: float = 1.0,
) -> DynamicAnalysis:
    group_sections, element_sections = _element_sections(groups, indices, chain)
    system = assemble_system(model, _material(analysis_config), element_sections)
    gravity = float(analysis_config["material"]["g"])
    self_weight = structural_self_weight(system, gravity_vector_m_s2=(0.0, -gravity, 0.0))
    matrix, stiffness, reasons = _matrix_and_stiffness_gates(
        system, t0_rules, gates, tuple(analysis_config["static_design"]["load_nodes"])
    )
    case_members = {}
    case_results = []
    max_force_balance = max_moment_balance = max_solve_residual = 0.0
    vertical_controls = []
    if matrix["full_rank"] and not matrix["isolated_free_dofs"]:
        design_config = {
            "design_groups": {key: list(value) for key, value in groups.items()},
            "design_basis": {"fy_Pa": 235.0e6, "effective_length_factor_K": K_factor},
        }
        for case_id, nodes in design_cases.items():
            loads = self_weight.global_vector.copy()
            for node_id in nodes:
                loads[system.dof_map.node_dofs[node_id]["UY"]] += vertical_load_per_node_N
            static = solve_static(system, loads)
            balance = equilibrium_residuals(system, loads, static)
            free = np.asarray(static.free_dofs, dtype=int)
            reduced_residual = (
                system.K[np.ix_(free, free)] @ static.displacements[free] - loads[free]
            )
            solve_residual = float(
                np.linalg.norm(reduced_residual)
                / max(float(np.linalg.norm(loads[free])), 1.0)
            )
            max_force_balance = max(max_force_balance, float(balance["relative_force_residual"]))
            max_moment_balance = max(max_moment_balance, float(balance["relative_moment_residual"]))
            max_solve_residual = max(max_solve_residual, solve_residual)
            if balance["relative_force_residual"] > float(gates["force_balance_relative"]):
                reasons.append(f"force_balance:{case_id}")
            if balance["relative_moment_residual"] > float(gates["moment_balance_relative"]):
                reasons.append(f"moment_balance:{case_id}")
            if solve_residual > float(gates["solve_residual_relative"]):
                reasons.append(f"solve_residual:{case_id}")
            design = evaluate_member_design(
                system,
                static.displacements,
                design_config,
                group_sections,
                MemberLoadCase(
                    case_id=case_id,
                    frame_local_line_loads=self_weight.frame_local_line_loads,
                    frame_local_equivalent_loads=self_weight.frame_local_equivalent_vectors,
                ),
                K=K_factor,
            )
            case_members[case_id] = design.members
            translations = {
                node_id: {
                    direction: abs(float(static.displacements[dofs[direction]]))
                    for direction in ("UX", "UY", "UZ")
                }
                for node_id, dofs in system.dof_map.node_dofs.items()
            }
            control_node = max(translations, key=lambda node: translations[node]["UY"])
            vertical_controls.append((translations[control_node]["UY"], control_node, case_id))
            case_results.append(
                json.dumps(
                    {
                        "case_id": case_id,
                        "load_nodes": list(nodes),
                        "self_weight_N": -self_weight.expected_force_vector_N[1],
                        "max_abs_UY_m": translations[control_node]["UY"],
                        "max_abs_UZ_m": max(value["UZ"] for value in translations.values()),
                        "max_translation_m": max(
                            np.linalg.norm(list(value.values())) for value in translations.values()
                        ),
                        "force_balance_error": balance["relative_force_residual"],
                        "moment_balance_error": balance["relative_moment_residual"],
                        "solve_residual_error": solve_residual,
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                )
            )
    member_envelopes = _envelope_members(case_members) if case_members else ()
    members = [json.loads(item) for item in member_envelopes]
    if members:
        strength = max(members, key=lambda record: record["strength_utilization"])
        compression = [record for record in members if record["stability_utilization"] is not None]
        stability = max(compression, key=lambda record: record["stability_utilization"])
        vertical, vertical_node, vertical_case = max(vertical_controls)
        if strength["strength_utilization"] > float(gates["strength_limit"]):
            reasons.append("strength_limit")
        if stability["stability_utilization"] > float(gates["stability_limit"]):
            reasons.append("stability_limit")
        if vertical > float(gates["vertical_displacement_limit_m"]):
            reasons.append("vertical_displacement_limit")
    else:
        strength = {"strength_utilization": float("inf"), "member_id": -1}
        stability = {"stability_utilization": float("inf"), "member_id": -1}
        vertical, vertical_node, vertical_case = float("inf"), -1, "not_solved"
    assignments = tuple(
        json.dumps(
            {
                "group_id": group_id,
                "section_index": indices[group_id],
                "section_id": chain[indices[group_id]].section_id,
                "member_ids": list(groups[group_id]),
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        for group_id in sorted(groups)
    )
    values = {
        "section_vector_hash": section_vector_hash(indices),
        "total_mass_kg": self_weight.total_mass_kg,
        "max_strength_utilization": float(strength["strength_utilization"]),
        "strength_member_id": int(strength["member_id"]),
        "max_stability_utilization": float(stability["stability_utilization"]),
        "stability_member_id": int(stability["member_id"]),
        "max_abs_UY_m": vertical,
        "displacement_node_id": vertical_node,
        "controlling_design_case": vertical_case,
        "matrix_diagnostics": matrix,
        "stiffness_gates": stiffness,
        "force_balance_error": max_force_balance,
        "moment_balance_error": max_moment_balance,
        "solve_residual_error": max_solve_residual,
        "rejection_reasons": sorted(set(reasons)),
    }
    result_hash = hashlib.sha256(
        json.dumps(values, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()
    return DynamicAnalysis(
        tuple(sorted((key, int(value)) for key, value in indices.items())),
        values["section_vector_hash"], self_weight.total_mass_kg,
        values["max_strength_utilization"], values["strength_member_id"],
        values["max_stability_utilization"], values["stability_member_id"],
        vertical, vertical_node, vertical_case, member_envelopes, assignments,
        tuple(case_results), matrix, stiffness, max_force_balance, max_moment_balance,
        max_solve_residual,
        not reasons, tuple(sorted(set(reasons))), result_hash,
    )


def reoptimize_topology(
    model: dict[str, Any],
    groups: Mapping[str, tuple[int, ...]],
    initial_indices: Mapping[str, int],
    chain: tuple[CHSSection, ...],
    analysis_config: Mapping[str, Any],
    design_cases: Mapping[str, tuple[int, ...]],
    vertical_load_per_node_N: float,
    t0_rules: Mapping[str, Any],
    gates: Mapping[str, Any],
    resources: Mapping[str, Any],
) -> ReoptimizationResult:
    cache = AssignmentCache()
    limit = int(resources["maximum_assignment_evaluations_per_candidate"])
    history: list[dict[str, Any]] = []
    coordinates = {
        int(node["id"]): np.asarray(node["xyz"], dtype=float) for node in model["nodes"]
    }
    elements = {int(element["id"]): element for element in model["elements"]}
    group_lengths = {}
    for group_id, members in groups.items():
        total = 0.0
        for member_id in members:
            element = elements[member_id]
            total += float(
                np.linalg.norm(
                    coordinates[int(element["n2"])] - coordinates[int(element["n1"])]
                )
            )
        group_lengths[group_id] = total

    def predicted_mass(indices: Mapping[str, int]) -> float:
        return sum(
            group_lengths[group_id] * chain[index].mass_kg_per_m
            for group_id, index in indices.items()
        )

    def evaluate(indices: Mapping[str, int]) -> DynamicAnalysis:
        key = section_vector_hash(indices)
        cached = cache.get(key)
        if cached is not None:
            return cached
        if cache.evaluations >= limit:
            raise RuntimeError("incomplete_limit_reached")
        result = analyze_dynamic_assignment(
            model, groups, indices, chain, analysis_config, design_cases,
            vertical_load_per_node_N, t0_rules, gates,
        )
        cache.put(key, result)
        return result

    indices = dict(initial_indices)
    repair_vector: dict[str, int] | None = None
    stable = 0
    previous_hash = None
    for iteration in range(1, int(resources["maximum_repair_iterations"]) + 1):
        current = evaluate(indices)
        member_reasons = {reason for reason in current.rejection_reasons if reason in {
            "strength_limit", "stability_limit", "vertical_displacement_limit"
        }}
        non_design_reasons = set(current.rejection_reasons) - member_reasons
        if non_design_reasons:
            return ReoptimizationResult(False, "non_design_gate_failed_during_repair", current,
                                        tuple(sorted(indices.items())), tuple(history),
                                        cache.evaluations, cache.hits)
        upgraded: tuple[str, ...] = ()
        if "strength_limit" in member_reasons or "stability_limit" in member_reasons:
            members = [json.loads(item) for item in current.member_envelopes_json]
            violating = {
                record["group_id"] for record in members
                if record["strength_utilization"] > 1.0
                or (record["stability_utilization"] is not None
                    and record["stability_utilization"] > 1.0)
            }
            if any(indices[group] >= len(chain) - 1 for group in violating):
                return ReoptimizationResult(False, "maximum_section_still_infeasible", current,
                                            tuple(sorted(indices.items())), tuple(history),
                                            cache.evaluations, cache.hits)
            upgraded = tuple(sorted(violating))
        elif "vertical_displacement_limit" in member_reasons:
            trials = []
            for group_id in sorted(groups):
                if indices[group_id] >= len(chain) - 1:
                    continue
                trial_indices = dict(indices)
                trial_indices[group_id] += 1
                trial = evaluate(trial_indices)
                delta_mass = trial.total_mass_kg - current.total_mass_kg
                delta_u = current.max_abs_UY_m - trial.max_abs_UY_m
                if delta_mass > 0.0 and delta_u > 0.0:
                    trials.append((delta_u / delta_mass, group_id))
            if not trials:
                return ReoptimizationResult(False, "no_displacement_upgrade", current,
                                            tuple(sorted(indices.items())), tuple(history),
                                            cache.evaluations, cache.hits)
            upgraded = (max(trials)[1],)
        else:
            stable = stable + 1 if previous_hash == current.section_vector_hash else 1
            if stable >= 2:
                repair_vector = dict(indices)
                history.append({"stage": "R1", "iteration": iteration, "mass_kg": current.total_mass_kg,
                                "section_vector_hash": current.section_vector_hash, "upgraded_groups": [],
                                "converged": True})
                break
        history.append({"stage": "R1", "iteration": iteration, "mass_kg": current.total_mass_kg,
                        "section_vector_hash": current.section_vector_hash,
                        "upgraded_groups": list(upgraded), "converged": False})
        previous_hash = current.section_vector_hash
        for group_id in upgraded:
            indices[group_id] += 1
    if repair_vector is None:
        current = evaluate(indices)
        return ReoptimizationResult(False, "repair_iteration_limit", current,
                                    tuple(sorted(indices.items())), tuple(history),
                                    cache.evaluations, cache.hits)

    # R2: deterministic one-group downgrades.
    indices = dict(repair_vector)
    for step in range(1, int(resources["maximum_single_accepts"]) + 2):
        current = evaluate(indices)
        trials = []
        for group_id in sorted(groups):
            if indices[group_id] == 0:
                continue
            trial_indices = dict(indices)
            trial_indices[group_id] -= 1
            trial = evaluate(trial_indices)
            if trial.feasible and trial.total_mass_kg < current.total_mass_kg - 1.0e-9:
                trials.append((trial.total_mass_kg, trial.max_stability_utilization,
                               trial.max_strength_utilization, trial.max_abs_UY_m, group_id,
                               trial_indices, trial))
        if not trials:
            history.append({"stage": "R2", "step": step, "accepted": None,
                            "mass_kg": current.total_mass_kg, "converged": True})
            break
        if step > int(resources["maximum_single_accepts"]):
            return ReoptimizationResult(False, "single_accept_limit", current,
                                        tuple(sorted(repair_vector.items())), tuple(history),
                                        cache.evaluations, cache.hits)
        selected = min(trials)
        indices = selected[-2]
        history.append({"stage": "R2", "step": step, "accepted": selected[4],
                        "mass_kg": selected[-1].total_mass_kg,
                        "section_vector_hash": selected[-1].section_vector_hash,
                        "converged": False})

    # R3: pair downgrades and one-down/one-up swaps.
    caps = {group_id: min(repair_vector[group_id] + 1, len(chain) - 1) for group_id in groups}
    for step in range(1, int(resources["maximum_joint_accepts"]) + 2):
        current = evaluate(indices)
        proposals: list[tuple[str, tuple[str, ...], dict[str, int]]] = []
        down = [group for group in sorted(groups) if indices[group] > 0]
        for first, second in combinations(down, 2):
            trial = dict(indices)
            trial[first] -= 1
            trial[second] -= 1
            proposals.append(("PAIR", (first, second), trial))
        up = [group for group in sorted(groups) if indices[group] < caps[group]]
        for lower in down:
            for raise_group in up:
                if lower == raise_group:
                    continue
                trial = dict(indices)
                trial[lower] -= 1
                trial[raise_group] += 1
                proposals.append(("SWAP", (lower, raise_group), trial))
        unique = {}
        for kind, changed, trial_indices in proposals:
            unique.setdefault(section_vector_hash(trial_indices), (kind, changed, trial_indices))
        trials = []
        for kind, changed, trial_indices in unique.values():
            if predicted_mass(trial_indices) >= current.total_mass_kg - 1.0e-9:
                continue
            trial = evaluate(trial_indices)
            if trial.feasible and trial.total_mass_kg < current.total_mass_kg - 1.0e-9:
                trials.append((trial.total_mass_kg, trial.max_stability_utilization,
                               trial.max_strength_utilization, trial.max_abs_UY_m,
                               0 if kind == "PAIR" else 1, changed, trial_indices, trial))
        if not trials:
            history.append({"stage": "R3", "step": step, "accepted": None,
                            "mass_kg": current.total_mass_kg, "converged": True})
            return ReoptimizationResult(True, "complete_local_neighborhood", current,
                                        tuple(sorted(repair_vector.items())), tuple(history),
                                        cache.evaluations, cache.hits)
        if step > int(resources["maximum_joint_accepts"]):
            return ReoptimizationResult(False, "joint_accept_limit", current,
                                        tuple(sorted(repair_vector.items())), tuple(history),
                                        cache.evaluations, cache.hits)
        selected = min(trials)
        indices = selected[-2]
        history.append({"stage": "R3", "step": step,
                        "accepted": {"type": "PAIR" if selected[4] == 0 else "SWAP",
                                     "groups": list(selected[5])},
                        "mass_kg": selected[-1].total_mass_kg,
                        "section_vector_hash": selected[-1].section_vector_hash,
                        "converged": False})
    raise AssertionError("unreachable")
