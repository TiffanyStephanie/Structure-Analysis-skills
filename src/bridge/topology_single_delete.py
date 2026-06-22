"""T1 independent single topology-group deletion evaluation."""

from __future__ import annotations

import copy
import csv
import hashlib
import json
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import yaml

from bridge.config import load_project_inputs
from bridge.joint_section_search import _write_csv
from bridge.model_variant import load_effective_model
from bridge.task2_baseline import Task2BaselineError, load_task2_baseline
from bridge.topology_audit import _protected_hashes as t0_protected_hashes
from bridge.topology_audit import _quick_gate
from bridge.topology_reoptimization import (
    DynamicAnalysis,
    ReoptimizationResult,
    analyze_dynamic_assignment,
    reoptimize_topology,
)


@dataclass(frozen=True)
class SingleDeleteResult:
    topology_group_id: str
    candidate_type: str
    member_ids: tuple[int, ...]
    parent_group: str
    alternative_label: str
    exclusive_with: str
    topology_hash: str
    remaining_member_count: int
    expected_remaining_member_count: int
    removed_raw_mass_kg: float
    quick_gate_pass: bool
    quick_gate_reasons: tuple[str, ...]
    fem_solved: bool
    preoptimization_analysis: DynamicAnalysis | None
    reoptimization: ReoptimizationResult | None
    feasible: bool
    rejection_reasons: tuple[str, ...]
    reoptimized_mass_kg: float | None
    net_reduction_kg: float | None
    net_reduction_percent: float | None
    result_hash: str


