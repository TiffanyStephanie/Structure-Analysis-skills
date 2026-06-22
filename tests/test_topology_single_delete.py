from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import pytest

from bridge.topology_single_delete import (
    _result_hash,
    _t1_frozen_hashes,
    load_t1_config,
    validate_checkpoint,
)
from bridge.task2_baseline import Task2BaselineError


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "results/task2/topology_single_delete"
CONFIG = ROOT / "data/task2_topology_single_delete.yaml"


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


def test_t1_scope_is_independent_and_does_not_accept_topology() -> None:
    scope = load_t1_config(CONFIG)["scope"]
    assert scope == {
        "independent_single_group_deletion": True,
        "combination_search": False,
        "modal_analysis": False,
        "auto_accept_topology": False,
    }


def test_all_twelve_candidates_start_from_the_same_frozen_baseline(candidates) -> None:
    baseline = _json(OUTPUT / "baseline.json")
    assert baseline["source_commit"] == "bb13c35d74e83b193ce42db5bbdb4a2b72f45b0d"
    assert baseline["M_section_kg"] == pytest.approx(3500.872370657247, abs=1.0e-9)
    assert len(candidates) == 12
    assert len({item["preoptimization"]["section_vector_hash"] for item in candidates}) == 1
    assert {
        item["preoptimization"]["section_vector_hash"] for item in candidates
    } == {baseline["fixed_section_vector_hash"]}


def test_each_candidate_deletes_exactly_one_disjoint_t0_group(candidates) -> None:
    groups = [set(item["member_ids"]) for item in candidates]
    assert all(groups)
    assert all(not left & right for index, left in enumerate(groups) for right in groups[index + 1 :])
    assert len(set().union(*groups)) == 32


def test_remaining_member_formula_and_red_blue_specific_counts(candidates) -> None:
    for item in candidates:
        removed = item["removed_member_count"]
        assert item["remaining_member_count"] == 94 - removed
        assert item["expected_remaining_member_count"] == 94 - removed
        if item["candidate_type"] == "red_full_xz_branch":
            assert removed == 4
            assert item["remaining_member_count"] == 90
        else:
            assert removed == 2
            assert item["remaining_member_count"] == 92


def test_mandatory_and_geometric_dedup_members_are_protected(candidates) -> None:
    mandatory = {int(row["member_id"]) for row in _csv(
        ROOT / "results/task2/topology_audit/mandatory_members.csv"
    )}
    removed = {member for item in candidates for member in item["member_ids"]}
    assert not mandatory & removed
    assert not {62, 68, 93} & removed


def test_blue_alternatives_are_independent_and_mutually_exclusive(candidates) -> None:
    blue = [item for item in candidates if item["candidate_type"].startswith("blue_")]
    by_parent: dict[str, list[dict[str, object]]] = defaultdict(list)
    for item in blue:
        by_parent[str(item["parent_group"])].append(item)
    assert len(by_parent) == 4
    for alternatives in by_parent.values():
        assert {item["alternative_label"] for item in alternatives} == {"A", "B"}
        ids = {item["topology_group_id"] for item in alternatives}
        assert {item["exclusive_with"] for item in alternatives} == ids
        assert not set(alternatives[0]["member_ids"]) & set(alternatives[1]["member_ids"])


def test_all_candidates_pass_quick_gate_and_rebuild_finite_element_model(candidates) -> None:
    assert all(item["quick_gate_pass"] for item in candidates)
    assert all(item["fem_solved"] for item in candidates)
    assert all(item["Kff_rank"] == 164 and item["zero_mode_count"] == 0 for item in candidates)


def test_three_design_cases_are_exact_and_include_midspan() -> None:
    cases = load_t1_config(CONFIG)["design_cases"]
    assert cases["full_symmetric"] == [2, 3, 4, 5, 6, 14, 15, 16, 17, 18]
    assert cases["left_half_including_midspan"] == [2, 3, 4, 14, 15, 16]
    assert cases["right_half_including_midspan"] == [4, 5, 6, 16, 17, 18]
    assert {4, 16} <= set(cases["left_half_including_midspan"])
    assert {4, 16} <= set(cases["right_half_including_midspan"])
    assert cases["vertical_load_per_node_N"] == -60000.0


def test_each_design_case_has_fresh_identical_self_weight(candidates) -> None:
    for item in candidates:
        cases = _json(
            OUTPUT / "candidate_results" / item["topology_group_id"] / "load_cases.json"
        )
        assert len(cases) == 3
        weights = [case["self_weight_N"] for case in cases]
        assert max(weights) - min(weights) <= 1.0e-10
        assert all(case["force_balance_error"] <= 1.0e-10 for case in cases)
        assert all(case["moment_balance_error"] <= 1.0e-10 for case in cases)
        assert all(case["solve_residual_error"] <= 1.0e-10 for case in cases)


def test_member_checks_cover_every_remaining_member_for_every_candidate(candidates) -> None:
    rows = _csv(OUTPUT / "candidate_member_checks.csv")
    counts = Counter(row["topology_group_id"] for row in rows)
    assert counts == {
        item["topology_group_id"]: item["remaining_member_count"] for item in candidates
    }
    for item in candidates:
        member_ids = {
            int(row["member_id"])
            for row in rows
            if row["topology_group_id"] == item["topology_group_id"]
        }
        assert len(member_ids) == item["remaining_member_count"]
        assert not member_ids & set(item["member_ids"])


def test_three_case_member_envelope_records_governing_cases() -> None:
    rows = _csv(OUTPUT / "candidate_member_checks.csv")
    valid = {"full_symmetric", "left_half_including_midspan", "right_half_including_midspan"}
    assert all(row["governing_design_case"] in valid for row in rows)
    assert all(row["strength_control_case"] in valid for row in rows)
    assert all(not row["stability_control_case"] or row["stability_control_case"] in valid for row in rows)


