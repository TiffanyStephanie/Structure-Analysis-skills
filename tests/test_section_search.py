from __future__ import annotations

import copy
import csv
import hashlib
import json
from pathlib import Path

import pytest

from bridge.config import load_project_inputs
from bridge.model_variant import load_effective_model
from bridge.section_search import (
    CandidateAnalysisCache,
    CandidateRecord,
    generate_single_downgrade_candidates,
    run_single_group_search,
    select_best_feasible_candidate,
)
from bridge.task2_baseline import load_task2_baseline, load_task2_config


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = PROJECT_ROOT / "data/task2_optimization.yaml"


@pytest.fixture(scope="module")
def search_context():
    baseline = load_task2_baseline(PROJECT_ROOT, CONFIG_PATH)
    inputs = load_project_inputs(
        PROJECT_ROOT / "data/model.json", PROJECT_ROOT / "data/analysis_config.yaml"
    )
    model = load_effective_model(
        PROJECT_ROOT / "data/model.json", PROJECT_ROOT / "data/model_variants/m1.json"
    )
    baseline_snapshot = copy.deepcopy(baseline)
    model_snapshot = copy.deepcopy(model)
    protected = (
        PROJECT_ROOT / "data/model.json",
        PROJECT_ROOT / "data/model_variants/m1.json",
        PROJECT_ROOT / "data/task1_design.yaml",
        PROJECT_ROOT / "docs/TASK1_DESIGN_REPORT.md",
        *sorted((PROJECT_ROOT / "results/task1").glob("*")),
    )
    hashes_before = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in protected}
    config = load_task2_config(CONFIG_PATH)
    result = run_single_group_search(
        baseline,
        model,
        inputs.analysis,
        int(config["search"]["max_single_group_steps"]),
    )
    hashes_after = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in protected}
    return (
        baseline,
        baseline_snapshot,
        model,
        model_snapshot,
        inputs.analysis,
        result,
        hashes_before,
        hashes_after,
    )


def test_generated_candidate_changes_exactly_one_group_by_one_level(search_context) -> None:
    baseline = search_context[0]
    candidates, _ = generate_single_downgrade_candidates(
        baseline, baseline.section_assignments, 1
    )
    original = {item.group_id: item for item in baseline.section_assignments}
    assert candidates
    for candidate in candidates:
        changed = [
            item
            for item in candidate.section_vector
            if item != original[item.group_id]
        ]
        assert len(changed) == 1
        assert changed[0].group_id == candidate.downgraded_group
        assert changed[0].section_index == original[changed[0].group_id].section_index - 1
        assert sum(
            item == original[item.group_id] for item in candidate.section_vector
        ) == 25


def test_groups_at_minimum_are_skipped_without_candidates(search_context) -> None:
    baseline = search_context[0]
    candidates, skipped = generate_single_downgrade_candidates(
        baseline, baseline.section_assignments, 1
    )
    generated_groups = {candidate.downgraded_group for candidate in candidates}
    expected_skipped = {
        item.group_id for item in baseline.section_assignments if item.section_index == 0
    }
    assert set(skipped) == expected_skipped
    assert not (generated_groups & expected_skipped)


def test_exact_candidate_cache_returns_same_analysis_without_recalculation(search_context) -> None:
    analysis = search_context[5].baseline_analysis
    vector_hash = analysis.summary.section_vector_hash
    calls = 0

    def evaluator():
        nonlocal calls
        calls += 1
        return analysis

    cache = CandidateAnalysisCache()
    first, first_hit = cache.get_or_evaluate(vector_hash, evaluator)
    second, second_hit = cache.get_or_evaluate(vector_hash, evaluator)
    assert first == second == analysis
    assert first_hit is False
    assert second_hit is True
    assert calls == 1


def test_search_does_not_mutate_baseline_model_or_task1_files(search_context) -> None:
    baseline, baseline_snapshot, model, model_snapshot, _, _, before, after = search_context
    assert baseline == baseline_snapshot
    assert model == model_snapshot
    assert before == after


def test_every_candidate_has_complete_fresh_structural_results(search_context) -> None:
    result = search_context[5]
    assert len(result.candidate_records) == 73
    assert len({record.section_vector_hash for record in result.candidate_records}) == 73
    assert all(record.rank_Kff == 164 for record in result.candidate_records)
    assert all(record.minimum_singular_value > 0.0 for record in result.candidate_records)
    assert all(record.force_balance_error <= 1.0e-10 for record in result.candidate_records)
    assert all(record.moment_balance_error <= 1.0e-10 for record in result.candidate_records)
    assert len(result.final_analysis.member_checks_json) == 94
    assert len(result.final_analysis.group_controls_json) == 26


def test_task1_control_groups_are_actually_evaluated_and_rejected(search_context) -> None:
    records = search_context[5].candidate_records
    strength = next(
        record
        for record in records
        if record.search_iteration == 1
        and record.downgraded_group == "frame_lower_chord_transition"
    )
    stability = next(
        record
        for record in records
        if record.search_iteration == 1
        and record.downgraded_group == "frame_upper_chord_midspan"
    )
    assert not strength.feasible and strength.rejection_reasons == ("strength_limit",)
    assert not stability.feasible and stability.rejection_reasons == ("stability_limit",)
    assert strength.strength_control_member in {5, 29}
    assert stability.stability_control_member == 9


