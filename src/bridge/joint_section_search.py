"""Deterministic Task-2 pair-downgrade and one-down/one-up section search."""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from dataclasses import asdict, dataclass, fields
from itertools import combinations
from pathlib import Path
from typing import Any, Mapping

import yaml

from bridge.config import load_project_inputs
from bridge.model_variant import load_effective_model
from bridge.section_search import CandidateAnalysisCache, _write_csv
from bridge.task1_iteration import section_vector_hash
from bridge.task2_baseline import (
    GroupSectionAssignment,
    Task2Baseline,
    Task2BaselineError,
    load_task2_baseline,
)
from bridge.task2_evaluation import CandidateAnalysis, evaluate_task2_candidate_detailed

PAIR = "C1_PAIR_DOWNGRADE"
SWAP = "C2_SWAP"


@dataclass(frozen=True)
class JointCandidate:
    search_iteration: int
    candidate_id: str
    candidate_type: str
    downgraded_groups: tuple[str, ...]
    upgraded_groups: tuple[str, ...]
    old_sections: tuple[str, ...]
    new_sections: tuple[str, ...]
    section_vector: tuple[GroupSectionAssignment, ...]
    section_vector_hash: str
    predicted_mass_kg: float
    mass_prefiltered: bool


@dataclass(frozen=True)
class JointCandidateRecord:
    search_iteration: int
    candidate_id: str
    candidate_type: str
    downgraded_groups: tuple[str, ...]
    upgraded_groups: tuple[str, ...]
    old_sections: tuple[str, ...]
    new_sections: tuple[str, ...]
    mass_kg: float
    mass_reduction_kg: float
    max_strength_utilization: float | None
    strength_control_member: int | None
    max_stability_utilization: float | None
    stability_control_member: int | None
    max_abs_UY_m: float | None
    displacement_control_node: int | None
    rank_Kff: int | None
    minimum_singular_value: float | None
    zero_mode_count: int | None
    force_balance_error: float | None
    moment_balance_error: float | None
    feasible: bool
    rejection_reasons: tuple[str, ...]
    section_vector_hash: str
    result_hash: str | None
    cache_hit: bool
    mass_prefiltered: bool
    fem_solved: bool


@dataclass(frozen=True)
class AcceptedJointStep:
    step: int
    candidate_type: str
    downgraded_groups: tuple[str, ...]
    upgraded_groups: tuple[str, ...]
    old_sections: tuple[str, ...]
    new_sections: tuple[str, ...]
    mass_before_kg: float
    mass_after_kg: float
    step_reduction_kg: float
    cumulative_task1_reduction_kg: float
    cumulative_task1_reduction_percent: float
    controlling_constraint: str
    section_vector_hash: str
    result_hash: str


@dataclass(frozen=True)
class JointIteration:
    iteration: int
    starting_mass_kg: float
    starting_section_vector_hash: str
    generated_pair_count: int
    generated_swap_count: int
    mass_prefiltered_swap_count: int
    candidate_fem_solves: int
    cache_hits: int
    feasible_candidate_ids: tuple[str, ...]
    accepted_candidate_id: str | None


@dataclass(frozen=True)
class JointSearchResult:
    batch_b_analysis: CandidateAnalysis
    final_analysis: CandidateAnalysis
    final_section_vector: tuple[GroupSectionAssignment, ...]
    candidate_records: tuple[JointCandidateRecord, ...]
    accepted_steps: tuple[AcceptedJointStep, ...]
    iterations: tuple[JointIteration, ...]
    visited: tuple[tuple[str, str], ...]
    generated_pair_count: int
    generated_swap_count: int
    mass_prefilter_count: int
    cache_hits: int
    candidate_fem_solves: int
    converged: bool
    stop_reason: str


def load_joint_search_config(path: str | Path) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as stream:
        config = yaml.safe_load(stream)
    if not isinstance(config, dict) or config.get("schema_version") != 1:
        raise Task2BaselineError("Unsupported Task-2 joint-search configuration")
    search = config.get("search", {})
    if search.get("topology_optimization_enabled") is not False:
        raise Task2BaselineError("Topology optimization must remain disabled in Batch C")
    if int(search.get("upgrade_cap_above_task1_levels", -1)) != 1:
        raise Task2BaselineError("Batch-C absolute upgrade cap must be Task-1 plus one level")
    if config.get("sensitivity", {}).get("K_1_2_is_hard_constraint") is not False:
        raise Task2BaselineError("K=1.2 must not be a Batch-C hard constraint")
    return config


