from __future__ import annotations

import json
from pathlib import Path

import pytest

from bridge.config import load_project_inputs
from bridge.design_groups import load_task1_design
from bridge.model_variant import load_effective_model
from bridge.sections import load_chs_catalogue
from bridge.task1_sensitivity import (
    run_fixed_section_sensitivity,
    write_sensitivity_results,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def sensitivity_result():
    inputs = load_project_inputs(
        PROJECT_ROOT / "data/model.json", PROJECT_ROOT / "data/analysis_config.yaml"
    )
    model = load_effective_model(
        PROJECT_ROOT / "data/model.json", PROJECT_ROOT / "data/model_variants/m1.json"
    )
    config = load_task1_design(PROJECT_ROOT / "data/task1_design.yaml")
    catalogue = load_chs_catalogue(PROJECT_ROOT / "data/chs_candidates.csv")
    raw = json.loads(
        (PROJECT_ROOT / "results/task1/task1_design_raw.json").read_text(encoding="utf-8")
    )
    result = run_fixed_section_sensitivity(
        model,
        inputs.analysis,
        config,
        catalogue,
        raw["iteration_history"][-1]["section_indices"],
    )
    return result, raw


def test_exact_four_fixed_section_cases_are_run(sensitivity_result) -> None:
    result, _ = sensitivity_result
    assert [case["case_id"] for case in result.cases] == [
        "load_45k_K_1_0",
        "load_60k_K_0_8",
        "load_60k_K_1_0",
        "load_60k_K_1_2",
    ]


def test_all_cases_preserve_final_section_hash_and_mass(sensitivity_result) -> None:
    result, raw = sensitivity_result
    expected_hash = raw["iteration_history"][-1]["section_vector_hash"]
    assert result.fixed_section_vector_hash == expected_hash
    assert result.total_mass_kg == pytest.approx(raw["summary"]["total_mass_kg"], rel=1.0e-12)
    assert all(case["section_vector_hash"] == expected_hash for case in result.cases)
    assert all(case["total_mass_kg"] == result.total_mass_kg for case in result.cases)


def test_k_only_cases_have_identical_static_displacement(sensitivity_result) -> None:
    result, _ = sensitivity_result
    cases = {case["case_id"]: case for case in result.cases}
    displacements = [
        cases[case_id]["maximum_vertical_displacement_m"]
        for case_id in ("load_60k_K_0_8", "load_60k_K_1_0", "load_60k_K_1_2")
    ]
    assert displacements[0] == displacements[1] == displacements[2]


def test_baseline_sensitivity_reproduces_converged_task1_result(sensitivity_result) -> None:
    result, raw = sensitivity_result
    baseline = next(case for case in result.cases if case["case_id"] == "load_60k_K_1_0")
    assert baseline["maximum_vertical_displacement_m"] == pytest.approx(
        raw["summary"]["maximum_vertical_displacement_m"], rel=1.0e-12
    )
    assert baseline["maximum_strength_utilization"] == pytest.approx(
        raw["summary"]["maximum_strength_utilization"], rel=1.0e-12
    )
    assert baseline["maximum_stability_utilization"] == pytest.approx(
        raw["summary"]["maximum_stability_utilization"], rel=1.0e-12
    )


def test_sensitivity_cases_remain_full_rank_and_balanced(sensitivity_result) -> None:
    result, _ = sensitivity_result
    for case in result.cases:
        assert case["Kff_rank"] == case["Kff_size"] == 164
        assert case["force_balance_error"] <= 1.0e-8
        assert case["moment_balance_error"] <= 1.0e-8


def test_sensitivity_writer_marks_no_redesign(tmp_path: Path, sensitivity_result) -> None:
    result, _ = sensitivity_result
    write_sensitivity_results(result, tmp_path)
    payload = json.loads((tmp_path / "sensitivity_results.json").read_text(encoding="utf-8"))
    assert payload["fixed_sections"] is True
    assert payload["redesign_performed"] is False
    assert len(payload["cases"]) == 4
