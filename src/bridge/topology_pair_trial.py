"""T2A approved red-pair topology trials with complete reoptimization."""

from __future__ import annotations

import copy
import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import yaml

from bridge.config import load_project_inputs
from bridge.joint_section_search import _write_csv
from bridge.model_variant import load_effective_model
from bridge.task2_baseline import Task2BaselineError, load_task2_baseline
from bridge.topology_audit import _quick_gate
from bridge.topology_reoptimization import DynamicAnalysis, ReoptimizationResult
from bridge.topology_reoptimization import analyze_dynamic_assignment, reoptimize_topology
from bridge.topology_single_delete import (
    _analysis_summary,
    _filter_groups,
    _fixed_indices,
    _git,
    _read_csv,
    _result_hash,
    _t1_frozen_hashes,
    _topology_hash,
)


@dataclass(frozen=True)
class PairTrialResult:
    candidate_id: str
    topology_groups: tuple[str, str]
    removed_member_ids: tuple[int, ...]
    topology_hash: str
    remaining_member_count: int
    expected_remaining_member_count: int
    removed_raw_mass_kg: float
    quick_gate_pass: bool
    quick_gate_reasons: tuple[str, ...]
    fem_solved: bool
    preoptimization_analysis: DynamicAnalysis | None
    reoptimization: ReoptimizationResult | None
    reoptimization_converged: bool
    reoptimized_mass_kg: float | None
    net_reduction_from_m_section_kg: float | None
    improvement_over_best_single_kg: float | None
    mechanically_feasible: bool
    improves_best_single: bool
    rejection_reasons: tuple[str, ...]
    result_hash: str


def load_t2a_config(path: str | Path) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as stream:
        config = yaml.safe_load(stream)
    if not isinstance(config, dict) or config.get("schema_version") != 1:
        raise Task2BaselineError("Unsupported T2A configuration")
    scope = config["scope"]
    if not scope["independent_pair_trials"] or scope["auto_accept_topology"]:
        raise Task2BaselineError("T2A must remain independent and must not auto-accept topology")
    if any(
        scope[key]
        for key in ("triple_group_search", "include_red_xz_04", "include_blue_groups", "modal_analysis")
    ):
        raise Task2BaselineError("T2A scope exceeds the approved red-pair trial")
    pairs = tuple(tuple(sorted(str(value) for value in pair)) for pair in config["approved_pairs"])
    approved = (
        ("RED_XZ_01", "RED_XZ_02"),
        ("RED_XZ_01", "RED_XZ_03"),
        ("RED_XZ_02", "RED_XZ_03"),
    )
    if pairs != approved:
        raise Task2BaselineError("T2A approved pair list changed")
    return config