def load_batch_b_vector(
    baseline: Task2Baseline, summary_path: str | Path
) -> tuple[tuple[GroupSectionAssignment, ...], float, dict[str, Any]]:
    summary = json.loads(Path(summary_path).read_text(encoding="utf-8"))
    vector = tuple(
        sorted(
            (GroupSectionAssignment(**item) for item in summary["final_section_vector"]),
            key=lambda item: item.group_id,
        )
    )
    expected_groups = tuple(group.group_id for group in baseline.design_groups)
    if tuple(item.group_id for item in vector) != expected_groups:
        raise Task2BaselineError("Batch-B vector differs from the frozen 26 groups")
    indices = {item.group_id: item.section_index for item in vector}
    actual_hash = section_vector_hash(indices)
    if actual_hash != summary["final_evaluation"]["section_vector_hash"]:
        raise Task2BaselineError("Batch-B section-vector hash is inconsistent")
    for item in vector:
        if baseline.candidate_chain[item.section_index].section_id != item.section_id:
            raise Task2BaselineError("Batch-B section index/ID mismatch")
    mass = float(summary["M_section_single_kg"])
    if abs(mass - float(summary["final_evaluation"]["total_mass_kg"])) > 1.0e-9:
        raise Task2BaselineError("Batch-B mass is inconsistent")
    return vector, mass, summary


def _ordered_vector(
    baseline: Task2Baseline,
    vector: tuple[GroupSectionAssignment, ...],
) -> tuple[GroupSectionAssignment, ...]:
    ordered = tuple(sorted(vector, key=lambda item: item.group_id))
    if tuple(item.group_id for item in ordered) != tuple(
        group.group_id for group in baseline.design_groups
    ):
        raise Task2BaselineError("Section vector differs from the frozen 26 groups")
    return ordered


def _replace_indices(
    baseline: Task2Baseline,
    current: tuple[GroupSectionAssignment, ...],
    changes: Mapping[str, int],
) -> tuple[GroupSectionAssignment, ...]:
    result = []
    for item in _ordered_vector(baseline, current):
        index = changes.get(item.group_id, item.section_index)
        section = baseline.candidate_chain[index]
        result.append(GroupSectionAssignment(item.group_id, section.section_id, index))
    return tuple(result)


def group_lengths_m(baseline: Task2Baseline, effective_model: Mapping[str, Any]) -> dict[str, float]:
    coordinates = {node["id"]: node["xyz"] for node in effective_model["nodes"]}
    elements = {element["id"]: element for element in effective_model["elements"]}
    lengths: dict[str, float] = {}
    for group in baseline.design_groups:
        total = 0.0
        for member_id in group.member_ids:
            element = elements[member_id]
            a = coordinates[element["n1"]]
            b = coordinates[element["n2"]]
            total += sum((float(y) - float(x)) ** 2 for x, y in zip(a, b, strict=True)) ** 0.5
        lengths[group.group_id] = total
    return lengths


def vector_mass_kg(
    baseline: Task2Baseline,
    vector: tuple[GroupSectionAssignment, ...],
    lengths_m: Mapping[str, float],
) -> float:
    return sum(
        lengths_m[item.group_id]
        * baseline.candidate_chain[item.section_index].mass_kg_per_m
        for item in vector
    )


