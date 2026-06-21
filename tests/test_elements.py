from __future__ import annotations

import numpy as np
import pytest

from bridge.assembly import assemble_system
from bridge.frame3d import element_matrices as frame_matrices
from bridge.properties import Material, Section
from bridge.static import solve_static
from bridge.truss3d import element_matrices as truss_matrices

MATERIAL = Material(E=210.0e9, nu=0.3, rho=7850.0, name="test-steel")
SECTION = Section(A=0.012, Iy=8.0e-5, Iz=8.0e-5, J=1.6e-4, name="test-CHS")


def _cantilever_model(length: float) -> dict:
    return {
        "nodes": [{"id": 1, "xyz": [0.0, 0.0, 0.0]}, {"id": 2, "xyz": [length, 0.0, 0.0]}],
        "elements": [{"id": 1, "n1": 1, "n2": 2, "element_family": "FRAME3D"}],
        "supports": {
            "fixed": {
                "nodes": [1],
                "restrained_dofs": ["UX", "UY", "UZ", "RX", "RY", "RZ"],
            }
        },
    }


def test_truss_axial_bar_matches_pl_over_ea() -> None:
    length, force = 2.4, 125_000.0
    model = {
        "nodes": [{"id": 1, "xyz": [0.0, 0.0, 0.0]}, {"id": 2, "xyz": [length, 0.0, 0.0]}],
        "elements": [{"id": 1, "n1": 1, "n2": 2, "element_family": "TRUSS3D"}],
        "supports": {
            "fixed": {"nodes": [1], "restrained_dofs": ["UX", "UY", "UZ"]},
            "guide": {"nodes": [2], "restrained_dofs": ["UY", "UZ"]},
        },
    }
    system = assemble_system(model, MATERIAL, SECTION)
    loads = np.zeros(system.dof_map.ndof)
    loads[system.dof_map.node_dofs[2]["UX"]] = force
    result = solve_static(system, loads)
    expected = force * length / (MATERIAL.E * SECTION.A)
    actual = result.displacements[system.dof_map.node_dofs[2]["UX"]]
    assert actual == pytest.approx(expected, rel=1.0e-10)
    assert result.truss_forces[0]["axial_force_N"] == pytest.approx(force, rel=1.0e-10)


def test_cantilever_tip_force_matches_pl3_over_3ei() -> None:
    length, force = 3.2, -45_000.0
    system = assemble_system(_cantilever_model(length), MATERIAL, SECTION)
    loads = np.zeros(system.dof_map.ndof)
    loads[system.dof_map.node_dofs[2]["UY"]] = force
    result = solve_static(system, loads)
    expected = force * length**3 / (3.0 * MATERIAL.E * SECTION.Iy)
    actual = result.displacements[system.dof_map.node_dofs[2]["UY"]]
    assert actual == pytest.approx(expected, rel=1.0e-9)


def test_cantilever_tip_moment_matches_rotation_and_root_moment() -> None:
    length, applied_moment = 2.7, 80_000.0
    system = assemble_system(_cantilever_model(length), MATERIAL, SECTION)
    loads = np.zeros(system.dof_map.ndof)
    loads[system.dof_map.node_dofs[2]["RZ"]] = applied_moment
    result = solve_static(system, loads)
    expected_rotation = applied_moment * length / (MATERIAL.E * SECTION.Iy)
    actual_rotation = result.displacements[system.dof_map.node_dofs[2]["RZ"]]
    assert actual_rotation == pytest.approx(expected_rotation, rel=1.0e-9)
    assert abs(result.frame_forces[0]["end1_My_SI"]) == pytest.approx(
        applied_moment, rel=1.0e-9
    )


def test_element_energy_is_invariant_under_rigid_coordinate_rotation() -> None:
    angle = 0.63
    rotation = np.array(
        [
            [np.cos(angle), -np.sin(angle), 0.0],
            [np.sin(angle), np.cos(angle), 0.0],
            [0.0, 0.0, 1.0],
        ]
    )
    p1 = np.array([0.3, -0.4, 0.8])
    p2 = np.array([2.2, 1.1, 1.7])
    frame_u = np.linspace(-0.003, 0.004, 12)
    frame_u_rotated = frame_u.copy()
    for start in (0, 3, 6, 9):
        frame_u_rotated[start : start + 3] = rotation @ frame_u[start : start + 3]
    frame_k, frame_m, *_ = frame_matrices(p1, p2, MATERIAL, SECTION)
    rotated_frame_k, rotated_frame_m, *_ = frame_matrices(
        rotation @ p1, rotation @ p2, MATERIAL, SECTION
    )
    assert frame_u @ frame_k @ frame_u == pytest.approx(
        frame_u_rotated @ rotated_frame_k @ frame_u_rotated, rel=1.0e-10
    )
    assert frame_u @ frame_m @ frame_u == pytest.approx(
        frame_u_rotated @ rotated_frame_m @ frame_u_rotated, rel=1.0e-10
    )

    truss_u = frame_u[:6]
    truss_u_rotated = np.concatenate((rotation @ truss_u[:3], rotation @ truss_u[3:]))
    truss_k, truss_m, *_ = truss_matrices(p1, p2, MATERIAL, SECTION)
    rotated_truss_k, rotated_truss_m, *_ = truss_matrices(
        rotation @ p1, rotation @ p2, MATERIAL, SECTION
    )
    assert truss_u @ truss_k @ truss_u == pytest.approx(
        truss_u_rotated @ rotated_truss_k @ truss_u_rotated, rel=1.0e-10
    )
    assert truss_u @ truss_m @ truss_u == pytest.approx(
        truss_u_rotated @ rotated_truss_m @ truss_u_rotated, rel=1.0e-10
    )
