from __future__ import annotations

import copy
import csv
import json
import math
import subprocess
from pathlib import Path

import numpy as np
import pytest

from bridge.model_variant import load_effective_model
from bridge.topology_audit import (
    _protected_hashes,
    build_member_symmetry_maps,
    build_symmetry_groups,
    deletion_displacement_sensitivity,
    element_strain_energy,
    load_topology_audit_config,
    minimum_stiffness_loss,
    run_topology_candidate_audit,
)


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "data/task2_topology_audit.yaml"


@pytest.fixture(scope="module")
def audit_result():
    before = _protected_hashes(ROOT)
    result = run_topology_candidate_audit(ROOT)
    after = _protected_hashes(ROOT)
    return result, before, after


def test_fixed_topology_baseline_is_reproduced(audit_result) -> None:
    result = audit_result[0]
    fixed = result.screening_rules["fixed_baseline"]
    diagnostics = fixed["stiffness_diagnostics"]
    assert fixed["M_section_kg"] == pytest.approx(3500.872370657247, abs=1.0e-9)
    assert diagnostics["size"] == diagnostics["rank"] == 164
    assert diagnostics["zero_mode_count"] == 0
    assert diagnostics["minimum_singular_value"] == pytest.approx(23681.162417766827)


def test_all_94_active_members_are_classified_once(audit_result) -> None:
    result = audit_result[0]
    mandatory = {int(record["member_id"]) for record in result.mandatory_members}
    candidate = {
        member_id
        for group in result.candidate_groups
        if group.quick_gate_passed
        for member_id in group.member_ids
    }
    active = set(range(1, 98)) - {62, 68, 93}
    assert len(mandatory) == 62
    assert len(candidate) == 32
    assert not mandatory & candidate
    assert mandatory | candidate == active


def test_geometric_dedup_is_never_topology_weight_reduction(audit_result) -> None:
    result = audit_result[0]
    ids = {
        member_id for group in result.candidate_groups for member_id in group.member_ids
    } | {int(record["member_id"]) for record in result.mandatory_members}
    assert not ({62, 68, 93} & ids)
    assert result.screening_rules["inactive_geometric_dedup"] == [62, 68, 93]


def test_mandatory_structural_roles_are_retained(audit_result) -> None:
    mandatory = {int(record["member_id"]) for record in audit_result[0].mandatory_members}
    expected = (
        set(range(1, 17))
        | set(range(25, 41))
        | set(range(49, 59))
        | {59, 60, 61, 63, 64, 65, 66, 67, 69, 70, 71, 76, 81, 89, 90, 91, 92, 94, 95, 96}
    )
    assert expected <= mandatory


def test_symmetry_maps_are_bijective_involutions_without_family_crossing() -> None:
    model = load_effective_model(ROOT / "data/model.json", ROOT / "data/model_variants/m1.json")
    maps = build_member_symmetry_maps(model)
    active = {element["id"] for element in model["elements"]}
    for mapping in maps.values():
        assert set(mapping) == active
        assert set(mapping.values()) == active
        assert all(mapping[mapping[member_id]] == member_id for member_id in active)


def test_red_candidates_are_full_x_z_mirror_orbits(audit_result) -> None:
    red = [group for group in audit_result[0].candidate_groups if group.element_family == "FRAME3D"]
    assert len(red) == 4
    assert all(len(group.member_ids) == 4 for group in red)
    assert all(group.symmetry_basis == "full_x_z_mirror" for group in red)
    assert all(group.quick_gate_passed for group in red)


def test_red_crossing_alternatives_are_correctly_mutually_exclusive(audit_result) -> None:
    by_id = {group.topology_group_id: group for group in audit_result[0].candidate_groups}
    expected = {
        "RED_XZ_01": "RED_XZ_04",
        "RED_XZ_04": "RED_XZ_01",
        "RED_XZ_02": "RED_XZ_03",
        "RED_XZ_03": "RED_XZ_02",
    }
    assert {key: by_id[key].mutually_exclusive_with for key in expected} == expected