def generate_pair_downgrades(
    baseline: Task2Baseline,
    current_vector: tuple[GroupSectionAssignment, ...],
    search_iteration: int,
    lengths_m: Mapping[str, float],
) -> tuple[JointCandidate, ...]:
    ordered = _ordered_vector(baseline, current_vector)
    eligible = tuple(item for item in ordered if item.section_index > 0)
    candidates = []
    for first, second in combinations(eligible, 2):
        vector = _replace_indices(
            baseline,
            ordered,
            {first.group_id: first.section_index - 1, second.group_id: second.section_index - 1},
        )
        new = {item.group_id: item for item in vector}
        vector_hash = section_vector_hash({item.group_id: item.section_index for item in vector})
        candidates.append(
            JointCandidate(
                search_iteration,
                f"J{search_iteration:03d}-C1-{first.group_id}--{second.group_id}",
                PAIR,
                (first.group_id, second.group_id),
                (),
                (first.section_id, second.section_id),
                (new[first.group_id].section_id, new[second.group_id].section_id),
                vector,
                vector_hash,
                vector_mass_kg(baseline, vector, lengths_m),
                False,
            )
        )
    if len({item.section_vector_hash for item in candidates}) != len(candidates):
        raise Task2BaselineError("Duplicate C1 section vector generated")
    return tuple(candidates)


def absolute_upgrade_caps(baseline: Task2Baseline) -> dict[str, int]:
    maximum = len(baseline.candidate_chain) - 1
    return {
        item.group_id: min(item.section_index + 1, maximum)
        for item in baseline.section_assignments
    }


def generate_one_down_one_up_swaps(
    baseline: Task2Baseline,
    current_vector: tuple[GroupSectionAssignment, ...],
    search_iteration: int,
    lengths_m: Mapping[str, float],
    current_mass_kg: float,
    mass_tolerance_kg: float,
) -> tuple[JointCandidate, ...]:
    ordered = _ordered_vector(baseline, current_vector)
    caps = absolute_upgrade_caps(baseline)
    downgrade = tuple(item for item in ordered if item.section_index > 0)
    upgrade = tuple(item for item in ordered if item.section_index < caps[item.group_id])
    candidates = []
    for down in downgrade:
        for up in upgrade:
            if down.group_id == up.group_id:
                continue
            vector = _replace_indices(
                baseline,
                ordered,
                {down.group_id: down.section_index - 1, up.group_id: up.section_index + 1},
            )
            new = {item.group_id: item for item in vector}
            mass = vector_mass_kg(baseline, vector, lengths_m)
            vector_hash = section_vector_hash({item.group_id: item.section_index for item in vector})
            candidates.append(
                JointCandidate(
                    search_iteration,
                    f"J{search_iteration:03d}-C2-D-{down.group_id}--U-{up.group_id}",
                    SWAP,
                    (down.group_id,),
                    (up.group_id,),
                    (down.section_id, up.section_id),
                    (new[down.group_id].section_id, new[up.group_id].section_id),
                    vector,
                    vector_hash,
                    mass,
                    mass >= current_mass_kg - mass_tolerance_kg,
                )
            )
    if len({item.section_vector_hash for item in candidates}) != len(candidates):
        raise Task2BaselineError("Duplicate C2 section vector generated")
    return tuple(candidates)


def _record_from_analysis(
    candidate: JointCandidate,
    analysis: CandidateAnalysis,
    current_mass: float,
    cache_hit: bool,
) -> JointCandidateRecord:
    summary = analysis.summary
    reasons = list(summary.rejection_reasons)
    if len(analysis.member_checks_json) != 94:
        reasons.append("incomplete_member_records")
    if len(analysis.group_controls_json) != 26:
        reasons.append("incomplete_group_controls")
    zero_modes = summary.size_Kff - summary.rank_Kff
    if zero_modes:
        reasons.append("zero_stiffness_modes")
    if summary.total_mass_kg >= current_mass - 1.0e-9:
        reasons.append("no_mass_reduction")
    return JointCandidateRecord(
        candidate.search_iteration,
        candidate.candidate_id,
        candidate.candidate_type,
        candidate.downgraded_groups,
        candidate.upgraded_groups,
        candidate.old_sections,
        candidate.new_sections,
        summary.total_mass_kg,
        current_mass - summary.total_mass_kg,
        summary.max_strength_utilization,
        summary.max_strength_member_id,
        summary.max_stability_utilization,
        summary.max_stability_member_id,
        summary.max_abs_UY_m,
        summary.max_abs_UY_node_id,
        summary.rank_Kff,
        summary.minimum_singular_value,
        zero_modes,
        summary.force_balance_error,
        summary.moment_balance_error,
        not reasons,
        tuple(reasons),
        summary.section_vector_hash,
        summary.result_hash,
        cache_hit,
        False,
        not cache_hit,
    )


