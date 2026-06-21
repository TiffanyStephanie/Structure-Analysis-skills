from __future__ import annotations

import copy
import hashlib
import math
from pathlib import Path

import numpy as np
import pytest

from bridge.assembly import assemble_system
from bridge.design import (
    MemberLoadCase,
    euler_compression_properties,
    evaluate_member_design,
    frame_section_utilization,
    recover_frame_section_forces,
)
from bridge.design_groups import load_task1_design
from bridge.loads import frame_uniform_equivalent_local, structural_self_weight
from bridge.model_variant import load_effective_model
from bridge.properties import Material
from bridge.sections import CHSSection, load_chs_catalogue
from bridge.static import solve_static


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = PROJECT_ROOT / "data" / "model.json"
M1_PATH = PROJECT_ROOT / "data" / "model_variants" / "m1.json"
TASK1_PATH = PROJECT_ROOT / "data" / "task1_design.yaml"
MODEL_SHA256 = "3efcd21d7a5d7d81d88e397db6740e2b47cdf42200a072382aa6a6116c439a96"
MATERIAL = Material(E=2.06e11, nu=0.3, rho=7850.0, name="Q235")
FY = 235.0e6
SECTION = CHSSection.from_dimensions("CHS-test", 0.3, 0.012)


def _frame_model(length: float = 4.0) -> dict:
    return {
        "nodes": [
            {"id": 1, "xyz": [0.0, 0.0, 0.0]},
            {"id": 2, "xyz": [length, 0.0, 0.0]},
        ],
        "elements": [{"id": 1, "n1": 1, "n2": 2, "element_family": "FRAME3D"}],
        "supports": {},
    }


def _simple_beam_system(length: float = 4.0):
    model = _frame_model(length)
    model["supports"] = {
        "left": {
            "nodes": [1],
            "restrained_dofs": ["UX", "UY", "UZ", "RX", "RY"],
        },
        "right": {
            "nodes": [2],
            "restrained_dofs": ["UY", "UZ", "RX", "RY"],
        },
    }
    return assemble_system(model, MATERIAL, SECTION.kernel_section())


def test_euler_compression_matches_analytic_formula() -> None:
    values = euler_compression_properties(
        SECTION, E_Pa=MATERIAL.E, fy_Pa=FY, length_m=5.0, K=1.0
    )
    expected = math.pi**2 * MATERIAL.E * SECTION.Imin_m4 / 5.0**2
    assert values["Ncr_N"] == pytest.approx(expected, rel=1.0e-14)
    assert values["resistance_N"] == min(SECTION.A_m2 * FY, expected)


def test_euler_force_varies_with_inverse_k_squared() -> None:
    values = {
        K: euler_compression_properties(
            SECTION, E_Pa=MATERIAL.E, fy_Pa=FY, length_m=5.0, K=K
        )
        for K in (0.8, 1.0, 1.2)
    }
    assert values[0.8]["Ncr_N"] / values[1.0]["Ncr_N"] == pytest.approx(1.0 / 0.8**2)
    assert values[1.2]["Ncr_N"] / values[1.0]["Ncr_N"] == pytest.approx(1.0 / 1.2**2)


def test_axial_tension_strength_matches_analytic_utilization() -> None:
    resistance = 0.7 * SECTION.A_m2 * FY
    axial = frame_section_utilization(
        N_N=100_000.0,
        My_Nm=0.0,
        Mz_Nm=0.0,
        section=SECTION,
        fy_Pa=FY,
        compression_resistance_N=resistance,
    )
    assert axial["strength_utilization"] == pytest.approx(100_000.0 / (SECTION.A_m2 * FY))


def test_frame_uniaxial_bending_matches_analytic_utilization() -> None:
    resistance = 0.7 * SECTION.A_m2 * FY
    uniaxial = frame_section_utilization(
        N_N=0.0,
        My_Nm=20_000.0,
        Mz_Nm=0.0,
        section=SECTION,
        fy_Pa=FY,
        compression_resistance_N=resistance,
    )
    assert uniaxial["strength_utilization"] == pytest.approx(
        20_000.0 / (SECTION.Wy_m3 * FY)
    )


def test_frame_biaxial_compression_interaction_is_additive() -> None:
    resistance = 0.7 * SECTION.A_m2 * FY
    biaxial = frame_section_utilization(
        N_N=-100_000.0,
        My_Nm=20_000.0,
        Mz_Nm=30_000.0,
        section=SECTION,
        fy_Pa=FY,
        compression_resistance_N=resistance,
    )
    expected = (
        100_000.0 / resistance
        + 20_000.0 / (SECTION.Wy_m3 * FY)
        + 30_000.0 / (SECTION.Wz_m3 * FY)
    )
    assert biaxial["stability_utilization"] == pytest.approx(expected)


def test_frame_axial_sign_is_positive_in_tension_and_negative_in_compression() -> None:
    system = assemble_system(_frame_model(), MATERIAL, SECTION.kernel_section())
    state = system.elements[1]
    tension_u = np.zeros(12)
    tension_u[6] = 0.001
    compression_u = -tension_u
    tension = recover_frame_section_forces(state, tension_u)
    compression = recover_frame_section_forces(state, compression_u)
    assert all(sample["N_N"] > 0.0 for sample in tension)
    assert all(sample["N_N"] < 0.0 for sample in compression)


