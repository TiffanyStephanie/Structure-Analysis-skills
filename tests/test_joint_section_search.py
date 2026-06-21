from __future__ import annotations

import copy
import csv
import json
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from bridge.config import load_project_inputs
from bridge.joint_section_search import (
    PAIR,
    SWAP,
    _known_batch_b_hashes,
    _protected_hashes,
    absolute_upgrade_caps,
    generate_one_down_one_up_swaps,
    generate_pair_downgrades,
    group_lengths_m,
    load_batch_b_vector,
    load_joint_search_config,
    run_joint_section_search,
    select_best_joint_candidate,
)
from bridge.model_variant import load_effective_model
from bridge.task2_baseline import load_task2_baseline


ROOT = Path(__file__).resolve().parents[1]
JOINT_CONFIG = ROOT / "data/task2_joint_search.yaml"
BASELINE_CONFIG = ROOT / "data/task2_optimization.yaml"
BATCH_B_SUMMARY = ROOT / "results/task2/section_search/section_optimized_summary.json"


@pytest.fixture(scope="module")
def joint_context():
    config = load_joint_search_config(JOINT_CONFIG)
    baseline = load_task2_baseline(ROOT, BASELINE_CONFIG)
    vector, mass, summary = load_batch_b_vector(baseline, BATCH_B_SUMMARY)
    inputs = load_project_inputs(ROOT / "data/model.json", ROOT / "data/analysis_config.yaml")
    model = load_effective_model(ROOT / "data/model.json", ROOT / "data/model_variants/m1.json")
    baseline_snapshot = copy.deepcopy(baseline)
    model_snapshot = copy.deepcopy(model)
    protected_before = _protected_hashes(ROOT)
    search = config["search"]
    result = run_joint_section_search(
        baseline,
        model,
        inputs.analysis,
        vector,
        mass,
        _known_batch_b_hashes(ROOT),
        mass_tolerance_kg=float(search["mass_reduction_tolerance_kg"]),
        max_accepted_steps=int(search["max_accepted_steps"]),
        max_candidate_fem_solves=int(search["max_candidate_fem_solves"]),
    )
    return {
        "config": config,
        "baseline": baseline,
        "vector": vector,
        "mass": mass,
        "summary": summary,
        "inputs": inputs,
        "model": model,
        "baseline_snapshot": baseline_snapshot,
        "model_snapshot": model_snapshot,
        "protected_before": protected_before,
        "result": result,
    }


def test_c1_candidates_change_exactly_two_different_groups_one_level(joint_context) -> None:
    baseline = joint_context["baseline"]
    current = joint_context["vector"]
    lengths = group_lengths_m(baseline, joint_context["model"])
    candidates = generate_pair_downgrades(baseline, current, 1, lengths)
    original = {item.group_id: item for item in current}
    assert len(candidates) == 55
    for candidate in candidates:
        changed = [item for item in candidate.section_vector if item != original[item.group_id]]
        assert candidate.candidate_type == PAIR
        assert len(changed) == 2
        assert candidate.downgraded_groups == tuple(sorted(candidate.downgraded_groups))
        assert {item.group_id for item in changed} == set(candidate.downgraded_groups)
        assert all(item.section_index == original[item.group_id].section_index - 1 for item in changed)


def test_c2_candidates_change_one_down_and_one_up_with_other_24_unchanged(joint_context) -> None:
    baseline = joint_context["baseline"]
    current = joint_context["vector"]
    lengths = group_lengths_m(baseline, joint_context["model"])
    candidates = generate_one_down_one_up_swaps(
        baseline, current, 1, lengths, joint_context["mass"], 1.0e-9
    )
    original = {item.group_id: item for item in current}
    assert len(candidates) == 275
    for candidate in candidates:
        changed = [item for item in candidate.section_vector if item != original[item.group_id]]
        assert candidate.candidate_type == SWAP
        assert len(changed) == 2
        down = candidate.downgraded_groups[0]
        up = candidate.upgraded_groups[0]
        assert down != up
        assert next(item for item in changed if item.group_id == down).section_index == original[down].section_index - 1
        assert next(item for item in changed if item.group_id == up).section_index == original[up].section_index + 1