def _prefilter_record(candidate: JointCandidate, current_mass: float) -> JointCandidateRecord:
    return JointCandidateRecord(
        candidate.search_iteration,
        candidate.candidate_id,
        candidate.candidate_type,
        candidate.downgraded_groups,
        candidate.upgraded_groups,
        candidate.old_sections,
        candidate.new_sections,
        candidate.predicted_mass_kg,
        current_mass - candidate.predicted_mass_kg,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        False,
        ("no_mass_reduction_prefilter",),
        candidate.section_vector_hash,
        None,
        False,
        True,
        False,
    )


def select_best_joint_candidate(
    records: tuple[JointCandidateRecord, ...],
) -> JointCandidateRecord | None:
    feasible = [record for record in records if record.feasible]
    if not feasible:
        return None
    type_order = {PAIR: 0, SWAP: 1}
    return min(
        feasible,
        key=lambda record: (
            record.mass_kg,
            record.max_stability_utilization,
            record.max_strength_utilization,
            record.max_abs_UY_m,
            type_order[record.candidate_type],
            record.downgraded_groups,
            record.upgraded_groups,
        ),
    )


def _controlling_constraint(analysis: CandidateAnalysis, baseline: Task2Baseline) -> str:
    values = {
        "stability": analysis.summary.max_stability_utilization / baseline.constraints.stability_limit,
        "strength": analysis.summary.max_strength_utilization / baseline.constraints.strength_limit,
        "vertical_displacement": analysis.summary.max_abs_UY_m
        / baseline.constraints.vertical_displacement_limit_m,
    }
    return max(values, key=values.get)


