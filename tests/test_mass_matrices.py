from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from bridge import frame3d, truss3d
from bridge.properties import Material, Section

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "results/task3/batch_b/global_mass_matrix_reaudit.json"
MATERIAL = Material(E=206.0e9, nu=0.3, rho=7850.0, name="Q235")
SECTION = Section(A=0.002, Iy=3.0e-6, Iz=4.0e-6, J=7.0e-6)


def truss_matrices(p1, p2):
    return truss3d.element_matrices(np.asarray(p1, float), np.asarray(p2, float), MATERIAL, SECTION)


def test_truss_consistent_mass_matches_approved_formula():
    _, mass, _, length = truss_matrices([0, 0, 0], [3, 4, 0])
    identity = np.eye(3)
    expected = MATERIAL.rho * SECTION.A * length / 6.0 * np.block(
        [[2 * identity, identity], [identity, 2 * identity]])
    assert np.allclose(mass, expected, rtol=0.0, atol=1e-13)
    assert np.allclose(mass, mass.T)
    assert np.min(np.linalg.eigvalsh(mass)) > 0.0


@pytest.mark.parametrize("end", ([5, 0, 0], [0, 5, 0], [0, 0, 5], [3, 4, 0]))
def test_truss_orientation_does_not_change_mass_matrix(end):
    _, mass, _, length = truss_matrices([0, 0, 0], end)
    _, reference, _, _ = truss_matrices([0, 0, 0], [length, 0, 0])
    assert np.array_equal(mass, reference)


def test_truss_arbitrary_rigid_translation_recovers_physical_mass():
    _, mass, _, length = truss_matrices([1, -2, 3], [4, 2, 3])
    direction = np.array([0.2, -0.7, 1.1])
    rigid = np.r_[direction, direction]
    expected = MATERIAL.rho * SECTION.A * length * float(direction @ direction)
    assert float(rigid @ mass @ rigid) == pytest.approx(expected)


def test_truss_rotation_invariance_and_no_rotational_dofs():
    _, mass, _, _ = truss_matrices([0, 0, 0], [5, 0, 0])
    q, _ = np.linalg.qr(np.array([[1.0, 2.0, 3.0], [2.0, -1.0, 0.5], [0.5, 1.0, -1.0]]))
    transform = np.block([[q, np.zeros((3, 3))], [np.zeros((3, 3)), q]])
    assert mass.shape == (6, 6)
    assert np.allclose(transform.T @ mass @ transform, mass, atol=1e-12)


def test_truss_mass_change_does_not_change_stiffness():
    stiffness, _, direction, length = truss_matrices([0, 0, 0], [3, 4, 0])
    projection = np.outer(direction, direction)
    expected = MATERIAL.E * SECTION.A / length * np.block(
        [[projection, -projection], [-projection, projection]])
    assert np.array_equal(stiffness, expected)


def test_frame_local_mass_components_symmetry_and_rigid_translations():
    length = 5.0
    mass = frame3d.local_consistent_mass(length, MATERIAL, SECTION)
    physical = MATERIAL.rho * SECTION.A * length
    assert mass.shape == (12, 12) and np.allclose(mass, mass.T)
    for direction in range(3):
        rigid = np.zeros(12)
        rigid[direction] = rigid[direction + 6] = 1.0
        assert float(rigid @ mass @ rigid) == pytest.approx(physical)


def test_frame_torsional_rigid_rotation_recovers_rho_J_L():
    length = 5.0
    mass = frame3d.local_consistent_mass(length, MATERIAL, SECTION)
    rotation = np.zeros(12)
    rotation[3] = rotation[9] = 1.0
    assert float(rotation @ mass @ rotation) == pytest.approx(MATERIAL.rho * SECTION.J * length)


def test_frame_local_global_mass_and_stiffness_transform_consistently():
    p1, p2 = np.array([1.0, 2.0, -1.0]), np.array([4.0, 6.0, 2.0])
    global_k, global_m, local_k, transform, length = frame3d.element_matrices(
        p1, p2, MATERIAL, SECTION)
    local_m = frame3d.local_consistent_mass(length, MATERIAL, SECTION)
    assert np.allclose(global_m, transform.T @ local_m @ transform)
    assert np.allclose(global_k, transform.T @ local_k @ transform)
    assert np.allclose(global_m, global_m.T) and np.allclose(global_k, global_k.T)


def test_batch_b_global_mass_gates_and_no_modal_solution():
    audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    assert audit["status"] == "pass" and audit["modal_solution_performed"] is False
    assert audit["truss_interface_pass"] and audit["frame_interface_pass"]
    assert audit["negative_mass_direction_count"] == audit["zero_mass_dof_count"] == 0
    assert audit["Kff_difference_norm"] == 0.0


def test_directional_mass_partition_recovers_complete_physical_mass():
    audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    physical = 3313.8659282334884
    for direction in ("UX", "UY", "UZ"):
        parts = audit["directional_mass_decomposition"][direction]
        assert parts["full_directional_mass_kg"] == pytest.approx(physical, abs=1e-9)
        assert parts["decomposed_sum_kg"] == pytest.approx(
            parts["free_term_r_f_Mff_r_f_kg"]
            + parts["coupling_term_2_r_f_Mfc_r_c_kg"]
            + parts["constrained_term_r_c_Mcc_r_c_kg"],
            abs=1e-12,
        )
        assert parts["decomposition_error_kg"] == pytest.approx(0.0, abs=1e-9)
    assert "does not reduce physical member mass" in audit["constraint_mass_explanation"]