def _t2a_frozen_hashes(root: Path) -> dict[str, str]:
    hashes = _t1_frozen_hashes(root)
    for path in sorted((root / "results/task2/topology_single_delete").rglob("*")):
        if path.is_file():
            hashes[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def _record_map(root: Path, config: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    return {
        row["topology_group_id"]: row
        for row in _read_csv(root / str(config["t0_candidates"]))
    }


def _member_ids(record: Mapping[str, str]) -> frozenset[int]:
    return frozenset(int(value) for value in json.loads(record["member_ids"]))


def _best_single_mass(root: Path, config: Mapping[str, Any]) -> float:
    records = _read_csv(root / str(config["t1_candidate_summary"]))
    record = next(row for row in records if row["topology_group_id"] == "RED_XZ_02")
    if record["feasible"].lower() != "true":
        raise Task2BaselineError("Approved best single candidate is not feasible in T1 results")
    return float(record["reoptimized_mass_kg"])


def _pair_conflicts(first: Mapping[str, str], second: Mapping[str, str]) -> tuple[str, ...]:
    conflicts = []
    first_id = first["topology_group_id"]
    second_id = second["topology_group_id"]
    if first["mutually_exclusive_with"] == second_id or second["mutually_exclusive_with"] == first_id:
        conflicts.append("groups_mutually_exclusive")
    return tuple(conflicts)


def evaluate_pair_candidate(
    pair: tuple[str, str],
    records: Mapping[str, dict[str, str]],
    baseline: Any,
    base_model: dict[str, Any],
    analysis: Mapping[str, Any],
    fixed_indices: Mapping[str, int],
    fixed_summary: Mapping[str, Any],
    best_single_mass: float,
    mandatory: frozenset[int],
    candidate_members: frozenset[int],
    t0_rules: Mapping[str, Any],
    config: Mapping[str, Any],
) -> PairTrialResult:
    groups_pair = tuple(sorted(pair))
    candidate_id = "PAIR_" + "__".join(groups_pair)
    first, second = (records[group_id] for group_id in groups_pair)
    first_members = _member_ids(first)
    second_members = _member_ids(second)
    removed = first_members | second_members
    removed_ids = tuple(sorted(removed))
    quick_reasons = list(_pair_conflicts(first, second))
    if first_members & second_members:
        quick_reasons.append("group_members_overlap")
    if not removed <= candidate_members:
        quick_reasons.append("removed_members_not_all_candidates")
    if removed & mandatory:
        quick_reasons.append("mandatory_member_removed")
    if removed & {62, 68, 93}:
        quick_reasons.append("geometric_dedup_member_used")
    expected_remaining = 94 - len(removed)
    model = copy.deepcopy(base_model)
    model["elements"] = [element for element in model["elements"] if element["id"] not in removed]
    if len(model["elements"]) != expected_remaining:
        quick_reasons.append("remaining_member_count_formula")
    quick_reasons.extend(_quick_gate(base_model, removed_ids, set(mandatory)))
    dynamic_groups = _filter_groups(baseline, removed)
    covered = [member for members in dynamic_groups.values() for member in members]
    remaining_ids = {int(element["id"]) for element in model["elements"]}
    if len(covered) != len(set(covered)) or set(covered) != remaining_ids:
        quick_reasons.append("filtered_group_coverage")
    topology_hash = _topology_hash(baseline.hashes.topology_hash, model, removed_ids)
    removed_raw_mass = float(first["total_mass_kg"]) + float(second["total_mass_kg"])
    quick_reasons = sorted(set(quick_reasons))
    if quick_reasons:
        values = {
            "candidate_id": candidate_id,
            "topology_groups": groups_pair,
            "topology_hash": topology_hash,
            "quick_gate_reasons": quick_reasons,
        }
        return PairTrialResult(
            candidate_id, groups_pair, removed_ids, topology_hash, len(model["elements"]),
            expected_remaining, removed_raw_mass, False, tuple(quick_reasons), False,
            None, None, False, None, None, None, False, False,
            tuple(quick_reasons), _result_hash(values),
        )
    design_cases = {
        key: tuple(int(value) for value in values)
        for key, values in config["design_cases"].items()
        if key != "vertical_load_per_node_N"
    }
    pre = analyze_dynamic_assignment(
        model, dynamic_groups, fixed_indices, baseline.candidate_chain, analysis, design_cases,
        float(config["design_cases"]["vertical_load_per_node_N"]), t0_rules, config["gates"],
    )
    design_reasons = {"strength_limit", "stability_limit", "vertical_displacement_limit"}
    pre_hard_reasons = tuple(reason for reason in pre.rejection_reasons if reason not in design_reasons)
    rejection_reasons = list(pre_hard_reasons)
    reoptimization = None
    if not pre_hard_reasons:
        try:
            reoptimization = reoptimize_topology(
                model, dynamic_groups, fixed_indices, baseline.candidate_chain, analysis,
                design_cases, float(config["design_cases"]["vertical_load_per_node_N"]),
                t0_rules, config["gates"], config["resources"],
            )
        except RuntimeError as exc:
            if str(exc) != "incomplete_limit_reached":
                raise
            rejection_reasons.append("incomplete_limit_reached")
    final = reoptimization.final_analysis if reoptimization else pre
    converged = bool(reoptimization and reoptimization.converged)
    if reoptimization and not reoptimization.converged:
        rejection_reasons.append(reoptimization.stop_reason)
    rejection_reasons.extend(final.rejection_reasons)
    mass = final.total_mass_kg if converged else None
    baseline_mass = float(fixed_summary["M_section_kg"])
    net_reduction = baseline_mass - mass if mass is not None else None
    improvement = best_single_mass - mass if mass is not None else None
    mechanical_mass_limit = float(
        config["classification"]["mechanically_feasible_mass_limit_kg"]
    )
    best_single_limit = float(config["classification"]["improves_best_single_mass_limit_kg"])
    if mass is not None and mass >= mechanical_mass_limit:
        rejection_reasons.append("no_net_reoptimized_mass_reduction")
    rejection_reasons = sorted(set(rejection_reasons))
    mechanically_feasible = bool(converged and not rejection_reasons and mass < mechanical_mass_limit)
    improves_best_single = bool(mechanically_feasible and mass < best_single_limit)
    values = {
        "candidate_id": candidate_id,
        "topology_groups": groups_pair,
        "topology_hash": topology_hash,
        "pre_result_hash": pre.result_hash,
        "final_result_hash": final.result_hash,
        "reoptimized_mass_kg": mass,
        "mechanically_feasible": mechanically_feasible,
        "improves_best_single": improves_best_single,
        "rejection_reasons": rejection_reasons,
    }
    return PairTrialResult(
        candidate_id, groups_pair, removed_ids, topology_hash, len(model["elements"]),
        expected_remaining, removed_raw_mass, True, (), True, pre, reoptimization,
        converged, mass, net_reduction, improvement, mechanically_feasible,
        improves_best_single, tuple(rejection_reasons), _result_hash(values),
    )


def run_t2a(project_root: str | Path) -> tuple[PairTrialResult, ...]:
    root = Path(project_root).resolve()
    config = load_t2a_config(root / "data/task2_topology_pair_trial.yaml")
    if _git(root, "rev-parse", "HEAD") != str(config["source_commit"]):
        raise Task2BaselineError("T2A must start from the approved T1 commit")
    hashes_before = _t2a_frozen_hashes(root)
    baseline = load_task2_baseline(root, root / str(config["baseline_config"]))
    fixed_indices, fixed_summary = _fixed_indices(root)
    inputs = load_project_inputs(root / "data/model.json", root / "data/analysis_config.yaml")
    model = load_effective_model(root / "data/model.json", root / "data/model_variants/m1.json")
    records = _record_map(root, config)
    mandatory = frozenset(
        int(record["member_id"]) for record in _read_csv(root / str(config["t0_mandatory"]))
    )
    candidate_members = frozenset(
        member for record in records.values() for member in _member_ids(record)
    )
    t0_rules = json.loads((root / str(config["t0_rules"])).read_text(encoding="utf-8"))
    best_single_mass = _best_single_mass(root, config)
    results = []
    total_evaluations = 0
    for raw_pair in config["approved_pairs"]:
        pair = tuple(sorted(str(value) for value in raw_pair))
        result = evaluate_pair_candidate(
            pair, records, baseline, model, inputs.analysis, fixed_indices, fixed_summary,
            best_single_mass, mandatory, candidate_members, t0_rules, config,
        )
        results.append(result)
        total_evaluations += (
            1 + result.reoptimization.assignment_evaluations
            if result.reoptimization else int(result.fem_solved)
        )
        if total_evaluations > int(config["resources"]["maximum_assignment_evaluations_total"]):
            raise RuntimeError("incomplete_limit_reached")
    if _t2a_frozen_hashes(root) != hashes_before:
        raise Task2BaselineError("Frozen files changed during T2A")
    return tuple(results)


def write_t2a_results(results: tuple[PairTrialResult, ...], project_root: str | Path) -> None:
    root = Path(project_root).resolve()
    output = root / "results/task2/topology_pair_trial"
    output.mkdir(parents=True, exist_ok=True)
    config_path = root / "data/task2_topology_pair_trial.yaml"
    config = load_t2a_config(config_path)
    frozen = _t2a_frozen_hashes(root)
    config_hash = hashlib.sha256(config_path.read_bytes()).hexdigest()
    frozen_hashes_hash = _result_hash(frozen)
    fixed_indices, fixed_summary = _fixed_indices(root)
    best_single_mass = _best_single_mass(root, config)
    baseline_payload = {
        "source_commit": config["source_commit"],
        "M_section_kg": float(fixed_summary["M_section_kg"]),
        "best_single_group": "RED_XZ_02",
        "best_single_mass_kg": best_single_mass,
        "fixed_section_vector_hash": fixed_summary["final_evaluation"]["section_vector_hash"],
        "fixed_result_hash": fixed_summary["final_evaluation"]["result_hash"],
        "frozen_file_hashes": frozen,
        "approved_pairs": config["approved_pairs"],
        "design_cases": config["design_cases"],
        "gates": config["gates"],
    }
    (output / "baseline.json").write_text(
        json.dumps(baseline_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    summary_rows: list[dict[str, Any]] = []
    quick_rows: list[dict[str, Any]] = []
    matrix_rows: list[dict[str, Any]] = []
    stiffness_rows: list[dict[str, Any]] = []
    history_rows: list[dict[str, Any]] = []
    member_rows: list[dict[str, Any]] = []
    assignment_rows: list[dict[str, Any]] = []
    for result in results:
        final = result.reoptimization.final_analysis if result.reoptimization else result.preoptimization_analysis
        assignment_evaluations = (
            1 + result.reoptimization.assignment_evaluations
            if result.reoptimization else int(result.fem_solved)
        )
        row = {
            "candidate_id": result.candidate_id,
            "topology_groups": result.topology_groups,
            "removed_member_ids": result.removed_member_ids,
            "removed_member_count": len(result.removed_member_ids),
            "remaining_member_count": result.remaining_member_count,
            "expected_remaining_member_count": result.expected_remaining_member_count,
            "removed_raw_mass_kg": result.removed_raw_mass_kg,
            "quick_gate_pass": result.quick_gate_pass,
            "matrix_gate_pass": bool(final and final.matrix_diagnostics["full_rank"]),
            "fem_solved": result.fem_solved,
            "sigma_ratio": final.stiffness_gates.get("minimum_singular_value_ratio") if final else None,
            "lateral_flexibility_ratio": final.stiffness_gates.get("lateral_flexibility_ratio") if final else None,
            "torsional_flexibility_ratio": final.stiffness_gates.get("torsional_flexibility_ratio") if final else None,
            "worst_local_flexibility_ratio": final.stiffness_gates.get("worst_local_flexibility_ratio") if final else None,
            "coupling_abs": final.stiffness_gates.get("coupling_absolute") if final else None,
            "reoptimization_converged": result.reoptimization_converged,
            "reoptimized_mass_kg": result.reoptimized_mass_kg,
            "net_reduction_from_M_section_kg": result.net_reduction_from_m_section_kg,
            "improvement_over_RED_XZ_02_kg": result.improvement_over_best_single_kg,
            "max_strength_utilization": final.max_strength_utilization if final else None,
            "strength_control_member": final.strength_member_id if final else None,
            "max_stability_utilization": final.max_stability_utilization if final else None,
            "stability_control_member": final.stability_member_id if final else None,
            "max_abs_UY_m": final.max_abs_UY_m if final else None,
            "displacement_control_node": final.displacement_node_id if final else None,
            "mechanically_feasible": result.mechanically_feasible,
            "improves_best_single": result.improves_best_single,
            "rejection_reasons": result.rejection_reasons,
            "assignment_evaluations": assignment_evaluations,
            "cache_hits": result.reoptimization.cache_hits if result.reoptimization else 0,
            "topology_hash": result.topology_hash,
            "section_vector_hash": final.section_vector_hash if final else None,
            "result_hash": result.result_hash,
        }
        summary_rows.append(row)
        quick_rows.append({
            "candidate_id": result.candidate_id,
            "passed": result.quick_gate_pass,
            "reasons": result.quick_gate_reasons,
            "remaining_member_count": result.remaining_member_count,
            "expected_remaining_member_count": result.expected_remaining_member_count,
        })
        if final:
            matrix_rows.append({"candidate_id": result.candidate_id, **final.matrix_diagnostics})
            stiffness_rows.append({"candidate_id": result.candidate_id, **final.stiffness_gates})
            for item in final.member_envelopes_json:
                member_rows.append({"candidate_id": result.candidate_id, **json.loads(item)})
            for item in final.section_assignments_json:
                assignment_rows.append({"candidate_id": result.candidate_id, **json.loads(item)})
        if result.reoptimization:
            for item in result.reoptimization.history:
                history_rows.append({"candidate_id": result.candidate_id, **item})
        candidate_dir = output / "candidate_results" / result.candidate_id
        candidate_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            **row,
            "preoptimization": _analysis_summary(result.preoptimization_analysis),
            "final": _analysis_summary(final),
        }
        (candidate_dir / "candidate.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        load_cases = [json.loads(item) for item in final.load_case_results_json] if final else []
        (candidate_dir / "load_cases.json").write_text(
            json.dumps(load_cases, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        checkpoint = {
            "algorithm_version": config["algorithm_version"],
            "source_commit": config["source_commit"],
            "config_hash": config_hash,
            "frozen_hashes_hash": frozen_hashes_hash,
            "topology_hash": result.topology_hash,
            "section_vector_hash": final.section_vector_hash if final else None,
            "result_hash": result.result_hash,
            "status": "complete",
        }
        temporary = candidate_dir / "checkpoint.json.tmp"
        temporary.write_text(json.dumps(checkpoint, indent=2), encoding="utf-8")
        temporary.replace(candidate_dir / "checkpoint.json")
    _write_csv(output / "pair_candidate_summary.csv", summary_rows)
    _write_csv(output / "quick_gate_results.csv", quick_rows)
    _write_csv(output / "matrix_gate_results.csv", matrix_rows)
    _write_csv(output / "stiffness_gate_results.csv", stiffness_rows)
    _write_csv(output / "reoptimization_history.csv", history_rows)
    _write_csv(output / "candidate_member_checks.csv", member_rows)
    _write_csv(output / "candidate_section_assignments.csv", assignment_rows)
    feasible = [result for result in results if result.mechanically_feasible]
    improved = [result for result in results if result.improves_best_single]
    best = min(feasible, key=lambda item: item.reoptimized_mass_kg or float("inf")) if feasible else None
    reasons = Counter(reason for result in results for reason in result.rejection_reasons)
    evaluations = sum(int(row["assignment_evaluations"]) for row in summary_rows)
    t2a_summary = {
        "schema_version": 1,
        "status": "complete" if len(results) == 3 else "incomplete",
        "candidate_count": len(results),
        "quick_gate_pass_count": sum(result.quick_gate_pass for result in results),
        "fem_solved_count": sum(result.fem_solved for result in results),
        "matrix_gate_pass_count": sum(
            bool(result.preoptimization_analysis and result.preoptimization_analysis.matrix_diagnostics["full_rank"])
            for result in results
        ),
        "stiffness_gate_pass_count": sum(
            bool(result.preoptimization_analysis and not [
                reason for reason in result.preoptimization_analysis.rejection_reasons
                if reason not in {"strength_limit", "stability_limit", "vertical_displacement_limit"}
            ]) for result in results
        ),
        "reoptimization_converged_count": sum(result.reoptimization_converged for result in results),
        "mechanically_feasible_count": len(feasible),
        "improves_best_single_count": len(improved),
        "best_pair_candidate": best.candidate_id if best else None,
        "best_pair_mass_kg": best.reoptimized_mass_kg if best else None,
        "recommended_current_scheme": (
            best.candidate_id if best and best.improves_best_single else "RED_XZ_02"
        ),
        "model_assembly_count": evaluations,
        "section_vector_evaluation_count": evaluations,
        "linear_right_hand_side_solve_count": 14 * evaluations,
        "cache_hit_count": sum(
            result.reoptimization.cache_hits if result.reoptimization else 0 for result in results
        ),
        "rejection_reason_counts": dict(sorted(reasons.items())),
        "fixed_indices": fixed_indices,
    }
    (output / "t2a_summary.json").write_text(
        json.dumps(t2a_summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def run_project_t2a(project_root: str | Path) -> tuple[PairTrialResult, ...]:
    results = run_t2a(project_root)
    write_t2a_results(results, project_root)
    return results


if __name__ == "__main__":
    run_project_t2a(Path(__file__).resolve().parents[2])
