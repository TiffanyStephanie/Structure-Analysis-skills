from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

from bridge.topology_pair_trial import _t2a_frozen_hashes, load_t2a_config
from bridge.topology_single_delete import _result_hash


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "data/task2_topology_pair_trial.yaml"
OUTPUT = ROOT / "results/task2/topology_pair_trial"


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


@pytest.fixture(scope="module")
def candidates() -> list[dict[str, object]]:
    return [
        _json(path)
        for path in sorted((OUTPUT / "candidate_results").glob("*/candidate.json"))
    ]


def test_t2a_scope_is_limited_to_three_independent_red_pairs() -> None:
    config = load_t2a_config(CONFIG)
    assert config["approved_pairs"] == [
        ["RED_XZ_01", "RED_XZ_02"],
        ["RED_XZ_01", "RED_XZ_03"],
        ["RED_XZ_02", "RED_XZ_03"],
    ]
    assert config["scope"] == {
        "independent_pair_trials": True,
        "auto_accept_topology": False,
        "triple_group_search": False,
        "include_red_xz_04": False,
        "include_blue_groups": False,
        "modal_analysis": False,
    }


def test_classification_uses_the_explicit_approved_mass_limits() -> None:
    classification = load_t2a_config(CONFIG)["classification"]
    assert classification["mechanically_feasible_mass_limit_kg"] == 3500.872371
    assert classification["improves_best_single_mass_limit_kg"] == 3459.557201


def test_all_three_candidates_are_generated_from_two_groups(candidates) -> None:
    assert len(candidates) == 3
    expected = {
        ("RED_XZ_01", "RED_XZ_02"),
        ("RED_XZ_01", "RED_XZ_03"),
        ("RED_XZ_02", "RED_XZ_03"),
    }
    assert {tuple(item["topology_groups"]) for item in candidates} == expected
    assert all(len(item["topology_groups"]) == 2 for item in candidates)
    assert all("RED_XZ_04" not in item["topology_groups"] for item in candidates)


def test_removed_union_and_generic_remaining_formula(candidates) -> None:
    t0 = {
        row["topology_group_id"]: set(json.loads(row["member_ids"]))
        for row in _csv(ROOT / "results/task2/topology_audit/topology_candidate_groups.csv")
    }
    for item in candidates:
        first, second = item["topology_groups"]
        assert not t0[first] & t0[second]
        union = t0[first] | t0[second]
        assert set(item["removed_member_ids"]) == union
        assert item["removed_member_count"] == len(union) == 8
        assert item["remaining_member_count"] == 94 - len(union) == 86
        assert item["expected_remaining_member_count"] == 94 - len(union)


def test_mandatory_and_geometric_dedup_members_are_never_removed(candidates) -> None:
    mandatory = {
        int(row["member_id"])
        for row in _csv(ROOT / "results/task2/topology_audit/mandatory_members.csv")
    }
    for item in candidates:
        removed = set(item["removed_member_ids"])
        assert not removed & mandatory
        assert not removed & {62, 68, 93}


def test_t0_mutually_exclusive_pair_fails_before_finite_element_analysis(candidates) -> None:
    conflict = next(
        item for item in candidates
        if item["candidate_id"] == "PAIR_RED_XZ_02__RED_XZ_03"
    )
    assert not conflict["quick_gate_pass"]
    assert not conflict["fem_solved"]
    assert conflict["rejection_reasons"] == ["groups_mutually_exclusive"]
    assert conflict["preoptimization"] == {}
    assert conflict["final"] == {}


def test_two_nonconflicting_pairs_are_independently_solved(candidates) -> None:
    solved = [item for item in candidates if item["fem_solved"]]
    assert {item["candidate_id"] for item in solved} == {
        "PAIR_RED_XZ_01__RED_XZ_02",
        "PAIR_RED_XZ_01__RED_XZ_03",
    }
    baseline_hash = _json(OUTPUT / "baseline.json")["fixed_section_vector_hash"]
    assert {item["preoptimization"]["section_vector_hash"] for item in solved} == {
        baseline_hash
    }


def test_design_cases_are_separate_and_both_half_spans_include_midspan_nodes() -> None:
    cases = load_t2a_config(CONFIG)["design_cases"]
    assert cases["full_symmetric"] == [2, 3, 4, 5, 6, 14, 15, 16, 17, 18]
    assert cases["left_half_including_midspan"] == [2, 3, 4, 14, 15, 16]
    assert cases["right_half_including_midspan"] == [4, 5, 6, 16, 17, 18]
    assert {4, 16} <= set(cases["left_half_including_midspan"])
    assert {4, 16} <= set(cases["right_half_including_midspan"])
    assert cases["left_half_including_midspan"] != cases["right_half_including_midspan"]


def test_each_solved_candidate_uses_fresh_self_weight_in_three_cases(candidates) -> None:
    for item in candidates:
        if not item["fem_solved"]:
            continue
        cases = _json(OUTPUT / "candidate_results" / item["candidate_id"] / "load_cases.json")
        assert [case["case_id"] for case in cases] == [
            "full_symmetric", "left_half_including_midspan", "right_half_including_midspan"
        ]
        weights = [case["self_weight_N"] for case in cases]
        assert max(weights) - min(weights) <= 1.0e-10
        assert all(case["force_balance_error"] <= 1.0e-10 for case in cases)
        assert all(case["moment_balance_error"] <= 1.0e-10 for case in cases)
        assert all(case["solve_residual_error"] <= 1.0e-10 for case in cases)


