from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

from bridge.config import load_project_inputs
from bridge.model_variant import load_effective_model
from bridge.task2_baseline import load_task2_baseline
from bridge.task2_evaluation import evaluate_task2_candidate


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = PROJECT_ROOT / "data/task2_optimization.yaml"


@pytest.fixture(scope="module")
def reproduction():
    baseline = load_task2_baseline(PROJECT_ROOT, CONFIG_PATH)
    inputs = load_project_inputs(
        PROJECT_ROOT / "data/model.json", PROJECT_ROOT / "data/analysis_config.yaml"
    )
    model = load_effective_model(
        PROJECT_ROOT / "data/model.json", PROJECT_ROOT / "data/model_variants/m1.json"
    )
    baseline_snapshot = copy.deepcopy(baseline)
    model_snapshot = copy.deepcopy(model)
    task1_files = tuple(sorted((PROJECT_ROOT / "results/task1").glob("*"))) + (
        PROJECT_ROOT / "docs/TASK1_DESIGN_REPORT.md",
        PROJECT_ROOT / "data/model.json",
        PROJECT_ROOT / "data/model_variants/m1.json",
        PROJECT_ROOT / "data/task1_design.yaml",
    )
    hashes_before = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in task1_files}
    first = evaluate_task2_candidate(
        baseline,
        model,
        baseline.section_assignments,
        inputs.analysis,
        baseline.constraints.K_factor,
    )
    second = evaluate_task2_candidate(
        baseline,
        model,
        baseline.section_assignments,
        inputs.analysis,
        baseline.constraints.K_factor,
    )
    hashes_after = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in task1_files}
    return (
        baseline,
        baseline_snapshot,
        model,
        model_snapshot,
        first,
        second,
        hashes_before,
        hashes_after,
    )


def test_candidate_reproduces_task1_mass_displacement_and_utilizations(reproduction) -> None:
    baseline, _, _, _, result, _, _, _ = reproduction
    assert result.total_mass_kg == pytest.approx(baseline.baseline_mass_kg, rel=1.0e-12)
    assert result.max_abs_UY_m == pytest.approx(
        baseline.reference_max_abs_UY_m, rel=1.0e-10, abs=1.0e-12
    )
    assert result.max_strength_utilization == pytest.approx(
        baseline.reference_max_strength_utilization, rel=1.0e-10
    )
    assert result.max_stability_utilization == pytest.approx(
        baseline.reference_max_stability_utilization, rel=1.0e-10
    )
    assert result.max_strength_member_id == 5
    assert result.max_stability_member_id == 9
    assert result.member_record_count == 94
    assert result.group_control_count == 26


def test_candidate_is_full_rank_balanced_and_feasible(reproduction) -> None:
    baseline, _, _, _, result, _, _, _ = reproduction
    assert result.rank_Kff == result.size_Kff == 164
    assert result.minimum_singular_value > 0.0
    assert result.force_balance_error <= baseline.constraints.force_balance_tolerance
    assert result.moment_balance_error <= baseline.constraints.moment_balance_tolerance
    assert result.feasible
    assert result.rejection_reasons == ()


def test_candidate_evaluation_is_deterministic_and_side_effect_free(reproduction) -> None:
    (
        baseline,
        baseline_snapshot,
        model,
        model_snapshot,
        first,
        second,
        hashes_before,
        hashes_after,
    ) = reproduction
    assert first == second
    assert first.result_hash == second.result_hash
    assert first.section_vector_hash == baseline.hashes.section_vector_hash
    assert baseline == baseline_snapshot
    assert model == model_snapshot
    assert hashes_before == hashes_after


def test_inactive_members_are_absent_from_candidate_baseline(reproduction) -> None:
    baseline, _, _, _, result, _, _, _ = reproduction
    assert not ({62, 68, 93} & baseline.active_member_ids)
    assert result.total_mass_kg == pytest.approx(3697.3522012636263, rel=1.0e-12)


def test_k_1_2_is_not_used_by_batch_a(reproduction) -> None:
    baseline, _, _, _, result, _, _, _ = reproduction
    assert baseline.constraints.K_factor == 1.0
    assert result.max_stability_utilization == pytest.approx(0.9958726099625066)


def test_formal_gate_records_two_identical_result_hashes() -> None:
    gate = json.loads(
        (PROJECT_ROOT / "results/task2/batch_a_baseline_gate.json").read_text(
            encoding="utf-8"
        )
    )
    assert gate["repeated_result_hashes"][0] == gate["repeated_result_hashes"][1]
    assert gate["reproduced"]["member_record_count"] == 94
    assert gate["reproduced"]["group_control_count"] == 26
