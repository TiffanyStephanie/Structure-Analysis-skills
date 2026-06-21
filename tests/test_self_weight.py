from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from bridge.assembly import assemble_system
from bridge.loads import frame_uniform_equivalent_local, structural_self_weight
from bridge.model_variant import load_effective_model
from bridge.properties import Material, Section


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MATERIAL = Material(E=2.06e11, nu=0.3, rho=7850.0, name="Q235")
SECTION_A = Section(A=0.01, Iy=5.0e-5, Iz=5.0e-5, J=1.0e-4, name="A")
SECTION_B = Section(A=0.02, Iy=1.0e-4, Iz=1.0e-4, J=2.0e-4, name="B")
G = 9.80665


def _mixed_model() -> dict:
    return {
        "nodes": [
            {"id": 1, "xyz": [0.0, 0.0, 0.0]},
            {"id": 2, "xyz": [4.0, 0.0, 0.0]},
            {"id": 3, "xyz": [4.0, 3.0, 0.0]},
        ],
        "elements": [
            {"id": 1, "n1": 1, "n2": 2, "element_family": "FRAME3D"},
            {"id": 2, "n1": 2, "n2": 3, "element_family": "TRUSS3D"},
        ],
        "supports": {},
    }


def test_assembly_accepts_exact_per_element_section_mapping() -> None:
    system = assemble_system(_mixed_model(), MATERIAL, {1: SECTION_A, 2: SECTION_B})
    assert system.elements[1].section is SECTION_A
    assert system.elements[2].section is SECTION_B
    assert system.elements[1].section.A != system.elements[2].section.A


def test_assembly_rejects_incomplete_section_mapping() -> None:
    with pytest.raises(ValueError, match=r"missing=\[2\]"):
        assemble_system(_mixed_model(), MATERIAL, {1: SECTION_A})


def test_frame_uniform_load_is_consistent_and_contains_end_moments() -> None:
    length = 4.0
    qy = -12.0
    local = frame_uniform_equivalent_local(length, np.array([0.0, qy, 0.0]))
    assert local[1] == pytest.approx(qy * length / 2.0)
    assert local[7] == pytest.approx(qy * length / 2.0)
    assert local[5] == pytest.approx(qy * length**2 / 12.0)
    assert local[11] == pytest.approx(-qy * length**2 / 12.0)
    assert local[[1, 7]].sum() == pytest.approx(qy * length)


def test_truss_self_weight_is_split_equally_between_end_translations() -> None:
    model = {
        "nodes": [
            {"id": 1, "xyz": [0.0, 0.0, 0.0]},
            {"id": 2, "xyz": [3.0, 4.0, 0.0]},
        ],
        "elements": [{"id": 1, "n1": 1, "n2": 2, "element_family": "TRUSS3D"}],
        "supports": {},
    }
    system = assemble_system(model, MATERIAL, SECTION_A)
    self_weight = structural_self_weight(system)
    expected_half = -MATERIAL.rho * SECTION_A.A * 5.0 * G / 2.0
    element_vector = self_weight.element_global_vectors[1]
    assert element_vector[[1, 4]] == pytest.approx([expected_half, expected_half])
    assert np.count_nonzero(element_vector[[0, 2, 3, 5]]) == 0


def test_m1_self_weight_force_mass_moment_and_repeatability() -> None:
    model = load_effective_model(
        PROJECT_ROOT / "data" / "model.json",
        PROJECT_ROOT / "data" / "model_variants" / "m1.json",
    )
    sections = {
        element["id"]: SECTION_A if element["id"] % 2 else SECTION_B
        for element in model["elements"]
    }
    system = assemble_system(model, MATERIAL, sections)
    first = structural_self_weight(system)
    second = structural_self_weight(system)
    expected_mass = sum(
        state.section.A * MATERIAL.rho * state.length for state in system.elements.values()
    )
    assert first.total_mass_kg == pytest.approx(expected_mass, rel=1.0e-12)
    assert first.expected_force_vector_N == pytest.approx([0.0, -expected_mass * G, 0.0])
    assert first.global_vector == pytest.approx(second.global_vector, rel=0.0, abs=0.0)
    assert len(first.element_global_vectors) == 94
    assert len(first.frame_local_equivalent_vectors) == 74