def run_joint_section_search(
    baseline: Task2Baseline,
    effective_model: dict[str, Any],
    analysis_config: Mapping[str, Any],
    batch_b_vector: tuple[GroupSectionAssignment, ...],
    batch_b_mass_kg: float,
    batch_b_known_hashes: Mapping[str, str],
    *,
    mass_tolerance_kg: float,
    max_accepted_steps: int,
    max_candidate_fem_solves: int,
) -> JointSearchResult:
    lengths = group_lengths_m(baseline, effective_model)
    predicted = vector_mass_kg(baseline, batch_b_vector, lengths)
    if abs(predicted - batch_b_mass_kg) > 1.0e-9:
        raise Task2BaselineError("Batch-B vector mass cannot be independently reproduced")
    current_analysis = evaluate_task2_candidate_detailed(
        baseline, effective_model, batch_b_vector, analysis_config, baseline.constraints.K_factor
    )
    if current_analysis.summary.result_hash != batch_b_known_hashes.get(
        current_analysis.summary.section_vector_hash
    ):
        raise Task2BaselineError("Batch-B final result hash cannot be reproduced")
    batch_b_analysis = current_analysis
    cache = CandidateAnalysisCache()
    cache.get_or_evaluate(current_analysis.summary.section_vector_hash, lambda: current_analysis)
    complete_hashes = {current_analysis.summary.section_vector_hash}
    current_vector = _ordered_vector(baseline, batch_b_vector)
    current_mass = current_analysis.summary.total_mass_kg
    records: list[JointCandidateRecord] = []
    steps: list[AcceptedJointStep] = []
    iterations: list[JointIteration] = []
    visited: dict[str, str] = {current_analysis.summary.section_vector_hash: "BATCH_B_FINAL"}
    accepted_hashes = {current_analysis.summary.section_vector_hash}
    total_pair = total_swap = total_prefilter = total_hits = total_solves = 0
    iteration = 1

    while True:
        pairs = generate_pair_downgrades(baseline, current_vector, iteration, lengths)
        swaps = generate_one_down_one_up_swaps(
            baseline, current_vector, iteration, lengths, current_mass, mass_tolerance_kg
        )
        proposals = (*pairs, *swaps)
        hashes = [candidate.section_vector_hash for candidate in proposals]
        if len(set(hashes)) != len(hashes):
            raise Task2BaselineError("C1/C2 generated the same section vector in one iteration")
        total_pair += len(pairs)
        total_swap += len(swaps)
        iteration_records: list[JointCandidateRecord] = []
        analysis_by_hash: dict[str, CandidateAnalysis] = {}
        vector_by_hash = {candidate.section_vector_hash: candidate.section_vector for candidate in proposals}
        iteration_solves = iteration_hits = iteration_prefilter = 0
        for candidate in proposals:
            visited.setdefault(candidate.section_vector_hash, candidate.candidate_id)
            if candidate.mass_prefiltered:
                record = _prefilter_record(candidate, current_mass)
                total_prefilter += 1
                iteration_prefilter += 1
            else:
                if (
                    candidate.section_vector_hash not in complete_hashes
                    and total_solves >= max_candidate_fem_solves
                ):
                    return JointSearchResult(
                        batch_b_analysis, current_analysis, current_vector, tuple(records),
                        tuple(steps), tuple(iterations), tuple(sorted(visited.items())),
                        total_pair, total_swap, total_prefilter, total_hits, total_solves,
                        False, "incomplete_limit_reached",
                    )
                analysis, hit = cache.get_or_evaluate(
                    candidate.section_vector_hash,
                    lambda candidate=candidate: evaluate_task2_candidate_detailed(
                        baseline,
                        effective_model,
                        candidate.section_vector,
                        analysis_config,
                        baseline.constraints.K_factor,
                    ),
                )
                if not hit:
                    total_solves += 1
                    iteration_solves += 1
                    complete_hashes.add(candidate.section_vector_hash)
                    known = batch_b_known_hashes.get(candidate.section_vector_hash)
                    if known is not None and known != analysis.summary.result_hash:
                        raise Task2BaselineError("Batch-B known hash produced a different result hash")
                else:
                    total_hits += 1
                    iteration_hits += 1
                analysis_by_hash[candidate.section_vector_hash] = analysis
                record = _record_from_analysis(candidate, analysis, current_mass, hit)
            iteration_records.append(record)
        selected = select_best_joint_candidate(tuple(iteration_records))
        iterations.append(
            JointIteration(
                iteration,
                current_mass,
                current_analysis.summary.section_vector_hash,
                len(pairs),
                len(swaps),
                iteration_prefilter,
                iteration_solves,
                iteration_hits,
                tuple(record.candidate_id for record in iteration_records if record.feasible),
                selected.candidate_id if selected else None,
            )
        )
        records.extend(iteration_records)
        if selected is None:
            return JointSearchResult(
                batch_b_analysis,
                current_analysis,
                current_vector,
                tuple(records),
                tuple(steps),
                tuple(iterations),
                tuple(sorted(visited.items())),
                total_pair,
                total_swap,
                total_prefilter,
                total_hits,
                total_solves,
                True,
                "complete_neighborhood_has_no_feasible_mass_reduction",
            )
        if len(steps) >= max_accepted_steps:
            return JointSearchResult(
                batch_b_analysis, current_analysis, current_vector, tuple(records),
                tuple(steps), tuple(iterations), tuple(sorted(visited.items())),
                total_pair, total_swap, total_prefilter, total_hits, total_solves,
                False, "incomplete_limit_reached",
            )
        if selected.section_vector_hash in accepted_hashes:
            raise Task2BaselineError("Joint search attempted to accept a visited historical vector")
        selected_analysis = analysis_by_hash[selected.section_vector_hash]
        if selected.mass_kg >= current_mass - mass_tolerance_kg:
            raise Task2BaselineError("Accepted joint candidate did not strictly reduce mass")
        proposal_vector = vector_by_hash[selected.section_vector_hash]
        steps.append(
            AcceptedJointStep(
                len(steps) + 1,
                selected.candidate_type,
                selected.downgraded_groups,
                selected.upgraded_groups,
                selected.old_sections,
                selected.new_sections,
                current_mass,
                selected.mass_kg,
                current_mass - selected.mass_kg,
                baseline.baseline_mass_kg - selected.mass_kg,
                (baseline.baseline_mass_kg - selected.mass_kg) / baseline.baseline_mass_kg * 100.0,
                _controlling_constraint(selected_analysis, baseline),
                selected.section_vector_hash,
                selected.result_hash or "",
            )
        )
        accepted_hashes.add(selected.section_vector_hash)
        current_vector = proposal_vector
        current_analysis = selected_analysis
        current_mass = selected.mass_kg
        iteration += 1