def test_blue_candidates_are_two_y180_alternatives_per_class(audit_result) -> None:
    blue = [group for group in audit_result[0].candidate_groups if group.element_family == "TRUSS3D"]
    assert len(blue) == 8
    classes = {}
    for group in blue:
        classes.setdefault(group.equivalence_class_id, []).append(group)
        assert len(group.member_ids) == 2
        assert group.symmetry_basis == "y_axis_180_rotation"
        assert group.topology_equivalent and group.mass_equivalent
        assert group.numerical_equivalence == "not_evaluated_in_T0"
        assert group.quick_gate_passed
    assert len(classes) == 4
    for alternatives in classes.values():
        assert len(alternatives) == 2
        first, second = sorted(alternatives, key=lambda group: group.topology_group_id)
        assert first.canonical_representative and not second.canonical_representative
        assert first.mirror_equivalent_group_id == second.topology_group_id
        assert second.mirror_equivalent_group_id == first.topology_group_id
        assert first.total_mass_kg == pytest.approx(second.total_mass_kg)


def test_no_single_axis_or_unsymmetric_candidate_is_generated(audit_result) -> None:
    groups = audit_result[0].candidate_groups
    assert all(len(group.member_ids) >= 2 for group in groups)
    assert {group.symmetry_basis for group in groups} == {
        "full_x_z_mirror", "y_axis_180_rotation"
    }
    config = load_topology_audit_config(CONFIG)
    assert config["symmetry"]["allow_x_only"] is False
    assert config["symmetry"]["allow_z_only"] is False
    assert config["symmetry"]["allow_unsymmetric_single_member"] is False


def test_quick_screening_does_not_mutate_m1() -> None:
    model = load_effective_model(ROOT / "data/model.json", ROOT / "data/model_variants/m1.json")
    snapshot = copy.deepcopy(model)
    build_symmetry_groups(model)
    assert model == snapshot


def test_all_twelve_groups_pass_graph_and_direction_quick_gates(audit_result) -> None:
    groups = audit_result[0].candidate_groups
    assert len(groups) == 12
    assert all(group.quick_gate_passed for group in groups)
    assert all(group.quick_gate_failures == () for group in groups)


def test_member_metrics_cover_mass_energy_paths_and_support_roles(audit_result) -> None:
    metrics = audit_result[0].member_metrics
    assert len(metrics) == 94
    assert sum(float(record["mass_kg"]) for record in metrics) == pytest.approx(
        3500.872370657247, rel=1.0e-12
    )
    assert all(record["alternative_endpoint_paths"] >= 1 for record in metrics)
    assert all(record["minimum_support_to_load_edge_connectivity"] >= 1 for record in metrics)
    assert any(record["compression_chord_lateral_support_role"] for record in metrics)
    for record in metrics:
        energies = record["strain_energy_by_case_J"]
        assert len(energies) == 12
        assert all(math.isfinite(value) and value >= 0.0 for value in energies.values())
        assert math.isfinite(record["minimum_singular_value_loss_sensitivity"])


def test_element_energy_formula_for_frame_and_truss_sized_matrices() -> None:
    for size in (6, 12):
        matrix = np.diag(np.arange(1.0, size + 1.0))
        displacement = np.linspace(0.1, 0.2, size)
        expected = 0.5 * float(displacement @ matrix @ displacement)
        assert element_strain_energy(matrix, displacement) == pytest.approx(expected)


def test_displacement_sensitivity_matches_finite_difference() -> None:
    stiffness = np.array([[10.0]])
    element = np.array([[2.0]])
    load = np.array([1.0])
    displacement = np.linalg.solve(stiffness, load)
    derivative = deletion_displacement_sensitivity(stiffness, element @ displacement)
    step = 1.0e-6
    perturbed = np.linalg.solve(stiffness - step * element, load)
    finite_difference = (perturbed - displacement) / step
    assert derivative == pytest.approx(finite_difference, rel=1.0e-6)