def test_task1_plus_one_is_a_fixed_absolute_upgrade_cap(joint_context) -> None:
    baseline = joint_context["baseline"]
    caps = absolute_upgrade_caps(baseline)
    assert all(
        cap == min(item.section_index + 1, len(baseline.candidate_chain) - 1)
        for item in baseline.section_assignments
        for cap in (caps[item.group_id],)
    )
    current = tuple(
        replace(item, section_id=baseline.candidate_chain[caps[item.group_id]].section_id,
                section_index=caps[item.group_id])
        for item in joint_context["vector"]
    )
    candidates = generate_one_down_one_up_swaps(
        baseline,
        current,
        9,
        group_lengths_m(baseline, joint_context["model"]),
        1.0e99,
        1.0e-9,
    )
    assert candidates == ()


def test_candidate_vectors_are_unique_within_and_across_types(joint_context) -> None:
    baseline = joint_context["baseline"]
    lengths = group_lengths_m(baseline, joint_context["model"])
    pairs = generate_pair_downgrades(baseline, joint_context["vector"], 1, lengths)
    swaps = generate_one_down_one_up_swaps(
        baseline, joint_context["vector"], 1, lengths, joint_context["mass"], 1.0e-9
    )
    hashes = [item.section_vector_hash for item in (*pairs, *swaps)]
    assert len(hashes) == len(set(hashes)) == 330


def test_mass_prefiltered_swaps_are_not_fem_solved(joint_context) -> None:
    result = joint_context["result"]
    prefiltered = [record for record in result.candidate_records if record.mass_prefiltered]
    assert len(prefiltered) == 126
    assert all(record.candidate_type == SWAP for record in prefiltered)
    assert all(not record.fem_solved and record.result_hash is None for record in prefiltered)
    assert all(record.rejection_reasons == ("no_mass_reduction_prefilter",) for record in prefiltered)
    assert result.candidate_fem_solves == len(result.candidate_records) - len(prefiltered)


def test_every_solved_candidate_has_complete_new_structural_results(joint_context) -> None:
    solved = [record for record in joint_context["result"].candidate_records if record.fem_solved]
    assert len(solved) == 204
    assert all(record.rank_Kff == 164 and record.zero_mode_count == 0 for record in solved)
    assert all(record.minimum_singular_value and record.minimum_singular_value > 0.0 for record in solved)
    assert all(record.force_balance_error is not None and record.force_balance_error <= 1.0e-10 for record in solved)
    assert all(record.moment_balance_error is not None and record.moment_balance_error <= 1.0e-10 for record in solved)


def test_joint_search_does_not_mutate_baseline_model_or_frozen_files(joint_context) -> None:
    assert joint_context["baseline"] == joint_context["baseline_snapshot"]
    assert joint_context["model"] == joint_context["model_snapshot"]
    assert _protected_hashes(ROOT) == joint_context["protected_before"]


def test_search_stops_only_after_complete_neighborhood_has_no_feasible_candidate(joint_context) -> None:
    result = joint_context["result"]
    assert result.converged
    assert result.stop_reason == "complete_neighborhood_has_no_feasible_mass_reduction"
    assert len(result.iterations) == 1
    assert result.iterations[-1].accepted_candidate_id is None
    assert result.iterations[-1].feasible_candidate_ids == ()
    assert result.final_analysis.summary.total_mass_kg == pytest.approx(joint_context["mass"])


def test_final_records_remain_94_members_74_20_and_26_groups(joint_context) -> None:
    analysis = joint_context["result"].final_analysis
    members = [json.loads(item) for item in analysis.member_checks_json]
    assert len(members) == 94
    assert sum(item["element_family"] == "FRAME3D" for item in members) == 74
    assert sum(item["element_family"] == "TRUSS3D" for item in members) == 20
    assert len(analysis.group_controls_json) == 26
    assert {item["member_id"] for item in members} == set(range(1, 98)) - {62, 68, 93}


def test_rejection_reasons_are_explicit_and_within_approved_gates(joint_context) -> None:
    records = joint_context["result"].candidate_records
    assert records and all(not record.feasible for record in records)
    assert all(record.rejection_reasons for record in records)
    assert {reason for record in records for reason in record.rejection_reasons} <= {
        "strength_limit", "stability_limit", "vertical_displacement_limit",
        "Kff_not_full_rank", "force_balance", "moment_balance",
        "incomplete_member_records", "incomplete_group_controls",
        "zero_stiffness_modes", "no_mass_reduction",
        "no_mass_reduction_prefilter",
    }


