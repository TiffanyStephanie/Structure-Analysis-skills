"""Deterministic single-group, one-level Task-2 section downgrade search."""

from __future__ import annotations

import csv
import json
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

from bridge.config import load_project_inputs
from bridge.model_variant import load_effective_model
from bridge.task1_iteration import section_vector_hash
from bridge.task2_baseline import (
    GroupSectionAssignment,
    Task2Baseline,
    Task2BaselineError,
    load_task2_baseline,
    load_task2_config,
)
from bridge.task2_evaluation import (
    CandidateAnalysis,
    evaluate_task2_candidate_detailed,
)


@dataclass(frozen=True)
class SingleDowngradeCandidate:
    search_iteration: int
    candidate_id: str
    downgraded_group: str
    old_section: str
    new_section: str
    section_vector: tuple[GroupSectionAssignment, ...]
    section_vector_hash: str


@dataclass(frozen=True)
class CandidateRecord:
    search_iteration: int
    candidate_id: str
    downgraded_group: str
    old_section: str
    new_section: str
    mass_kg: float
    mass_reduction_kg: float
    max_strength_utilization: float
    strength_control_member: int
    max_stability_utilization: float
    stability_control_member: int
    max_abs_UY_m: float
    displacement_control_node: int
    rank_Kff: int
    minimum_singular_value: float
    force_balance_error: float
    moment_balance_error: float
    feasible: bool
    rejection_reasons: tuple[str, ...]
    section_vector_hash: str
    result_hash: str
    cache_hit: bool


@dataclass(frozen=True)
class AcceptedStep:
    step: int
    accepted_group: str
    old_section: str
    new_section: str
    mass_before_kg: float
    mass_after_kg: float
    cumulative_reduction_kg: float
    cumulative_reduction_percent: float
    controlling_constraint: str
    section_vector_hash: str


@dataclass(frozen=True)
class SearchIteration:
    iteration: int
    starting_section_vector_hash: str
    starting_mass_kg: float
    generated_candidate_ids: tuple[str, ...]
    no_lower_section_groups: tuple[str, ...]
    feasible_candidate_ids: tuple[str, ...]
    rejected_candidate_ids: tuple[str, ...]
    accepted_candidate_id: str | None


@dataclass(frozen=True)
class SingleGroupSearchResult:
    baseline_analysis: CandidateAnalysis
    final_analysis: CandidateAnalysis
    final_section_vector: tuple[GroupSectionAssignment, ...]
    candidate_records: tuple[CandidateRecord, ...]
    accepted_steps: tuple[AcceptedStep, ...]
    iterations: tuple[SearchIteration, ...]
    cache_hits: int
    converged: bool


class CandidateAnalysisCache:
    """Exact in-memory cache keyed only by the complete section vector hash."""

    def __init__(self) -> None:
        self._values: dict[str, CandidateAnalysis] = {}

    def get_or_evaluate(
        self,
        vector_hash: str,
        evaluator: Callable[[], CandidateAnalysis],
    ) -> tuple[CandidateAnalysis, bool]:
        if vector_hash in self._values:
            return self._values[vector_hash], True
        result = evaluator()
        if result.summary.section_vector_hash != vector_hash:
            raise Task2BaselineError("Candidate evaluator returned a mismatched section hash")
        self._values[vector_hash] = result
        return result, False


