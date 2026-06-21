from __future__ import annotations

import copy
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from bridge.config import load_project_inputs
from bridge.design_groups import load_task1_design
from bridge.model_variant import load_effective_model
from bridge.sections import load_chs_catalogue
from bridge.task1_iteration import (
    Task1IterationError,
    choose_constraint_upgrades,
    monotonic_candidate_chain,
    run_task1_iteration,
    select_displacement_upgrade,
    write_task1_raw_results,
)
import bridge.task1_iteration as iteration_module


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = PROJECT_ROOT / "data" / "model.json"
M1_PATH = PROJECT_ROOT / "data" / "model_variants" / "m1.json"
TASK1_PATH = PROJECT_ROOT / "data" / "task1_design.yaml"
MODEL_SHA256 = "3efcd21d7a5d7d81d88e397db6740e2b47cdf42200a072382aa6a6116c439a96"
M1_SHA256 = "1f67aa12865c56ed2a3340bd19c0806856b54491091be20cdbe4834fed1d8305"


@pytest.fixture(scope="module")
def task1_inputs():
    inputs = load_project_inputs(MODEL_PATH, PROJECT_ROOT / "data" / "analysis_config.yaml")
    model = load_effective_model(MODEL_PATH, M1_PATH)
    config = load_task1_design(TASK1_PATH)
    catalogue = load_chs_catalogue(
        PROJECT_ROOT / "data" / "chs_candidates.csv",
        rho_kg_m3=float(inputs.analysis["material"]["rho"]),
    )
    return model, inputs.analysis, config, catalogue


@pytest.fixture(scope="module")
def converged_result(task1_inputs):
    return run_task1_iteration(*task1_inputs)


def test_initial_26_groups_receive_smallest_legal_chain_section(task1_inputs) -> None:
    _, _, config, catalogue = task1_inputs
    chain = monotonic_candidate_chain(catalogue)
    initial = chain[config["self_weight_iteration"]["initial_section_index"]]
    assert len(config["design_groups"]) == 26
    assert initial.section_id == "CHS-60x4"
    assert initial.D_m > 2.0 * initial.t_m > 0.0
    assert min(initial.A_m2, initial.Imin_m4, initial.J_m4, initial.Wy_m3) > 0.0
    assert config["self_weight_iteration"]["initial_section_reason"]


def test_candidate_chain_is_strictly_property_and_mass_increasing(task1_inputs) -> None:
    *_, catalogue = task1_inputs
    chain = monotonic_candidate_chain(catalogue)
    for previous, current in zip(chain, chain[1:], strict=False):
        assert current.A_m2 > previous.A_m2
        assert current.Imin_m4 > previous.Imin_m4
        assert current.Wy_m3 > previous.Wy_m3
        assert current.J_m4 > previous.J_m4
        assert current.mass_kg_per_m > previous.mass_kg_per_m


def test_strength_violation_upgrades_only_violating_group() -> None:
    indices = {"strength": 0, "qualified": 0}
    metrics = {
        "strength": {
            "maximum_strength_utilization": 1.01,
            "maximum_stability_utilization": 0.2,
        },
        "qualified": {
            "maximum_strength_utilization": 0.5,
            "maximum_stability_utilization": 0.5,
        },
    }
    assert choose_constraint_upgrades(indices, metrics, 5) == ("strength",)


def test_stability_violation_triggers_group_upgrade() -> None:
    indices = {"stability": 0}
    metrics = {
        "stability": {
            "maximum_strength_utilization": 0.5,
            "maximum_stability_utilization": 1.01,
        }
    }
    assert choose_constraint_upgrades(indices, metrics, 5) == ("stability",)


def test_maximum_section_violation_stops() -> None:
    with pytest.raises(Task1IterationError, match="Maximum candidate"):
        choose_constraint_upgrades(
            {"blocked": 3},
            {
                "blocked": {
                    "maximum_strength_utilization": 1.1,
                    "maximum_stability_utilization": 0.0,
                }
            },
            3,
        )


def test_displacement_efficiency_selects_best_positive_trial() -> None:
    selected = select_displacement_upgrade(
        0.07,
        1000.0,
        {
            "inefficient": (0.065, 1100.0),
            "best": (0.060, 1100.0),
            "heavier": (0.050, 1400.0),
            "no_reduction": (0.071, 1001.0),
        },
    )
    assert selected == "best"


def test_no_helpful_displacement_upgrade_stops() -> None:
    with pytest.raises(Task1IterationError, match="No one-level"):
        select_displacement_upgrade(0.07, 1000.0, {"bad": (0.071, 1100.0)})