def _record(
    group: str,
    mass: float,
    stability: float,
    strength: float,
    displacement: float,
) -> CandidateRecord:
    return CandidateRecord(
        1,
        group,
        group,
        "old",
        "new",
        mass,
        1.0,
        strength,
        1,
        stability,
        2,
        displacement,
        3,
        164,
        1.0,
        0.0,
        0.0,
        True,
        (),
        group,
        group,
        False,
    )


def test_best_candidate_uses_complete_deterministic_tie_break_order() -> None:
    records = (
        _record("z", 90.0, 0.8, 0.7, 0.04),
        _record("d", 80.0, 0.9, 0.6, 0.03),
        _record("c", 80.0, 0.8, 0.8, 0.03),
        _record("b", 80.0, 0.8, 0.7, 0.04),
        _record("a", 80.0, 0.8, 0.7, 0.04),
    )
    assert select_best_feasible_candidate(records).downgraded_group == "a"


def test_accepted_steps_strictly_reduce_mass_and_only_one_group(search_context) -> None:
    baseline, _, _, _, _, result, _, _ = search_context
    assert len(result.accepted_steps) == 5
    previous_mass = baseline.baseline_mass_kg
    for step in result.accepted_steps:
        assert step.mass_before_kg == pytest.approx(previous_mass)
        assert step.mass_after_kg < step.mass_before_kg
        previous_mass = step.mass_after_kg
    assert result.final_analysis.summary.total_mass_kg == pytest.approx(previous_mass)


def test_final_scan_has_no_feasible_single_group_downgrade(search_context) -> None:
    result = search_context[5]
    assert result.converged
    assert result.iterations[-1].accepted_candidate_id is None
    assert result.iterations[-1].feasible_candidate_ids == ()


def test_same_input_produces_identical_history_and_result_hash(search_context) -> None:
    baseline, _, model, _, analysis, result, _, _ = search_context
    repeated = run_single_group_search(baseline, model, analysis, 24)
    assert repeated.iterations == result.iterations
    assert repeated.accepted_steps == result.accepted_steps
    assert repeated.final_analysis.summary.result_hash == result.final_analysis.summary.result_hash
    assert repeated.final_section_vector == result.final_section_vector


def test_formal_search_outputs_have_expected_row_counts() -> None:
    output = PROJECT_ROOT / "results/task2/section_search"
    with (output / "candidate_evaluations.csv").open(encoding="utf-8") as stream:
        candidates = list(csv.DictReader(stream))
    with (output / "accepted_steps.csv").open(encoding="utf-8") as stream:
        accepted = list(csv.DictReader(stream))
    with (output / "rejected_candidates.csv").open(encoding="utf-8") as stream:
        rejected = list(csv.DictReader(stream))
    summary = json.loads(
        (output / "section_optimized_summary.json").read_text(encoding="utf-8")
    )
    assert len(candidates) == 73
    assert len(accepted) == 5
    assert len(rejected) > 0
    assert summary["global_optimum_claimed"] is False
    assert summary["search_method"] == "single_group_one_level_greedy"


def test_final_member_and_group_records_remain_94_74_20_26(search_context) -> None:
    result = search_context[5]
    members = [json.loads(item) for item in result.final_analysis.member_checks_json]
    assert len(members) == 94
    assert sum(record["element_family"] == "FRAME3D" for record in members) == 74
    assert sum(record["element_family"] == "TRUSS3D" for record in members) == 20
    assert len(result.final_analysis.group_controls_json) == 26
    assert {record["member_id"] for record in members} == set(range(1, 98)) - {62, 68, 93}


def test_final_mass_equals_sum_of_94_member_masses(search_context) -> None:
    result = search_context[5]
    members = [json.loads(item) for item in result.final_analysis.member_checks_json]
    assert sum(record["mass_kg"] for record in members) == pytest.approx(
        result.final_analysis.summary.total_mass_kg, rel=1.0e-12
    )


def test_every_infeasible_candidate_has_an_explicit_rejection_reason(search_context) -> None:
    rejected = [record for record in search_context[5].candidate_records if not record.feasible]
    assert rejected
    assert all(record.rejection_reasons for record in rejected)
    assert {reason for record in rejected for reason in record.rejection_reasons} <= {
        "strength_limit",
        "stability_limit",
        "vertical_displacement_limit",
        "Kff_not_full_rank",
        "force_balance",
        "moment_balance",
        "no_mass_reduction",
    }


def test_final_candidate_satisfies_all_batch_b_gates(search_context) -> None:
    baseline, _, _, _, _, result, _, _ = search_context
    final = result.final_analysis.summary
    assert final.feasible and final.rejection_reasons == ()
    assert final.max_strength_utilization <= baseline.constraints.strength_limit
    assert final.max_stability_utilization <= baseline.constraints.stability_limit
    assert final.max_abs_UY_m <= baseline.constraints.vertical_displacement_limit_m
    assert final.rank_Kff == final.size_Kff == 164
    assert final.force_balance_error <= 1.0e-10
    assert final.moment_balance_error <= 1.0e-10


def test_batch_b_history_contains_only_single_group_downgrades(search_context) -> None:
    baseline, _, _, _, _, result, _, _ = search_context
    original_groups = {assignment.group_id for assignment in baseline.section_assignments}
    assert len(original_groups) == 26
    assert all(step.accepted_group in original_groups for step in result.accepted_steps)
    assert all(
        candidate.downgraded_group in original_groups
        for candidate in result.candidate_records
    )
    assert load_task2_config(CONFIG_PATH)["search"]["topology_optimization_enabled"] is False