def generate_single_downgrade_candidates(
    baseline: Task2Baseline,
    current_vector: tuple[GroupSectionAssignment, ...],
    search_iteration: int,
) -> tuple[tuple[SingleDowngradeCandidate, ...], tuple[str, ...]]:
    """Generate exactly one one-level downgrade for every eligible group."""

    ordered = tuple(sorted(current_vector, key=lambda item: item.group_id))
    if tuple(item.group_id for item in ordered) != tuple(
        group.group_id for group in baseline.design_groups
    ):
        raise Task2BaselineError("Current section vector differs from frozen design groups")
    candidates: list[SingleDowngradeCandidate] = []
    skipped: list[str] = []
    for assignment in ordered:
        if assignment.section_index == 0:
            skipped.append(assignment.group_id)
            continue
        new_index = assignment.section_index - 1
        new_section = baseline.candidate_chain[new_index]
        replacement = GroupSectionAssignment(
            assignment.group_id,
            new_section.section_id,
            new_index,
        )
        vector = tuple(
            replacement if item.group_id == assignment.group_id else item
            for item in ordered
        )
        changed = [
            (before, after)
            for before, after in zip(ordered, vector, strict=True)
            if before != after
        ]
        if len(changed) != 1:
            raise Task2BaselineError("Single downgrade candidate changed multiple groups")
        vector_hash = section_vector_hash(
            {item.group_id: item.section_index for item in vector}
        )
        candidate_id = (
            f"S{search_iteration:03d}-{assignment.group_id}-{new_section.section_id}"
        )
        candidates.append(
            SingleDowngradeCandidate(
                search_iteration,
                candidate_id,
                assignment.group_id,
                assignment.section_id,
                new_section.section_id,
                vector,
                vector_hash,
            )
        )
    return tuple(candidates), tuple(skipped)


def select_best_feasible_candidate(
    records: tuple[CandidateRecord, ...],
) -> CandidateRecord | None:
    feasible = [record for record in records if record.feasible]
    if not feasible:
        return None
    return min(
        feasible,
        key=lambda record: (
            record.mass_kg,
            record.max_stability_utilization,
            record.max_strength_utilization,
            record.max_abs_UY_m,
            record.downgraded_group,
        ),
    )


def _controlling_constraint(analysis: CandidateAnalysis, baseline: Task2Baseline) -> str:
    summary = analysis.summary
    ratios = {
        "stability": summary.max_stability_utilization
        / baseline.constraints.stability_limit,
        "strength": summary.max_strength_utilization
        / baseline.constraints.strength_limit,
        "vertical_displacement": summary.max_abs_UY_m
        / baseline.constraints.vertical_displacement_limit_m,
    }
    return max(ratios, key=ratios.get)