def test_fixed_stiffness_and_coupling_gates_use_approved_limits() -> None:
    config = load_t1_config(CONFIG)["gates"]
    baseline = _json(OUTPUT / "baseline.json")
    assert config["minimum_singular_value"] == pytest.approx(21313.046175990145)
    assert config["coupling_baseline"] == pytest.approx(0.2732380385478417)
    assert config["coupling_limit_relative_10_percent"] == pytest.approx(
        0.3005618424026259
    )
    assert baseline["t0_legacy_limit_not_used"] == pytest.approx(0.37323803854784166)


def test_stiffness_gates_are_independent_and_only_three_enter_reoptimization(candidates) -> None:
    reoptimized = {item["topology_group_id"] for item in candidates if item["reoptimization_converged"]}
    assert reoptimized == {"RED_XZ_01", "RED_XZ_02", "RED_XZ_03"}
    summary = _json(OUTPUT / "t1_summary.json")
    assert summary["stiffness_gate_pass_count"] == 3
    assert summary["reoptimization_converged_count"] == 3


def test_reoptimized_mass_not_raw_removed_mass_controls_acceptance(candidates) -> None:
    baseline_mass = _json(OUTPUT / "baseline.json")["M_section_kg"]
    for item in candidates:
        if item["reoptimization_converged"]:
            direct_subtraction = baseline_mass - item["removed_raw_mass_kg"]
            assert item["reoptimized_mass_kg"] != pytest.approx(direct_subtraction, abs=1.0e-9)
            assert item["net_reduction_kg"] == pytest.approx(
                baseline_mass - item["reoptimized_mass_kg"], abs=1.0e-9
            )
            assert item["feasible"] == (item["reoptimized_mass_kg"] < baseline_mass)


def test_two_independent_candidates_are_feasible_and_best_is_red_xz_02(candidates) -> None:
    feasible = [item for item in candidates if item["feasible"]]
    assert {item["topology_group_id"] for item in feasible} == {"RED_XZ_01", "RED_XZ_02"}
    best = min(feasible, key=lambda item: item["reoptimized_mass_kg"])
    summary = _json(OUTPUT / "t1_summary.json")
    assert best["topology_group_id"] == summary["best_independent_candidate"] == "RED_XZ_02"
    assert best["reoptimized_mass_kg"] == pytest.approx(3459.557201437232, abs=1.0e-9)


def test_checkpoints_bind_algorithm_topology_and_result_hash(candidates) -> None:
    config_hash = hashlib.sha256(CONFIG.read_bytes()).hexdigest()
    frozen_hashes_hash = _result_hash(_t1_frozen_hashes(ROOT))
    for item in candidates:
        checkpoint = _json(
            OUTPUT / "candidate_results" / item["topology_group_id"] / "checkpoint.json"
        )
        assert checkpoint["algorithm_version"] == "t1-single-delete-v1"
        assert checkpoint["config_hash"] == config_hash
        assert checkpoint["frozen_hashes_hash"] == frozen_hashes_hash
        assert checkpoint["topology_hash"] == item["topology_hash"]
        assert checkpoint["section_vector_hash"] == item["section_vector_hash"]
        assert checkpoint["result_hash"] == item["result_hash"]
        assert checkpoint["status"] == "complete"


def test_incompatible_checkpoint_is_rejected(candidates) -> None:
    item = candidates[0]
    checkpoint = _json(
        OUTPUT / "candidate_results" / item["topology_group_id"] / "checkpoint.json"
    )
    arguments = {
        "algorithm_version": "t1-single-delete-v1",
        "source_commit": "bb13c35d74e83b193ce42db5bbdb4a2b72f45b0d",
        "config_hash": hashlib.sha256(CONFIG.read_bytes()).hexdigest(),
        "frozen_hashes_hash": _result_hash(_t1_frozen_hashes(ROOT)),
        "topology_hash": item["topology_hash"],
        "section_vector_hash": item["section_vector_hash"],
    }
    validate_checkpoint(checkpoint, **arguments)
    invalid = dict(checkpoint, topology_hash="changed")
    with pytest.raises(Task2BaselineError, match="topology_hash"):
        validate_checkpoint(invalid, **arguments)


def test_result_hash_function_is_deterministic_and_order_independent() -> None:
    assert _result_hash({"a": 1, "b": [2, 3]}) == _result_hash({"b": [2, 3], "a": 1})


def test_frozen_files_remain_byte_identical() -> None:
    baseline = _json(OUTPUT / "baseline.json")
    assert _t1_frozen_hashes(ROOT) == baseline["frozen_file_hashes"]
    for relative, expected in baseline["frozen_file_hashes"].items():
        assert hashlib.sha256((ROOT / relative).read_bytes()).hexdigest() == expected


def test_t1_completed_without_resource_limit() -> None:
    summary = _json(OUTPUT / "t1_summary.json")
    assert summary["status"] == "complete"
    assert summary["candidate_count"] == 12
    assert summary["quick_gate_pass_count"] == 12
    assert summary["fem_solved_count"] == 12
    assert summary["matrix_gate_pass_count"] == 12
    assert summary["feasible_candidate_count"] == 2
    assert summary["model_assembly_count"] == summary["section_vector_evaluation_count"]
    assert summary["linear_right_hand_side_solve_count"] == 14 * summary["model_assembly_count"]
    assert summary["model_assembly_count"] < 60000
    assert "incomplete_limit_reached" not in summary["rejection_reason_counts"]