def test_displacement_upgrade_reanalyzes_every_one_step_candidate(monkeypatch) -> None:
    calls: list[dict[str, int]] = []

    def fake_analyze(model, analysis, config, chain, indices):
        del model, analysis, config, chain
        calls.append(dict(indices))
        if indices["group_a"] == 1:
            return SimpleNamespace(
                maximum_vertical_displacement_m=0.060,
                total_mass_kg=1100.0,
            )
        return SimpleNamespace(
            maximum_vertical_displacement_m=0.065,
            total_mass_kg=1100.0,
        )

    monkeypatch.setattr(iteration_module, "analyze_assignment", fake_analyze)
    selected = iteration_module._trial_displacement_upgrade(
        {},
        {},
        {},
        (object(), object()),
        {"group_a": 0, "group_b": 0},
        SimpleNamespace(maximum_vertical_displacement_m=0.07, total_mass_kg=1000.0),
    )
    assert selected == "group_a"
    assert calls == [{"group_a": 1, "group_b": 0}, {"group_a": 0, "group_b": 1}]


def test_actual_section_indices_never_decrease(converged_result) -> None:
    histories = [record["section_indices"] for record in converged_result.iterations]
    for previous, current in zip(histories, histories[1:], strict=False):
        assert all(current[group_id] >= previous[group_id] for group_id in current)


def test_self_weight_and_mass_do_not_accumulate_on_identical_rounds(converged_result) -> None:
    penultimate, final = converged_result.iterations[-2:]
    assert penultimate["section_indices"] == final["section_indices"]
    assert penultimate["total_mass_kg"] == final["total_mass_kg"]
    assert penultimate["self_weight_force_error"] <= 1.0e-12
    assert final["self_weight_force_error"] <= 1.0e-12


def test_inactive_members_are_excluded_from_final_mass(converged_result) -> None:
    records = converged_result.final_analysis.design.members
    assert len(records) == 94
    assert {record["member_id"] for record in records} == set(range(1, 98)) - {62, 68, 93}
    assert sum(record["mass_kg"] for record in records) == pytest.approx(
        converged_result.final_analysis.total_mass_kg, rel=1.0e-12
    )


def test_same_inputs_produce_identical_iteration_history(task1_inputs, converged_result) -> None:
    repeated = run_task1_iteration(*task1_inputs)
    assert repeated.iterations == converged_result.iterations
    assert repeated.final_analysis.section_indices == converged_result.final_analysis.section_indices


def test_maximum_iteration_limit_stops_unconverged_run(task1_inputs) -> None:
    with pytest.raises(Task1IterationError, match="did not converge within 1 iterations"):
        run_task1_iteration(*task1_inputs, maximum_iterations=1)


def test_convergence_requires_two_unchanged_feasible_rounds(converged_result) -> None:
    assert not converged_result.iterations[-2]["converged"]
    assert converged_result.iterations[-2]["feasible_streak"] == 1
    assert converged_result.iterations[-1]["converged"]
    assert converged_result.iterations[-1]["feasible_streak"] == 2
    assert converged_result.iterations[-1]["relative_mass_change"] < 1.0e-4


def test_every_iteration_is_full_rank_and_balanced(converged_result) -> None:
    for record in converged_result.iterations:
        assert record["rank_Kff"] == record["size_Kff"] == 164
        assert record["force_balance_error"] <= 1.0e-8
        assert record["moment_balance_error"] <= 1.0e-8


def test_all_members_and_groups_remain_fixed(converged_result, task1_inputs) -> None:
    model, _, config, _ = task1_inputs
    assert len(converged_result.final_analysis.design.members) == 94
    assert len(converged_result.final_analysis.design.group_controls) == 26
    assert set(converged_result.final_analysis.design.group_controls) == set(
        config["design_groups"]
    )
    assert len(model["elements"]) == 94


def test_authoritative_model_variant_and_grouping_are_not_mutated(task1_inputs) -> None:
    model, _, config, _ = task1_inputs
    model_snapshot = copy.deepcopy(model)
    groups_snapshot = copy.deepcopy(config["design_groups"])
    assert hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest() == MODEL_SHA256
    assert hashlib.sha256(M1_PATH.read_bytes()).hexdigest() == M1_SHA256
    assert model == model_snapshot
    assert config["design_groups"] == groups_snapshot


def test_raw_result_writer_produces_required_row_counts(
    tmp_path: Path, converged_result, task1_inputs
) -> None:
    _, _, config, _ = task1_inputs
    write_task1_raw_results(converged_result, config, tmp_path)
    assert (tmp_path / "iteration_history.csv").read_text(encoding="utf-8").count("\n") == 10
    assert (tmp_path / "section_assignments.csv").read_text(encoding="utf-8").count("\n") == 27
    assert (tmp_path / "member_checks.csv").read_text(encoding="utf-8").count("\n") == 95
    assert (tmp_path / "group_controls.csv").read_text(encoding="utf-8").count("\n") == 27
    assert (tmp_path / "task1_design_raw.json").is_file()