def load_t1_config(path: str | Path) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as stream:
        config = yaml.safe_load(stream)
    if not isinstance(config, dict) or config.get("schema_version") != 1:
        raise Task2BaselineError("Unsupported T1 configuration")
    scope = config["scope"]
    if not scope["independent_single_group_deletion"] or scope["combination_search"]:
        raise Task2BaselineError("T1 must remain independent single-group deletion")
    if scope["modal_analysis"] or scope["auto_accept_topology"]:
        raise Task2BaselineError("T1 cannot run modal analysis or auto-accept topology")
    return config


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _git(root: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-c", f"safe.directory={root.as_posix()}", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode:
        raise Task2BaselineError(completed.stderr.strip())
    return completed.stdout.strip()


def _t1_frozen_hashes(root: Path) -> dict[str, str]:
    hashes = t0_protected_hashes(root)
    for path in sorted((root / "results/task2/topology_audit").glob("*")):
        if path.is_file():
            hashes[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    report = root / "docs/TOPOLOGY_CANDIDATE_AUDIT.md"
    hashes[report.relative_to(root).as_posix()] = hashlib.sha256(report.read_bytes()).hexdigest()
    return hashes


def _fixed_indices(root: Path) -> tuple[dict[str, int], dict[str, Any]]:
    summary = json.loads(
        (root / "results/task2/joint_section_search/section_optimized_final_summary.json").read_text(
            encoding="utf-8"
        )
    )
    return (
        {item["group_id"]: int(item["section_index"]) for item in summary["final_section_vector"]},
        summary,
    )


def _filter_groups(
    baseline: Any, removed: frozenset[int]
) -> dict[str, tuple[int, ...]]:
    groups = {
        group.group_id: tuple(member for member in group.member_ids if member not in removed)
        for group in baseline.design_groups
    }
    return {group_id: members for group_id, members in groups.items() if members}


def _topology_hash(base_hash: str, model: Mapping[str, Any], removed: tuple[int, ...]) -> str:
    payload = {
        "base_m1_hash": base_hash,
        "removed": list(removed),
        "remaining": [
            [element["id"], element["n1"], element["n2"], element["element_family"]]
            for element in sorted(model["elements"], key=lambda item: item["id"])
        ],
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _candidate_type(record: Mapping[str, str]) -> str:
    return (
        "red_full_xz_branch"
        if record["element_family"] == "FRAME3D"
        else "blue_y180_alternating_single_diagonal"
    )


def _alternative_label(record: Mapping[str, str], candidates: list[dict[str, str]]) -> str:
    if record["topology_group_id"].endswith(("A", "B")):
        return record["topology_group_id"][-1]
    peers = sorted(
        item["topology_group_id"]
        for item in candidates
        if item["alternative_set_id"] == record["alternative_set_id"]
    )
    return "A" if record["topology_group_id"] == peers[0] else "B"


def _result_hash(values: Mapping[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(values, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def validate_checkpoint(
    checkpoint: Mapping[str, Any],
    *,
    algorithm_version: str,
    source_commit: str,
    config_hash: str,
    frozen_hashes_hash: str,
    topology_hash: str,
    section_vector_hash: str,
) -> None:
    expected = {
        "algorithm_version": algorithm_version,
        "source_commit": source_commit,
        "config_hash": config_hash,
        "frozen_hashes_hash": frozen_hashes_hash,
        "topology_hash": topology_hash,
        "section_vector_hash": section_vector_hash,
    }
    mismatches = [key for key, value in expected.items() if checkpoint.get(key) != value]
    if mismatches:
        raise Task2BaselineError(
            "T1 checkpoint is incompatible: " + ", ".join(sorted(mismatches))
        )


def evaluate_single_candidate(
    root: Path,
    record: dict[str, str],
    all_candidates: list[dict[str, str]],
    baseline: Any,
    base_model: dict[str, Any],
    analysis: Mapping[str, Any],
    fixed_indices: Mapping[str, int],
    fixed_summary: Mapping[str, Any],
    mandatory: frozenset[int],
    candidate_members: frozenset[int],
    t0_rules: Mapping[str, Any],
    config: Mapping[str, Any],
) -> SingleDeleteResult:
    member_ids = tuple(int(value) for value in json.loads(record["member_ids"]))
    removed = frozenset(member_ids)
    quick_reasons = []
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
    quick_reasons.extend(_quick_gate(base_model, member_ids, set(mandatory)))
    if record["mutually_exclusive_with"] in {record["topology_group_id"]}:
        quick_reasons.append("invalid_self_exclusion")
    groups = _filter_groups(baseline, removed)
    covered = [member for members in groups.values() for member in members]
    if len(covered) != len(set(covered)) or set(covered) != {e["id"] for e in model["elements"]}:
        quick_reasons.append("filtered_group_coverage")
    topology_hash = _topology_hash(baseline.hashes.topology_hash, model, member_ids)
    candidate_type = _candidate_type(record)
    alternative = _alternative_label(record, all_candidates)
    removed_raw_mass = float(record["total_mass_kg"])
    if quick_reasons:
        values = {
            "topology_group_id": record["topology_group_id"],
            "topology_hash": topology_hash,
            "quick_reasons": sorted(set(quick_reasons)),
        }
        return SingleDeleteResult(
            record["topology_group_id"], candidate_type, member_ids,
            record["alternative_set_id"], alternative, record["mutually_exclusive_with"],
            topology_hash, len(model["elements"]), expected_remaining, removed_raw_mass,
            False, tuple(sorted(set(quick_reasons))), False, None, None, False,
            tuple(sorted(set(quick_reasons))), None, None, None, _result_hash(values),
        )
    design_cases = {
        key: tuple(int(value) for value in values)
        for key, values in config["design_cases"].items()
        if key != "vertical_load_per_node_N"
    }
    pre = analyze_dynamic_assignment(
        model, groups, fixed_indices, baseline.candidate_chain, analysis, design_cases,
        float(config["design_cases"]["vertical_load_per_node_N"]), t0_rules, config["gates"],
    )
    pre_hard_reasons = tuple(
        reason for reason in pre.rejection_reasons
        if reason not in {"strength_limit", "stability_limit", "vertical_displacement_limit"}
    )
    reoptimization = None
    rejection_reasons = list(pre_hard_reasons)
    if not pre_hard_reasons:
        try:
            reoptimization = reoptimize_topology(
                model, groups, fixed_indices, baseline.candidate_chain, analysis, design_cases,
                float(config["design_cases"]["vertical_load_per_node_N"]), t0_rules,
                config["gates"], config["resources"],
            )
        except RuntimeError as exc:
            if str(exc) != "incomplete_limit_reached":
                raise
            rejection_reasons.append("incomplete_limit_reached")
    final = reoptimization.final_analysis if reoptimization else pre
    if reoptimization and not reoptimization.converged:
        rejection_reasons.append(reoptimization.stop_reason)
    rejection_reasons.extend(final.rejection_reasons)
    mass = final.total_mass_kg if reoptimization and reoptimization.converged else None
    reduction = float(fixed_summary["M_section_kg"]) - mass if mass is not None else None
    reduction_percent = (
        reduction / float(fixed_summary["M_section_kg"]) * 100.0 if reduction is not None else None
    )
    if mass is not None and mass >= float(fixed_summary["M_section_kg"]) - 1.0e-9:
        rejection_reasons.append("no_net_reoptimized_mass_reduction")
    feasible = bool(reoptimization and reoptimization.converged and not rejection_reasons)
    values = {
        "topology_group_id": record["topology_group_id"],
        "topology_hash": topology_hash,
        "pre_result_hash": pre.result_hash,
        "final_result_hash": final.result_hash,
        "reoptimized_mass_kg": mass,
        "reduction_kg": reduction,
        "feasible": feasible,
        "rejection_reasons": sorted(set(rejection_reasons)),
    }
    return SingleDeleteResult(
        record["topology_group_id"], candidate_type, member_ids,
        record["alternative_set_id"], alternative, record["mutually_exclusive_with"],
        topology_hash, len(model["elements"]), expected_remaining, removed_raw_mass,
        True, (), True, pre, reoptimization, feasible,
        tuple(sorted(set(rejection_reasons))), mass, reduction, reduction_percent,
        _result_hash(values),
    )


def run_t1(project_root: str | Path) -> tuple[SingleDeleteResult, ...]:
    root = Path(project_root).resolve()
    config = load_t1_config(root / "data/task2_topology_single_delete.yaml")
    if _git(root, "rev-parse", "HEAD") != str(config["source_commit"]):
        raise Task2BaselineError("T1 must start from the approved T0 commit")
    hashes_before = _t1_frozen_hashes(root)
    baseline = load_task2_baseline(root, root / config["baseline_config"])
    fixed_indices, fixed_summary = _fixed_indices(root)
    inputs = load_project_inputs(root / "data/model.json", root / "data/analysis_config.yaml")
    model = load_effective_model(root / "data/model.json", root / "data/model_variants/m1.json")
    candidates = _read_csv(root / config["t0_candidates"])
    mandatory = frozenset(
        int(record["member_id"]) for record in _read_csv(root / config["t0_mandatory"])
    )
    candidate_members = frozenset(
        member
        for record in candidates
        for member in json.loads(record["member_ids"])
    )
    t0_rules = json.loads((root / config["t0_rules"]).read_text(encoding="utf-8"))
    results = []
    total_evaluations = 0
    for record in sorted(candidates, key=lambda item: item["topology_group_id"]):
        result = evaluate_single_candidate(
            root, record, candidates, baseline, model, inputs.analysis, fixed_indices,
            fixed_summary, mandatory, candidate_members, t0_rules, config,
        )
        results.append(result)
        if result.reoptimization:
            total_evaluations += result.reoptimization.assignment_evaluations
        elif result.fem_solved:
            total_evaluations += 1
        if total_evaluations > int(config["resources"]["maximum_assignment_evaluations_total"]):
            raise RuntimeError("incomplete_limit_reached")
    if _t1_frozen_hashes(root) != hashes_before:
        raise Task2BaselineError("Frozen files changed during T1")
    return tuple(results)


def _analysis_summary(analysis: DynamicAnalysis | None) -> dict[str, Any]:
    if analysis is None:
        return {}
    return {
        "total_mass_kg": analysis.total_mass_kg,
        "max_strength_utilization": analysis.max_strength_utilization,
        "strength_member_id": analysis.strength_member_id,
        "max_stability_utilization": analysis.max_stability_utilization,
        "stability_member_id": analysis.stability_member_id,
        "max_abs_UY_m": analysis.max_abs_UY_m,
        "displacement_node_id": analysis.displacement_node_id,
        "controlling_design_case": analysis.controlling_design_case,
        "matrix_diagnostics": analysis.matrix_diagnostics,
        "stiffness_gates": analysis.stiffness_gates,
        "force_balance_error": analysis.force_balance_error,
        "moment_balance_error": analysis.moment_balance_error,
        "solve_residual_error": analysis.solve_residual_error,
        "rejection_reasons": analysis.rejection_reasons,
        "section_vector_hash": analysis.section_vector_hash,
        "result_hash": analysis.result_hash,
    }


def write_t1_results(results: tuple[SingleDeleteResult, ...], project_root: str | Path) -> None:
    root = Path(project_root).resolve()
    output = root / "results/task2/topology_single_delete"
    output.mkdir(parents=True, exist_ok=True)
    config = load_t1_config(root / "data/task2_topology_single_delete.yaml")
    frozen = _t1_frozen_hashes(root)
    config_hash = hashlib.sha256(
        (root / "data/task2_topology_single_delete.yaml").read_bytes()
    ).hexdigest()
    frozen_hashes_hash = _result_hash(frozen)
    fixed_indices, fixed_summary = _fixed_indices(root)
    baseline_payload = {
        "source_commit": config["source_commit"],
        "M_section_kg": fixed_summary["M_section_kg"],
        "fixed_section_vector_hash": fixed_summary["final_evaluation"]["section_vector_hash"],
        "fixed_result_hash": fixed_summary["final_evaluation"]["result_hash"],
        "frozen_file_hashes": frozen,
        "coupling_definition": "abs(F_L^T Kff^-1 F_T)/sqrt(C_L*C_T)",
        "coupling_baseline": config["gates"]["coupling_baseline"],
        "coupling_limit_relative_10_percent": config["gates"]["coupling_limit_relative_10_percent"],
        "t0_legacy_limit_not_used": config["gates"]["t0_legacy_absolute_increment_limit_not_used"],
        "design_cases": config["design_cases"],
    }
    (output / "baseline.json").write_text(
        json.dumps(baseline_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    summary_rows = []
    quick_rows = []
    matrix_rows = []
    diagnostic_rows = []
    stiffness_rows = []
    history_rows = []
    member_rows = []
    assignment_rows = []
    for result in results:
        final = result.reoptimization.final_analysis if result.reoptimization else result.preoptimization_analysis
        summary_rows.append(
            {
                "topology_group_id": result.topology_group_id,
                "candidate_type": result.candidate_type,
                "parent_group": result.parent_group,
                "alternative_label": result.alternative_label,
                "exclusive_with": result.exclusive_with,
                "member_ids": result.member_ids,
                "removed_member_count": len(result.member_ids),
                "removed_raw_mass_kg": result.removed_raw_mass_kg,
                "remaining_member_count": result.remaining_member_count,
                "expected_remaining_member_count": result.expected_remaining_member_count,
                "quick_gate_pass": result.quick_gate_pass,
                "fem_solved": result.fem_solved,
                "Kff_rank": final.matrix_diagnostics.get("rank") if final else None,
                "zero_mode_count": final.matrix_diagnostics.get("zero_mode_count") if final else None,
                "sigma_min": final.matrix_diagnostics.get("minimum_singular_value") if final else None,
                "sigma_ratio": final.stiffness_gates.get("minimum_singular_value_ratio") if final else None,
                "lateral_flexibility_ratio": final.stiffness_gates.get("lateral_flexibility_ratio") if final else None,
                "torsional_flexibility_ratio": final.stiffness_gates.get("torsional_flexibility_ratio") if final else None,
                "worst_local_flexibility_ratio": final.stiffness_gates.get("worst_local_flexibility_ratio") if final else None,
                "coupling_coefficient": final.stiffness_gates.get("coupling_absolute") if final else None,
                "max_strength_utilization": final.max_strength_utilization if final else None,
                "max_stability_utilization": final.max_stability_utilization if final else None,
                "max_abs_UY_m": final.max_abs_UY_m if final else None,
                "reoptimization_converged": bool(result.reoptimization and result.reoptimization.converged),
                "assignment_evaluations": (
                    1 + result.reoptimization.assignment_evaluations
                    if result.reoptimization else int(result.fem_solved)
                ),
                "cache_hits": result.reoptimization.cache_hits if result.reoptimization else 0,
                "reoptimized_mass_kg": result.reoptimized_mass_kg,
                "net_reduction_kg": result.net_reduction_kg,
                "net_reduction_percent": result.net_reduction_percent,
                "feasible": result.feasible,
                "rejection_reasons": result.rejection_reasons,
                "topology_hash": result.topology_hash,
                "section_vector_hash": final.section_vector_hash if final else None,
                "result_hash": result.result_hash,
            }
        )
        quick_rows.append(
            {"topology_group_id": result.topology_group_id, "passed": result.quick_gate_pass,
             "reasons": result.quick_gate_reasons, "remaining_member_count": result.remaining_member_count,
             "expected_remaining_member_count": result.expected_remaining_member_count}
        )
        if final:
            matrix_rows.append({"topology_group_id": result.topology_group_id, **final.matrix_diagnostics})
            stiffness_rows.append({"topology_group_id": result.topology_group_id, **final.stiffness_gates})
            for item in final.load_case_results_json:
                diagnostic_rows.append({"topology_group_id": result.topology_group_id, **json.loads(item)})
            for item in final.member_envelopes_json:
                member_rows.append({"topology_group_id": result.topology_group_id, **json.loads(item)})
            for item in final.section_assignments_json:
                assignment_rows.append({"topology_group_id": result.topology_group_id, **json.loads(item)})
        if result.reoptimization:
            for item in result.reoptimization.history:
                history_rows.append({"topology_group_id": result.topology_group_id, **item})
        candidate_dir = output / "candidate_results" / result.topology_group_id
        candidate_dir.mkdir(parents=True, exist_ok=True)
        candidate_payload = {**summary_rows[-1], "preoptimization": _analysis_summary(result.preoptimization_analysis),
                             "final": _analysis_summary(final)}
        (candidate_dir / "candidate.json").write_text(
            json.dumps(candidate_payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        load_payload = [json.loads(item) for item in final.load_case_results_json] if final else []
        (candidate_dir / "load_cases.json").write_text(
            json.dumps(load_payload, ensure_ascii=False, indent=2), encoding="utf-8"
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
    _write_csv(output / "candidate_summary.csv", summary_rows)
    _write_csv(output / "quick_gate_results.csv", quick_rows)
    _write_csv(output / "matrix_gate_results.csv", matrix_rows)
    _write_csv(output / "diagnostic_gate_results.csv", diagnostic_rows)
    _write_csv(output / "stiffness_degradation_results.csv", stiffness_rows)
    _write_csv(output / "reoptimization_history.csv", history_rows)
    _write_csv(output / "candidate_member_checks.csv", member_rows)
    _write_csv(output / "candidate_section_assignments.csv", assignment_rows)
    reasons = Counter(reason for result in results for reason in result.rejection_reasons)
    feasible = [result for result in results if result.feasible]
    best = min(feasible, key=lambda result: result.reoptimized_mass_kg or float("inf")) if feasible else None
    assignment_evaluations = sum(
        1 + result.reoptimization.assignment_evaluations
        if result.reoptimization else int(result.fem_solved)
        for result in results
    )
    cache_hits = sum(
        result.reoptimization.cache_hits if result.reoptimization else 0 for result in results
    )
    t1_summary = {
        "schema_version": 1,
        "status": "complete" if len(results) == 12 else "incomplete",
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
        "reoptimization_converged_count": sum(
            bool(result.reoptimization and result.reoptimization.converged) for result in results
        ),
        "model_assembly_count": assignment_evaluations,
        "section_vector_evaluation_count": assignment_evaluations,
        "linear_right_hand_side_solve_count": 14 * assignment_evaluations,
        "cache_hit_count": cache_hits,
        "feasible_candidate_count": len(feasible),
        "best_independent_candidate": best.topology_group_id if best else None,
        "best_reoptimized_mass_kg": best.reoptimized_mass_kg if best else None,
        "rejection_reason_counts": dict(sorted(reasons.items())),
        "message": None if feasible else "没有可接受的独立删杆方案。",
        "fixed_indices": fixed_indices,
    }
    (output / "t1_summary.json").write_text(
        json.dumps(t1_summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def run_project_t1(project_root: str | Path) -> tuple[SingleDeleteResult, ...]:
    results = run_t1(project_root)
    write_t1_results(results, project_root)
    return results


if __name__ == "__main__":
    run_project_t1(Path(__file__).resolve().parents[2])
