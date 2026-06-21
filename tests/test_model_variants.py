from __future__ import annotations

import copy
from collections import Counter
from pathlib import Path

import pytest
import numpy as np

from bridge.assembly import assemble_system
from bridge.config import load_project_inputs
from bridge.model_variant import (
    ModelVariantError,
    active_geometry_issues,
    apply_variant,
    find_collinear_overlaps,
    load_effective_model,
    load_variant,
)
from bridge.properties import Material, Section

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = PROJECT_ROOT / "data" / "model.json"
VARIANT_DIR = PROJECT_ROOT / "data" / "model_variants"
MATERIAL = Material(E=2.06e11, nu=0.3, rho=7850.0)
SECTION = Section(A=0.0289, Iy=0.000766, Iz=0.000766, J=0.001532)


def test_m1_overlay_is_reproducible_and_does_not_mutate_base_model() -> None:
    inputs = load_project_inputs(MODEL_PATH, PROJECT_ROOT / "data" / "analysis_config.yaml")
    original = copy.deepcopy(inputs.model)
    first = load_effective_model(MODEL_PATH, VARIANT_DIR / "m1.json")
    second = load_effective_model(MODEL_PATH, VARIANT_DIR / "m1.json")
    assert inputs.model == original
    assert first == second
    assert first["nodes"] == original["nodes"]
    assert first["supports"] == original["supports"]
    assert first["load_nodes"] == original["load_nodes"]


def test_m1_exact_active_ids_families_and_no_collinear_overlap() -> None:
    model = load_effective_model(MODEL_PATH, VARIANT_DIR / "m1.json")
    ids = {element["id"] for element in model["elements"]}
    assert ids == set(range(1, 98)) - {62, 68, 93}
    assert len(model["elements"]) == 94
    assert Counter(element["element_family"] for element in model["elements"]) == {
        "FRAME3D": 74,
        "TRUSS3D": 20,
    }
    assert find_collinear_overlaps(model) == []
    approved = [
        (17, 21),
        (18, 22),
        (19, 23),
        (20, 24),
        (41, 45),
        (42, 46),
        (43, 47),
        (44, 48),
        (71, 96),
        (72, 77),
        (73, 78),
        (74, 79),
        (75, 80),
        (76, 81),
        (82, 97),
        (83, 86),
        (84, 87),
        (85, 88),
    ]
    assert active_geometry_issues(model) == {
        "duplicate_node_pairs": [],
        "zero_length_element_ids": [],
        "isolated_node_ids": [],
        "collinear_overlaps": [],
        "intentional_unconnected_crossings": approved,
        "unapproved_intersections_without_node": [],
        "missing_approved_crossings": [],
    }


def test_m1_inactive_members_record_exact_subdivision_replacements() -> None:
    model = load_effective_model(MODEL_PATH, VARIANT_DIR / "m1.json")
    assert model["variant"]["inactive_element_ids"] == [62, 68, 93]
    assert model["variant"]["inactive_elements"] == [
        {
            "element_id": 62,
            "topology_status": "replaced_by_subdivided_members",
            "replacement_members": [89, 91],
        },
        {
            "element_id": 68,
            "topology_status": "replaced_by_subdivided_members",
            "replacement_members": [90, 92],
        },
        {
            "element_id": 93,
            "topology_status": "replaced_by_subdivided_members",
            "replacement_members": [94, 95],
        },
    ]
    assert len(model["variant"]["intentional_unconnected_crossings"]) == 18


def test_m1_nodes_25_26_27_have_six_active_dofs_and_no_zero_rows() -> None:
    model = load_effective_model(MODEL_PATH, VARIANT_DIR / "m1.json")
    system = assemble_system(model, MATERIAL, SECTION)
    assert system.dof_map.ndof == 174
    assert Counter(state.element["element_family"] for state in system.elements.values()) == {
        "FRAME3D": 74,
        "TRUSS3D": 20,
    }
    assert np.allclose(system.K, system.K.T, rtol=1.0e-12, atol=1.0e-8)
    assert np.allclose(system.M, system.M.T, rtol=1.0e-12, atol=1.0e-10)
    for node_id in (25, 26, 27):
        assert set(system.dof_map.node_dofs[node_id]) == {
            "UX",
            "UY",
            "UZ",
            "RX",
            "RY",
            "RZ",
        }
        for index in system.dof_map.node_dofs[node_id].values():
            assert abs(system.K[index]).sum() > 0.0


def test_variant_rejects_base_hash_mismatch() -> None:
    inputs = load_project_inputs(MODEL_PATH, PROJECT_ROOT / "data" / "analysis_config.yaml")
    variant = load_variant(VARIANT_DIR / "m1.json")
    variant["base_model_sha256"] = "0" * 64
    with pytest.raises(ModelVariantError, match="SHA-256 mismatch"):
        apply_variant(inputs.model, variant, base_model_path=MODEL_PATH)