def test_minimum_stiffness_loss_matches_finite_difference() -> None:
    stiffness = np.diag([10.0, 20.0])
    element = np.diag([2.0, 1.0])
    mode = np.array([1.0, 0.0])
    loss = minimum_stiffness_loss(element, mode)
    step = 1.0e-6
    baseline = np.linalg.eigvalsh(stiffness)[0]
    perturbed = np.linalg.eigvalsh(stiffness - step * element)[0]
    assert loss == pytest.approx((baseline - perturbed) / step, rel=1.0e-8)


def test_fixed_flexibility_baselines_and_independent_limits_are_positive(audit_result) -> None:
    rules = audit_result[0].screening_rules
    flexibilities = rules["fixed_baseline"]["unit_load_flexibilities"]
    limits = rules["hard_gates_for_future_candidates"]["flexibility_limits"]
    assert len(flexibilities) == 11
    assert set(flexibilities) == set(limits)
    for name, baseline in flexibilities.items():
        assert baseline > 0.0
        assert limits[name]["maximum_candidate"] > 1.10 * baseline
        assert limits[name]["absolute_tolerance"] > 0.0
    assert rules["hard_gates_for_future_candidates"]["each_direction_is_independent"]


def test_singular_value_and_coupling_gates_are_frozen(audit_result) -> None:
    rules = audit_result[0].screening_rules
    fixed = rules["fixed_baseline"]
    gates = rules["hard_gates_for_future_candidates"]
    sigma = fixed["stiffness_diagnostics"]["minimum_singular_value"]
    assert gates["minimum_singular_value_floor"] == pytest.approx(0.9 * sigma)
    coupling = fixed["lateral_torsional_coupling_coefficient"]
    assert gates["lateral_torsional_coupling_limit"] == pytest.approx(max(coupling + 0.10, 0.10))
    assert gates["no_automatic_relaxation_to_20_percent"]


def test_audit_is_deterministic(audit_result) -> None:
    repeated = run_topology_candidate_audit(ROOT)
    original = audit_result[0]
    assert repeated.mandatory_members == original.mandatory_members
    assert repeated.candidate_groups == original.candidate_groups
    assert repeated.symmetry_groups == original.symmetry_groups
    assert repeated.screening_rules["fixed_baseline"] == original.screening_rules["fixed_baseline"]


def test_frozen_files_are_unchanged(audit_result) -> None:
    assert audit_result[1] == audit_result[2] == _protected_hashes(ROOT)
    completed = subprocess.run(
        [
            "git", "diff", "--exit-code", "HEAD", "--",
            "data/model.json", "data/model_variants/m1.json", "results/task1",
            "results/task2/section_search", "results/task2/joint_section_search",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_formal_outputs_match_audit_counts() -> None:
    output = ROOT / "results/task2/topology_audit"
    with (output / "mandatory_members.csv").open(encoding="utf-8") as stream:
        mandatory = list(csv.DictReader(stream))
    with (output / "topology_candidate_groups.csv").open(encoding="utf-8") as stream:
        candidates = list(csv.DictReader(stream))
    with (output / "member_topology_metrics.csv").open(encoding="utf-8") as stream:
        metrics = list(csv.DictReader(stream))
    rules = json.loads((output / "topology_screening_rules.json").read_text(encoding="utf-8"))
    assert len(mandatory) == rules["counts"]["mandatory_members"] == 62
    assert len(candidates) == rules["counts"]["candidate_groups"] == 12
    assert len(metrics) == rules["counts"]["active_members"] == 94


def test_t0_scope_prohibits_deletion_fea_and_modal_analysis() -> None:
    scope = load_topology_audit_config(CONFIG)["scope"]
    assert scope == {
        "audit_only": True,
        "delete_members": False,
        "run_deleted_topology_fea": False,
        "modal_analysis": False,
        "topology_optimization_enabled": False,
    }