def test_simple_beam_uniform_load_recovers_midspan_moment_and_support_shear() -> None:
    length, q = 4.0, 10_000.0
    system = _simple_beam_system(length)
    state = system.elements[1]
    local_line = np.array([0.0, 0.0, q])
    local_fixed = frame_uniform_equivalent_local(length, local_line)
    loads = np.zeros(system.dof_map.ndof)
    loads[list(state.dofs)] += state.transform.T @ local_fixed
    result = solve_static(system, loads)
    samples = recover_frame_section_forces(
        state,
        result.displacements[list(state.dofs)],
        local_line_load=local_line,
        local_equivalent_load=local_fixed,
    )
    by_station = {sample["x_over_L"]: sample for sample in samples}
    expected_moment = q * length**2 / 8.0
    expected_shear = q * length / 2.0
    assert by_station[0.0]["My_Nm"] == pytest.approx(0.0, abs=1.0e-8)
    assert by_station[1.0]["My_Nm"] == pytest.approx(0.0, abs=1.0e-8)
    assert by_station[0.5]["My_Nm"] == pytest.approx(expected_moment, rel=1.0e-12)
    assert abs(by_station[0.0]["Vz_N"]) == pytest.approx(expected_shear, rel=1.0e-12)
    assert max(samples, key=lambda item: abs(item["My_Nm"]))["x_over_L"] == 0.5


def test_frame_fixed_end_and_displacement_forces_superpose() -> None:
    system = assemble_system(_frame_model(), MATERIAL, SECTION.kernel_section())
    state = system.elements[1]
    displacement = np.linspace(-1.0e-4, 2.0e-4, 12)
    line = np.array([100.0, -200.0, 300.0])
    fixed = frame_uniform_equivalent_local(state.length, line)
    combined = recover_frame_section_forces(
        state,
        displacement,
        local_line_load=line,
        local_equivalent_load=fixed,
    )
    displacement_only = recover_frame_section_forces(state, displacement)
    load_only = recover_frame_section_forces(
        state,
        np.zeros(12),
        local_line_load=line,
        local_equivalent_load=fixed,
    )
    common = set(sample["x_over_L"] for sample in displacement_only) & set(
        sample["x_over_L"] for sample in load_only
    )
    for station in common:
        c = next(sample for sample in combined if sample["x_over_L"] == station)
        d = next(sample for sample in displacement_only if sample["x_over_L"] == station)
        q = next(sample for sample in load_only if sample["x_over_L"] == station)
        for key in ("N_N", "Vy_N", "Vz_N", "T_Nm", "My_Nm", "Mz_Nm"):
            assert c[key] == pytest.approx(d[key] + q[key], rel=1.0e-12, abs=1.0e-8)


def _m1_design_result():
    model = load_effective_model(MODEL_PATH, M1_PATH)
    config = load_task1_design(TASK1_PATH)
    section = load_chs_catalogue(PROJECT_ROOT / "data" / "chs_candidates.csv")[-1]
    group_sections = {group_id: section for group_id in config["design_groups"]}
    element_sections = {
        element_id: group_sections[group_id].kernel_section()
        for group_id, ids in config["design_groups"].items()
        for element_id in ids
    }
    system = assemble_system(model, MATERIAL, element_sections)
    weight = structural_self_weight(system)
    loads = weight.global_vector.copy()
    for node_id in config["design_basis"]["load_nodes"]:
        loads[system.dof_map.node_dofs[node_id]["UY"]] += -60_000.0
    static = solve_static(system, loads)
    case = MemberLoadCase(
        case_id="batch_c_explicit_sections",
        frame_local_line_loads=weight.frame_local_line_loads,
        frame_local_equivalent_loads=weight.frame_local_equivalent_vectors,
    )
    design = evaluate_member_design(system, static.displacements, config, group_sections, case)
    return model, config, design


@pytest.fixture(scope="module")
def m1_result():
    return _m1_design_result()


def test_m1_produces_94_member_design_records(m1_result) -> None:
    assert hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest() == MODEL_SHA256
    model, _, result = m1_result
    snapshot = copy.deepcopy(model)
    assert len(result.members) == 94
    assert model == snapshot


def test_every_task1_group_has_a_controlling_member(m1_result) -> None:
    _, config, result = m1_result
    assert len(result.group_controls) == 26
    assert set(result.group_controls) == set(config["design_groups"])


def test_member_checks_do_not_modify_m1_topology_or_authoritative_model(m1_result) -> None:
    model, _, _ = m1_result
    assert hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest() == MODEL_SHA256
    assert len(model["elements"]) == 94
    assert {element["id"] for element in model["elements"]} == set(range(1, 98)) - {
        62,
        68,
        93,
    }


def test_truss_records_are_axial_only_and_tension_does_not_use_euler(m1_result) -> None:
    _, _, result = m1_result
    trusses = [record for record in result.members if record["element_family"] == "TRUSS3D"]
    assert len(trusses) == 20
    for record in trusses:
        assert record["My_abs_max_Nm"] is None
        assert record["Mz_abs_max_Nm"] is None
        assert record["bending_design_status"] == "not_applicable"
        assert record["torsion_design_status"] == "not_applicable"
        assert record["end1_axial_force_N"] + record["end2_axial_force_N"] == pytest.approx(0.0)
        if record["axial_state"] == "tension":
            assert record["Ncr_N"] is None
            assert record["stability_utilization"] is None
            assert record["governing_limit_state"] == "tension_strength"


def test_compression_uses_minimum_of_yield_and_euler_resistance() -> None:
    props = euler_compression_properties(
        SECTION, E_Pa=MATERIAL.E, fy_Pa=FY, length_m=100.0, K=1.0
    )
    assert props["Ncr_N"] < props["Afy_N"]
    assert props["resistance_N"] == props["Ncr_N"]