def run_single_group_search(
    baseline: Task2Baseline,
    effective_model: dict[str, Any],
    analysis_config: Mapping[str, Any],
    max_accepted_steps: int,
) -> SingleGroupSearchResult:
    """Run only the approved single-group one-level greedy neighborhood."""

    if max_accepted_steps <= 0:
        raise ValueError("max_accepted_steps must be positive")
    baseline_analysis = evaluate_task2_candidate_detailed(
        baseline,
        effective_model,
        baseline.section_assignments,
        analysis_config,
        baseline.constraints.K_factor,
    )
    if not baseline_analysis.summary.feasible:
        raise Task2BaselineError("Frozen Task-1 baseline is not feasible")
    current_vector = baseline.section_assignments
    current_analysis = baseline_analysis
    cache = CandidateAnalysisCache()
    candidate_records: list[CandidateRecord] = []
    accepted_steps: list[AcceptedStep] = []
    iterations: list[SearchIteration] = []
    cache_hits = 0
    iteration = 1

    while True:
        proposals, skipped = generate_single_downgrade_candidates(
            baseline, current_vector, iteration
        )
        records_this_iteration: list[CandidateRecord] = []
        analyses_by_id: dict[str, CandidateAnalysis] = {}
        for proposal in proposals:
            analysis, cache_hit = cache.get_or_evaluate(
                proposal.section_vector_hash,
                lambda proposal=proposal: evaluate_task2_candidate_detailed(
                    baseline,
                    effective_model,
                    proposal.section_vector,
                    analysis_config,
                    baseline.constraints.K_factor,
                ),
            )
            cache_hits += int(cache_hit)
            summary = analysis.summary
            mass_reduction = current_analysis.summary.total_mass_kg - summary.total_mass_kg
            rejection_reasons = list(summary.rejection_reasons)
            if mass_reduction <= 1.0e-9:
                rejection_reasons.append("no_mass_reduction")
            feasible = not rejection_reasons
            record = CandidateRecord(
                search_iteration=iteration,
                candidate_id=proposal.candidate_id,
                downgraded_group=proposal.downgraded_group,
                old_section=proposal.old_section,
                new_section=proposal.new_section,
                mass_kg=summary.total_mass_kg,
                mass_reduction_kg=mass_reduction,
                max_strength_utilization=summary.max_strength_utilization,
                strength_control_member=summary.max_strength_member_id,
                max_stability_utilization=summary.max_stability_utilization,
                stability_control_member=summary.max_stability_member_id,
                max_abs_UY_m=summary.max_abs_UY_m,
                displacement_control_node=summary.max_abs_UY_node_id,
                rank_Kff=summary.rank_Kff,
                minimum_singular_value=summary.minimum_singular_value,
                force_balance_error=summary.force_balance_error,
                moment_balance_error=summary.moment_balance_error,
                feasible=feasible,
                rejection_reasons=tuple(rejection_reasons),
                section_vector_hash=summary.section_vector_hash,
                result_hash=summary.result_hash,
                cache_hit=cache_hit,
            )
            records_this_iteration.append(record)
            analyses_by_id[record.candidate_id] = analysis
        records_tuple = tuple(records_this_iteration)
        selected = select_best_feasible_candidate(records_tuple)
        iterations.append(
            SearchIteration(
                iteration=iteration,
                starting_section_vector_hash=current_analysis.summary.section_vector_hash,
                starting_mass_kg=current_analysis.summary.total_mass_kg,
                generated_candidate_ids=tuple(record.candidate_id for record in records_tuple),
                no_lower_section_groups=skipped,
                feasible_candidate_ids=tuple(
                    record.candidate_id for record in records_tuple if record.feasible
                ),
                rejected_candidate_ids=tuple(
                    record.candidate_id for record in records_tuple if not record.feasible
                ),
                accepted_candidate_id=selected.candidate_id if selected else None,
            )
        )
        candidate_records.extend(records_tuple)
        if selected is None:
            return SingleGroupSearchResult(
                baseline_analysis=baseline_analysis,
                final_analysis=current_analysis,
                final_section_vector=current_vector,
                candidate_records=tuple(candidate_records),
                accepted_steps=tuple(accepted_steps),
                iterations=tuple(iterations),
                cache_hits=cache_hits,
                converged=True,
            )
        if len(accepted_steps) >= max_accepted_steps:
            raise Task2BaselineError(
                "Single-group search reached max steps while a feasible downgrade remains"
            )
        selected_proposal = next(
            proposal for proposal in proposals if proposal.candidate_id == selected.candidate_id
        )
        selected_analysis = analyses_by_id[selected.candidate_id]
        mass_before = current_analysis.summary.total_mass_kg
        mass_after = selected_analysis.summary.total_mass_kg
        if mass_after >= mass_before:
            raise Task2BaselineError("Accepted downgrade did not strictly reduce mass")
        accepted_steps.append(
            AcceptedStep(
                step=len(accepted_steps) + 1,
                accepted_group=selected.downgraded_group,
                old_section=selected.old_section,
                new_section=selected.new_section,
                mass_before_kg=mass_before,
                mass_after_kg=mass_after,
                cumulative_reduction_kg=baseline.baseline_mass_kg - mass_after,
                cumulative_reduction_percent=(
                    (baseline.baseline_mass_kg - mass_after)
                    / baseline.baseline_mass_kg
                    * 100.0
                ),
                controlling_constraint=_controlling_constraint(
                    selected_analysis, baseline
                ),
                section_vector_hash=selected.section_vector_hash,
            )
        )
        current_vector = selected_proposal.section_vector
        current_analysis = selected_analysis
        iteration += 1