def test_matrix_and_independent_stiffness_gates_are_recorded(candidates) -> None:
    solved = [item for item in candidates if item["fem_solved"]]
    assert all(item["final"]["matrix_diagnostics"]["rank"] == 164 for item in solved)
    assert all(item["final"]["matrix_diagnostics"]["zero_mode_count"] == 0 for item in solved)
    for item in solved:
        final = item["final"]
        assert final["matrix_diagnostics"]["K_symmetry_relative"] <= 1.0e-12
        assert final["matrix_diagnostics"]["M_symmetry_relative"] <= 1.0e-12
        assert final["stiffness_gates"]["coupling_absolute"] <= 0.3005618424026259


def test_only_one_pair_passes_stiffness_gate_and_reoptimizes(candidates) -> None:
    summary = _json(OUTPUT / "t2a_summary.json")
    assert summary["stiffness_gate_pass_count"] == 1
    assert summary["reoptimization_converged_count"] == 1
    reoptimized = [item for item in candidates if item["reoptimization_converged"]]
    assert [item["candidate_id"] for item in reoptimized] == [
        "PAIR_RED_XZ_01__RED_XZ_03"
    ]


def test_reoptimized_mass_controls_feasibility_not_raw_removed_mass(candidates) -> None:
    baseline_mass = _json(OUTPUT / "baseline.json")["M_section_kg"]
    result = next(item for item in candidates if item["reoptimization_converged"])
    direct_subtraction = baseline_mass - result["removed_raw_mass_kg"]
    assert result["reoptimized_mass_kg"] != pytest.approx(direct_subtraction, abs=1.0e-9)
    assert result["net_reduction_from_M_section_kg"] == pytest.approx(
        baseline_mass - result["reoptimized_mass_kg"], abs=1.0e-9
    )


def test_pair_01_03_is_feasible_and_improves_best_single(candidates) -> None:
    result = next(item for item in candidates if item["candidate_id"].endswith("01__RED_XZ_03"))
    assert result["mechanically_feasible"]
    assert result["improves_best_single"]
    assert result["reoptimized_mass_kg"] == pytest.approx(3313.8659282334884, abs=1.0e-9)
    assert result["reoptimized_mass_kg"] < 3500.872371
    assert result["reoptimized_mass_kg"] < 3459.557201
    assert result["max_strength_utilization"] <= 1.0
    assert result["max_stability_utilization"] <= 1.0
    assert result["max_abs_UY_m"] <= 0.06


def test_member_envelope_and_assignments_cover_all_86_remaining_members(candidates) -> None:
    member_rows = _csv(OUTPUT / "candidate_member_checks.csv")
    assignment_rows = _csv(OUTPUT / "candidate_section_assignments.csv")
    counts = Counter(row["candidate_id"] for row in member_rows)
    solved_ids = {item["candidate_id"] for item in candidates if item["fem_solved"]}
    assert counts == {candidate_id: 86 for candidate_id in solved_ids}
    for candidate_id in solved_ids:
        members = {
            int(row["member_id"]) for row in member_rows if row["candidate_id"] == candidate_id
        }
        assigned = {
            member
            for row in assignment_rows if row["candidate_id"] == candidate_id
            for member in json.loads(row["member_ids"])
        }
        assert len(members) == 86
        assert assigned == members


def test_three_case_envelope_records_control_cases() -> None:
    rows = _csv(OUTPUT / "candidate_member_checks.csv")
    valid = {"full_symmetric", "left_half_including_midspan", "right_half_including_midspan"}
    assert all(row["governing_design_case"] in valid for row in rows)
    assert all(row["strength_control_case"] in valid for row in rows)
    assert all(not row["stability_control_case"] or row["stability_control_case"] in valid for row in rows)


def test_summary_recommends_pair_without_auto_accepting_it() -> None:
    summary = _json(OUTPUT / "t2a_summary.json")
    assert summary["status"] == "complete"
    assert summary["candidate_count"] == 3
    assert summary["quick_gate_pass_count"] == 2
    assert summary["fem_solved_count"] == 2
    assert summary["mechanically_feasible_count"] == 1
    assert summary["improves_best_single_count"] == 1
    assert summary["recommended_current_scheme"] == "PAIR_RED_XZ_01__RED_XZ_03"
    assert not load_t2a_config(CONFIG)["scope"]["auto_accept_topology"]


def test_checkpoints_bind_configuration_frozen_files_and_results(candidates) -> None:
    config_hash = hashlib.sha256(CONFIG.read_bytes()).hexdigest()
    frozen_hash = _result_hash(_t2a_frozen_hashes(ROOT))
    for item in candidates:
        checkpoint = _json(
            OUTPUT / "candidate_results" / item["candidate_id"] / "checkpoint.json"
        )
        assert checkpoint["algorithm_version"] == "t2a-red-pair-trial-v1"
        assert checkpoint["config_hash"] == config_hash
        assert checkpoint["frozen_hashes_hash"] == frozen_hash
        assert checkpoint["topology_hash"] == item["topology_hash"]
        assert checkpoint["result_hash"] == item["result_hash"]
        assert checkpoint["status"] == "complete"


def test_all_frozen_t1_and_earlier_files_remain_byte_identical() -> None:
    baseline = _json(OUTPUT / "baseline.json")
    assert _t2a_frozen_hashes(ROOT) == baseline["frozen_file_hashes"]
    for relative, expected in baseline["frozen_file_hashes"].items():
        assert hashlib.sha256((ROOT / relative).read_bytes()).hexdigest() == expected


def test_resources_finish_below_limits() -> None:
    summary = _json(OUTPUT / "t2a_summary.json")
    resources = load_t2a_config(CONFIG)["resources"]
    assert summary["model_assembly_count"] == summary["section_vector_evaluation_count"]
    assert summary["model_assembly_count"] < resources["maximum_assignment_evaluations_total"]
    assert summary["linear_right_hand_side_solve_count"] == 14 * summary["model_assembly_count"]
    assert "incomplete_limit_reached" not in summary["rejection_reason_counts"]