def test_deterministic_selection_uses_type_then_group_ids_after_numeric_ties(joint_context) -> None:
    original = next(record for record in joint_context["result"].candidate_records if record.fem_solved)
    common = dict(
        feasible=True,
        rejection_reasons=(),
        mass_kg=100.0,
        max_stability_utilization=0.8,
        max_strength_utilization=0.7,
        max_abs_UY_m=0.04,
    )
    swap = replace(
        original, candidate_id="swap", candidate_type=SWAP,
        downgraded_groups=("a",), upgraded_groups=("b",), **common
    )
    pair_z = replace(
        original, candidate_id="pair-z", candidate_type=PAIR,
        downgraded_groups=("a", "z"), upgraded_groups=(), **common
    )
    pair_b = replace(
        original, candidate_id="pair-b", candidate_type=PAIR,
        downgraded_groups=("a", "b"), upgraded_groups=(), **common
    )
    assert select_best_joint_candidate((swap, pair_z, pair_b)).candidate_id == "pair-b"


def test_resource_limit_is_not_reported_as_convergence(joint_context) -> None:
    result = run_joint_section_search(
        joint_context["baseline"],
        joint_context["model"],
        joint_context["inputs"].analysis,
        joint_context["vector"],
        joint_context["mass"],
        _known_batch_b_hashes(ROOT),
        mass_tolerance_kg=1.0e-9,
        max_accepted_steps=100,
        max_candidate_fem_solves=0,
    )
    assert not result.converged
    assert result.stop_reason == "incomplete_limit_reached"


def test_same_input_produces_same_history_and_final_hash(joint_context) -> None:
    config = joint_context["config"]["search"]
    repeated = run_joint_section_search(
        joint_context["baseline"],
        joint_context["model"],
        joint_context["inputs"].analysis,
        joint_context["vector"],
        joint_context["mass"],
        _known_batch_b_hashes(ROOT),
        mass_tolerance_kg=float(config["mass_reduction_tolerance_kg"]),
        max_accepted_steps=int(config["max_accepted_steps"]),
        max_candidate_fem_solves=int(config["max_candidate_fem_solves"]),
    )
    result = joint_context["result"]
    assert repeated.iterations == result.iterations
    assert repeated.candidate_records == result.candidate_records
    assert repeated.final_analysis.summary.result_hash == result.final_analysis.summary.result_hash


def test_formal_output_counts_and_values_are_consistent() -> None:
    output = ROOT / "results/task2/joint_section_search"
    with (output / "pair_candidate_evaluations.csv").open(encoding="utf-8") as stream:
        pairs = list(csv.DictReader(stream))
    with (output / "swap_candidate_evaluations.csv").open(encoding="utf-8") as stream:
        swaps = list(csv.DictReader(stream))
    with (output / "accepted_joint_steps.csv").open(encoding="utf-8") as stream:
        accepted = list(csv.DictReader(stream))
    summary = json.loads((output / "section_optimized_final_summary.json").read_text(encoding="utf-8"))
    history = json.loads((output / "joint_search_history.json").read_text(encoding="utf-8"))
    assert len(pairs) == summary["generated_C1"] == 55
    assert len(swaps) == summary["generated_C2"] == 275
    assert accepted == [] and summary["accepted_steps"] == 0
    assert summary["M_section_kg"] == summary["M_section_single_kg"]
    assert history["converged"] and history["stop_reason"] == summary["stop_reason"]


def test_final_assignments_members_mass_and_hash_match_summary() -> None:
    output = ROOT / "results/task2/joint_section_search"
    summary = json.loads((output / "section_optimized_final_summary.json").read_text(encoding="utf-8"))
    with (output / "section_optimized_final_assignments.csv").open(encoding="utf-8") as stream:
        assignments = list(csv.DictReader(stream))
    with (output / "section_optimized_final_member_checks.csv").open(encoding="utf-8") as stream:
        members = list(csv.DictReader(stream))
    assert len(assignments) == 26 and len(members) == 94
    assert sum(float(item["mass_kg"]) for item in members) == pytest.approx(summary["M_section_kg"], rel=1.0e-12)
    assert {item["group_id"]: item["section_id"] for item in assignments} == {
        item["group_id"]: item["section_id"] for item in summary["final_section_vector"]
    }


def test_joint_config_keeps_topology_and_k_1_2_out_of_hard_constraints() -> None:
    config = load_joint_search_config(JOINT_CONFIG)
    assert config["search"]["topology_optimization_enabled"] is False
    assert config["search"]["upgrade_cap_above_task1_levels"] == 1
    assert config["sensitivity"]["K_1_2_is_hard_constraint"] is False


def test_batch_b_formal_files_are_byte_identical_to_committed_state() -> None:
    completed = subprocess.run(
        ["git", "diff", "--exit-code", "HEAD", "--", "results/task2/section_search"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