def _csv_value(value: Any) -> Any:
    if isinstance(value, (tuple, list, dict)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return value


def _write_csv(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not records:
        path.write_text("", encoding="utf-8")
        return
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


def write_single_group_search_results(
    result: SingleGroupSearchResult,
    baseline: Task2Baseline,
    output_directory: str | Path,
) -> None:
    output = Path(output_directory)
    output.mkdir(parents=True, exist_ok=True)
    baseline_payload = {
        "source_commit": baseline.source_commit,
        "source_tag": baseline.source_tag,
        "M_Task1_kg": baseline.baseline_mass_kg,
        "hashes": asdict(baseline.hashes),
        "section_assignments": [asdict(item) for item in baseline.section_assignments],
        "evaluation": asdict(result.baseline_analysis.summary),
    }
    (output / "baseline.json").write_text(
        json.dumps(baseline_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    candidate_rows = [asdict(record) for record in result.candidate_records]
    _write_csv(output / "candidate_evaluations.csv", candidate_rows)
    _write_csv(
        output / "accepted_steps.csv",
        [asdict(step) for step in result.accepted_steps],
    )
    _write_csv(
        output / "rejected_candidates.csv",
        [asdict(record) for record in result.candidate_records if not record.feasible],
    )
    history = {
        "schema_version": 1,
        "search_method": "single_group_one_level_greedy",
        "local_optimum_claim": "single-step greedy locally feasible optimum",
        "converged": result.converged,
        "iterations": [asdict(item) for item in result.iterations],
    }
    (output / "search_history.json").write_text(
        json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    final_members = [json.loads(item) for item in result.final_analysis.member_checks_json]
    member_by_id = {record["member_id"]: record for record in final_members}
    assignment_rows = []
    groups = {group.group_id: group for group in baseline.design_groups}
    for assignment in result.final_section_vector:
        group = groups[assignment.group_id]
        assignment_rows.append(
            {
                "group_id": assignment.group_id,
                "section_id": assignment.section_id,
                "section_index": assignment.section_index,
                "element_family": group.element_family,
                "member_ids": group.member_ids,
                "group_mass_kg": sum(
                    member_by_id[member_id]["mass_kg"] for member_id in group.member_ids
                ),
            }
        )
    _write_csv(output / "section_optimized_assignments.csv", assignment_rows)
    _write_csv(output / "section_optimized_member_checks.csv", final_members)
    reasons = Counter(
        reason
        for record in result.candidate_records
        if not record.feasible
        for reason in record.rejection_reasons
    )
    final = result.final_analysis.summary
    summary = {
        "schema_version": 1,
        "status": "converged" if result.converged else "failed",
        "search_method": "single_group_one_level_greedy",
        "global_optimum_claimed": False,
        "M_Task1_kg": baseline.baseline_mass_kg,
        "M_section_single_kg": final.total_mass_kg,
        "mass_reduction_kg": baseline.baseline_mass_kg - final.total_mass_kg,
        "mass_reduction_percent": (
            (baseline.baseline_mass_kg - final.total_mass_kg)
            / baseline.baseline_mass_kg
            * 100.0
        ),
        "accepted_steps": len(result.accepted_steps),
        "candidate_evaluations": len(result.candidate_records),
        "cache_hits": result.cache_hits,
        "rejection_reason_counts": dict(sorted(reasons.items())),
        "final_evaluation": asdict(final),
        "final_section_vector": [asdict(item) for item in result.final_section_vector],
    }
    (output / "section_optimized_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def run_project_single_group_search(project_root: str | Path) -> SingleGroupSearchResult:
    root = Path(project_root).resolve()
    config_path = root / "data/task2_optimization.yaml"
    config = load_task2_config(config_path)
    if config["search"]["topology_optimization_enabled"]:
        raise Task2BaselineError("Topology optimization must remain disabled in Batch B")
    baseline = load_task2_baseline(root, config_path)
    inputs = load_project_inputs(root / "data/model.json", root / "data/analysis_config.yaml")
    model = load_effective_model(root / "data/model.json", root / "data/model_variants/m1.json")
    result = run_single_group_search(
        baseline,
        model,
        inputs.analysis,
        int(config["search"]["max_single_group_steps"]),
    )
    # Reloading rechecks every frozen Task-1 hash after all candidate analyses.
    if load_task2_baseline(root, config_path) != baseline:
        raise Task2BaselineError("Frozen baseline changed during single-group search")
    write_single_group_search_results(
        result, baseline, root / "results/task2/section_search"
    )
    return result


if __name__ == "__main__":
    run_project_single_group_search(Path(__file__).resolve().parents[2])
