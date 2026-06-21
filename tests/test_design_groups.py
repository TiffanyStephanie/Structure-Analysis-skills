from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from bridge.design_groups import (
    DesignGroupError,
    audit_design_groups,
    design_group_audit_records,
    load_task1_design,
)
from bridge.model_variant import load_effective_model


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = PROJECT_ROOT / "data" / "model.json"
M1_PATH = PROJECT_ROOT / "data" / "model_variants" / "m1.json"
TASK1_PATH = PROJECT_ROOT / "data" / "task1_design.yaml"


EXPECTED_GROUPS = {
    "frame_central_vertical_subdivided": [94, 95],
    "frame_end_diaphragm_short": [49, 50, 53, 54],
    "frame_end_diaphragm_long": [51, 52, 55, 56],
    "frame_lower_chord_end": [1, 6, 25, 30],
    "frame_lower_chord_midspan": [3, 4, 27, 28],
    "frame_lower_chord_transition": [2, 5, 26, 29],
    "frame_lower_transverse_central_subdivided": [89, 91],
    "frame_lower_transverse_end": [59, 65],
    "frame_lower_transverse_inner": [61, 63],
    "frame_lower_transverse_transition": [60, 64],
    "frame_upper_chord_midspan": [8, 9, 32, 33],
    "frame_upper_chord_transition": [7, 10, 31, 34],
    "frame_upper_transverse_central_subdivided": [90, 92],
    "frame_upper_transverse_inner": [67, 69],
    "frame_upper_transverse_outer": [66, 70],
    "frame_vertical_end": [11, 15, 35, 39],
    "frame_vertical_midspan": [13, 37],
    "frame_vertical_transition": [12, 14, 36, 38],
    "frame_web_diagonal_end": [16, 40, 57, 58],
    "frame_web_diagonal_midspan": [18, 19, 22, 23, 42, 43, 46, 47],
    "frame_web_diagonal_transition": [17, 20, 21, 24, 41, 44, 45, 48],
    "truss_lower_plan_bracing_end": [71, 76, 81, 96],
    "truss_lower_plan_bracing_midspan": [73, 74, 78, 79],
    "truss_lower_plan_bracing_transition": [72, 75, 77, 80],
    "truss_upper_plan_bracing_midspan": [83, 84, 86, 87],
    "truss_upper_plan_bracing_transition": [82, 85, 88, 97],
}


def _load() -> tuple[dict, dict]:
    return (
        load_effective_model(MODEL_PATH, M1_PATH),
        load_task1_design(TASK1_PATH),
    )


def test_task1_design_groups_are_frozen_to_approved_mapping() -> None:
    _, config = _load()
    assert config["design_groups"] == EXPECTED_GROUPS
    assert len(config["design_groups"]) == 26


def test_task1_groups_cover_each_active_m1_element_exactly_once() -> None:
    model, config = _load()
    flattened = [
        element_id
        for member_ids in config["design_groups"].values()
        for element_id in member_ids
    ]
    assert len(flattened) == 94
    assert Counter(flattened).most_common(1)[0][1] == 1
    assert set(flattened) == {element["id"] for element in model["elements"]}
    assert not ({62, 68, 93} & set(flattened))


def test_task1_group_audit_checks_family_symmetry_and_no_singletons() -> None:
    model, config = _load()
    report = audit_design_groups(model, config)
    assert report["status"] == "passed"
    assert report["design_group_count"] == 26
    assert report["active_element_count"] == 94
    assert report["family_counts"] == {"FRAME3D": 74, "TRUSS3D": 20}
    assert report["singleton_groups"] == []
    assert report["mirror_mismatches"] == {"X": [], "Z": []}
    assert set(report["family_by_group"].values()) == {"FRAME3D", "TRUSS3D"}
    assert all(
        maximum - minimum <= 1.0e-9
        for minimum, maximum in report["group_length_ranges_m"].values()
    )


def test_task1_group_audit_records_have_required_fields_and_diaphragm_lengths() -> None:
    model, config = _load()
    records = design_group_audit_records(model, config)
    assert len(records) == 26
    assert set(records[0]) == {
        "group_id",
        "structural_role",
        "element_family",
        "element_ids",
        "member_count",
        "minimum_length_m",
        "maximum_length_m",
        "symmetry_basis",
    }
    by_group = {record["group_id"]: record for record in records}
    assert by_group["frame_end_diaphragm_short"]["member_count"] == 4
    assert by_group["frame_end_diaphragm_short"]["minimum_length_m"] == pytest.approx(
        3.605551275463989
    )
    assert by_group["frame_end_diaphragm_long"]["member_count"] == 4
    assert by_group["frame_end_diaphragm_long"]["minimum_length_m"] == pytest.approx(
        5.385164807134504
    )


def test_task1_group_audit_rejects_duplicate_assignment() -> None:
    model, config = _load()
    config["design_groups"]["frame_lower_chord_end"].append(2)
    with pytest.raises(DesignGroupError, match="duplicates"):
        audit_design_groups(model, config)


def test_task1_group_audit_rejects_broken_mirror_binding() -> None:
    model, config = _load()
    config["design_groups"]["frame_lower_chord_end"].remove(25)
    config["design_groups"]["frame_lower_chord_transition"].append(25)
    with pytest.raises(DesignGroupError, match="Mirror group mismatches"):
        audit_design_groups(model, config)