def _protected_hashes(root: Path) -> dict[str, str]:
    paths = [
        root / "data/model.json",
        root / "data/model_variants/m1.json",
        root / "docs/TASK1_DESIGN_REPORT.md",
        root / "results/task2/batch_a_baseline_gate.json",
        *sorted((root / "results/task1").glob("*")),
        *sorted((root / "results/task2/section_search").glob("*")),
    ]
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in paths
        if path.is_file()
    }


def _known_batch_b_hashes(root: Path) -> dict[str, str]:
    rows = []
    path = root / "results/task2/section_search/candidate_evaluations.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        rows.extend(csv.DictReader(stream))
    summary = json.loads(
        (root / "results/task2/section_search/section_optimized_summary.json").read_text(
            encoding="utf-8"
        )
    )
    known = {row["section_vector_hash"]: row["result_hash"] for row in rows}
    final = summary["final_evaluation"]
    known[final["section_vector_hash"]] = final["result_hash"]
    return known


def write_joint_search_results(
    result: JointSearchResult,
    baseline: Task2Baseline,
    batch_b_summary: Mapping[str, Any],
    protected_hashes: Mapping[str, str],
    output_directory: str | Path,
) -> None:
    output = Path(output_directory)
    output.mkdir(parents=True, exist_ok=True)
    baseline_payload = {
        "source": "frozen_batch_b_section_search",
        "M_Task1_kg": baseline.baseline_mass_kg,
        "M_section_single_kg": batch_b_summary["M_section_single_kg"],
        "task1_hashes": asdict(baseline.hashes),
        "protected_file_hashes": dict(protected_hashes),
        "batch_b_section_vector_hash": batch_b_summary["final_evaluation"]["section_vector_hash"],
        "batch_b_result_hash": batch_b_summary["final_evaluation"]["result_hash"],
    }
    (output / "baseline_from_batch_b.json").write_text(
        json.dumps(baseline_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    pair_rows = [asdict(record) for record in result.candidate_records if record.candidate_type == PAIR]
    swap_rows = [asdict(record) for record in result.candidate_records if record.candidate_type == SWAP]
    _write_csv(output / "pair_candidate_evaluations.csv", pair_rows)
    _write_csv(output / "swap_candidate_evaluations.csv", swap_rows)
    accepted_path = output / "accepted_joint_steps.csv"
    if result.accepted_steps:
        _write_csv(accepted_path, [asdict(step) for step in result.accepted_steps])
    else:
        accepted_path.write_text(
            ",".join(field.name for field in fields(AcceptedJointStep)) + "\n",
            encoding="utf-8",
        )
    _write_csv(
        output / "rejected_joint_candidates.csv",
        [asdict(record) for record in result.candidate_records if not record.feasible],
    )
    visited_payload = {
        "schema_version": 1,
        "count": len(result.visited),
        "vectors": [
            {"section_vector_hash": vector_hash, "first_seen_as": first_seen}
            for vector_hash, first_seen in result.visited
        ],
    }
    (output / "visited_section_vectors.json").write_text(
        json.dumps(visited_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    history = {
        "schema_version": 1,
        "search_method": "pair_downgrade_and_one_down_one_up_swap",
        "local_optimum_claim": "joint-pair and one-level swap neighborhood local feasible optimum",
        "converged": result.converged,
        "stop_reason": result.stop_reason,
        "iterations": [asdict(item) for item in result.iterations],
    }
    (output / "joint_search_history.json").write_text(
        json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    members = [json.loads(item) for item in result.final_analysis.member_checks_json]
    member_by_id = {record["member_id"]: record for record in members}
    groups = {group.group_id: group for group in baseline.design_groups}
    assignments = []
    for assignment in result.final_section_vector:
        group = groups[assignment.group_id]
        assignments.append(
            {
                **asdict(assignment),
                "element_family": group.element_family,
                "member_ids": group.member_ids,
                "group_mass_kg": sum(member_by_id[item]["mass_kg"] for item in group.member_ids),
            }
        )
    _write_csv(output / "section_optimized_final_assignments.csv", assignments)
    _write_csv(output / "section_optimized_final_member_checks.csv", members)
    task1_indices = {item.group_id: item.section_index for item in baseline.section_assignments}
    above = []
    for assignment in result.final_section_vector:
        if assignment.section_index <= task1_indices[assignment.group_id]:
            continue
        exchanges = [
            {
                "step": step.step,
                "downgraded_groups": step.downgraded_groups,
                "step_reduction_kg": step.step_reduction_kg,
            }
            for step in result.accepted_steps
            if assignment.group_id in step.upgraded_groups
        ]
        above.append(
            {
                "group_id": assignment.group_id,
                "task1_section": baseline.candidate_chain[task1_indices[assignment.group_id]].section_id,
                "final_section": assignment.section_id,
                "exchange_history": exchanges,
            }
        )
    reasons = Counter(
        reason
        for record in result.candidate_records
        if not record.feasible
        for reason in record.rejection_reasons
    )
    final = result.final_analysis.summary
    m_single = float(batch_b_summary["M_section_single_kg"])
    summary = {
        "schema_version": 1,
        "status": "converged" if result.converged else "incomplete_limit_reached",
        "search_method": "pair_downgrade_and_one_down_one_up_swap",
        "optimum_claim": "local_feasible_optimum_in_pair_and_one-level-swap_neighborhood",
        "global_optimum_claimed": False,
        "M_Task1_kg": baseline.baseline_mass_kg,
        "M_section_single_kg": m_single,
        "M_section_kg": final.total_mass_kg,
        "batch_b_reduction_percent": (baseline.baseline_mass_kg - m_single)
        / baseline.baseline_mass_kg
        * 100.0,
        "batch_c_additional_reduction_kg": m_single - final.total_mass_kg,
        "fixed_topology_total_reduction_kg": baseline.baseline_mass_kg - final.total_mass_kg,
        "fixed_topology_total_reduction_percent": (
            baseline.baseline_mass_kg - final.total_mass_kg
        )
        / baseline.baseline_mass_kg
        * 100.0,
        "accepted_steps": len(result.accepted_steps),
        "generated_C1": result.generated_pair_count,
        "generated_C2": result.generated_swap_count,
        "mass_prefiltered_C2": result.mass_prefilter_count,
        "cache_hits": result.cache_hits,
        "actual_candidate_fem_solves": result.candidate_fem_solves,
        "rejection_reason_counts": dict(sorted(reasons.items())),
        "stop_reason": result.stop_reason,
        "groups_above_task1": above,
        "final_evaluation": asdict(final),
        "final_section_vector": [asdict(item) for item in result.final_section_vector],
    }
    (output / "section_optimized_final_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def run_project_joint_section_search(project_root: str | Path) -> JointSearchResult:
    root = Path(project_root).resolve()
    config = load_joint_search_config(root / "data/task2_joint_search.yaml")
    baseline_config = root / config["baseline_config"]
    baseline = load_task2_baseline(root, baseline_config)
    protected_before = _protected_hashes(root)
    vector, mass, batch_b_summary = load_batch_b_vector(
        baseline, root / config["batch_b_summary"]
    )
    inputs = load_project_inputs(root / "data/model.json", root / "data/analysis_config.yaml")
    model = load_effective_model(root / "data/model.json", root / "data/model_variants/m1.json")
    search = config["search"]
    result = run_joint_section_search(
        baseline,
        model,
        inputs.analysis,
        vector,
        mass,
        _known_batch_b_hashes(root),
        mass_tolerance_kg=float(search["mass_reduction_tolerance_kg"]),
        max_accepted_steps=int(search["max_accepted_steps"]),
        max_candidate_fem_solves=int(search["max_candidate_fem_solves"]),
    )
    if _protected_hashes(root) != protected_before:
        raise Task2BaselineError("Task-1, Batch-A, or Batch-B frozen files changed")
    if load_task2_baseline(root, baseline_config) != baseline:
        raise Task2BaselineError("Frozen Task-2 baseline changed during Batch C")
    write_joint_search_results(
        result,
        baseline,
        batch_b_summary,
        protected_before,
        root / "results/task2/joint_section_search",
    )
    return result


if __name__ == "__main__":
    run_project_joint_section_search(Path(__file__).resolve().parents[2])
