"""Geometry, topology, boundary-condition, and member-group audit utilities."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from typing import Any


EXPECTED_NODE_COUNT = 29
EXPECTED_ELEMENT_COUNT = 97
EXPECTED_FAMILY_COUNTS = {"FRAME3D": 58, "TRUSS3D": 39}
EXPECTED_ENVELOPE_M = {"span_X": 24.0, "height_Y": 4.0, "width_Z": 6.0}
EXPECTED_AXES = {"X": "longitudinal", "Y": "vertical", "Z": "transverse"}
EXPECTED_MODEL_AXES = {
    "X": "桥梁纵向，跨度方向",
    "Y": "竖向，正方向向上",
    "Z": "桥梁横向，宽度方向",
}
EXPECTED_LOAD_NODES = [2, 3, 4, 5, 6, 14, 15, 16, 17, 18]
EXPECTED_SUPPORTS = {
    "left_pins": {
        "nodes": [1, 13],
        "restrained_dofs": ["UX", "UY", "UZ"],
        "free_dofs": ["RX", "RY", "RZ"],
    },
    "right_rollers": {
        "nodes": [7, 19],
        "restrained_dofs": ["UY", "UZ"],
        "free_dofs": ["UX", "RX", "RY", "RZ"],
    },
}
EXPECTED_TOTAL_LENGTH_M = 505.32200033880133
EXPECTED_GROUP_COUNTS = {
    "red_lower_chord": 12,
    "red_upper_chord": 8,
    "red_vertical": 10,
    "red_web_diagonal": 20,
    "red_end_diaphragm": 8,
    "blue_lower_transverse": 7,
    "blue_upper_transverse": 5,
    "blue_lower_plan_bracing": 12,
    "blue_upper_plan_bracing": 8,
    "blue_central_transverse": 4,
    "blue_central_vertical": 3,
}

RED_END_DIAPHRAGM_IDS = frozenset(range(49, 57))
BLUE_CENTRAL_TRANSVERSE_IDS = frozenset(range(89, 93))
BLUE_CENTRAL_VERTICAL_IDS = frozenset(range(93, 96))
TOLERANCE = 1.0e-12


class ModelAuditError(ValueError):
    """Raised when one or more authoritative model invariants fail."""


@dataclass(frozen=True)
class AuditResult:
    """Successful model audit report and one grouping record per element."""

    report: dict[str, Any]
    member_records: tuple[dict[str, Any], ...]


def _check(
    checks: dict[str, dict[str, Any]],
    failures: list[str],
    name: str,
    passed: bool,
    **details: Any,
) -> None:
    checks[name] = {"passed": passed, **details}
    if not passed:
        failures.append(f"{name}: {details}")


def _design_group(element: dict[str, Any], p1: tuple[float, ...], p2: tuple[float, ...]) -> str:
    element_id = element["id"]
    family = element["element_family"]
    dx, dy, dz = (p2[index] - p1[index] for index in range(3))
    adx, ady, adz = abs(dx), abs(dy), abs(dz)
    mean_y = (p1[1] + p2[1]) / 2.0

    if family == "FRAME3D":
        if element_id in RED_END_DIAPHRAGM_IDS:
            return "red_end_diaphragm"
        if adz > TOLERANCE:
            raise ModelAuditError(f"Unclassified FRAME3D element {element_id}: dz={dz}")
        if adx > TOLERANCE and ady <= TOLERANCE:
            return "red_lower_chord" if math.isclose(mean_y, 0.0) else "red_upper_chord"
        if adx <= TOLERANCE and ady > TOLERANCE:
            return "red_vertical"
        if adx > TOLERANCE and ady > TOLERANCE:
            return "red_web_diagonal"

    if family == "TRUSS3D":
        if element_id in BLUE_CENTRAL_TRANSVERSE_IDS:
            return "blue_central_transverse"
        if element_id in BLUE_CENTRAL_VERTICAL_IDS:
            return "blue_central_vertical"
        if adx <= TOLERANCE and ady <= TOLERANCE and adz > TOLERANCE:
            return (
                "blue_lower_transverse"
                if math.isclose(mean_y, 0.0)
                else "blue_upper_transverse"
            )
        if adx > TOLERANCE and ady <= TOLERANCE and adz > TOLERANCE:
            return (
                "blue_lower_plan_bracing"
                if math.isclose(mean_y, 0.0)
                else "blue_upper_plan_bracing"
            )

    raise ModelAuditError(
        f"Unclassified element {element_id}: family={family}, delta=({dx}, {dy}, {dz})"
    )


def _coordinate_key(point: tuple[float, ...]) -> tuple[float, ...]:
    return tuple(round(value, 12) for value in point)


def audit_model(model: dict[str, Any], analysis: dict[str, Any]) -> AuditResult:
    """Validate all phase-1 invariants and assign every member to one design group."""

    checks: dict[str, dict[str, Any]] = {}
    failures: list[str] = []
    nodes = model.get("nodes", [])
    elements = model.get("elements", [])

    node_ids = [node.get("id") for node in nodes]
    duplicate_node_ids = sorted(
        node_id for node_id, count in Counter(node_ids).items() if count > 1
    )
    _check(
        checks,
        failures,
        "node_count",
        len(nodes) == EXPECTED_NODE_COUNT,
        expected=EXPECTED_NODE_COUNT,
        actual=len(nodes),
    )
    _check(
        checks,
        failures,
        "unique_node_ids",
        not duplicate_node_ids and len(set(node_ids)) == EXPECTED_NODE_COUNT,
        duplicates=duplicate_node_ids,
    )
    if duplicate_node_ids:
        raise ModelAuditError("Model audit failed: " + "; ".join(failures))

    coordinates = {node["id"]: tuple(float(value) for value in node["xyz"]) for node in nodes}
    element_ids = [element.get("id") for element in elements]
    duplicate_element_ids = sorted(
        element_id for element_id, count in Counter(element_ids).items() if count > 1
    )
    _check(
        checks,
        failures,
        "element_count",
        len(elements) == EXPECTED_ELEMENT_COUNT,
        expected=EXPECTED_ELEMENT_COUNT,
        actual=len(elements),
    )
    _check(
        checks,
        failures,
        "unique_element_ids",
        not duplicate_element_ids and len(set(element_ids)) == EXPECTED_ELEMENT_COUNT,
        duplicates=duplicate_element_ids,
    )

    invalid_references: list[dict[str, Any]] = []
    duplicate_pairs: list[dict[str, Any]] = []
    zero_length_ids: list[int] = []
    pair_owner: dict[tuple[int, int], int] = {}
    lengths: dict[int, float] = {}
    deltas: dict[int, tuple[float, float, float]] = {}
    for element in elements:
        element_id = element["id"]
        n1, n2 = element["n1"], element["n2"]
        missing = [node_id for node_id in (n1, n2) if node_id not in coordinates]
        if missing:
            invalid_references.append({"element_id": element_id, "missing_node_ids": missing})
            continue
        pair = tuple(sorted((n1, n2)))
        if pair in pair_owner:
            duplicate_pairs.append(
                {"element_ids": [pair_owner[pair], element_id], "node_pair": list(pair)}
            )
        else:
            pair_owner[pair] = element_id
        delta = tuple(coordinates[n2][i] - coordinates[n1][i] for i in range(3))
        length = math.sqrt(sum(value * value for value in delta))
        deltas[element_id] = delta
        lengths[element_id] = length
        if length <= TOLERANCE:
            zero_length_ids.append(element_id)

    _check(
        checks,
        failures,
        "valid_node_references",
        not invalid_references,
        invalid_elements=invalid_references,
    )
    _check(
        checks,
        failures,
        "no_duplicate_unordered_elements",
        not duplicate_pairs,
        duplicates=duplicate_pairs,
    )
    _check(
        checks,
        failures,
        "no_zero_length_elements",
        not zero_length_ids,
        element_ids=zero_length_ids,
    )
    if invalid_references or duplicate_pairs or zero_length_ids or duplicate_element_ids:
        raise ModelAuditError("Model audit failed: " + "; ".join(failures))

    family_counts = dict(sorted(Counter(e["element_family"] for e in elements).items()))
    _check(
        checks,
        failures,
        "element_family_counts",
        family_counts == EXPECTED_FAMILY_COUNTS,
        expected=EXPECTED_FAMILY_COUNTS,
        actual=family_counts,
    )
    source_group_mismatches = [
        element["id"]
        for element in elements
        if (element["element_family"], element["source_group"])
        not in {("FRAME3D", 1), ("TRUSS3D", 2)}
    ]
    _check(
        checks,
        failures,
        "element_family_source_groups",
        not source_group_mismatches,
        mismatched_element_ids=source_group_mismatches,
    )

    spans = [
        max(point[index] for point in coordinates.values())
        - min(point[index] for point in coordinates.values())
        for index in range(3)
    ]
    envelope = {key: value for key, value in zip(EXPECTED_ENVELOPE_M, spans, strict=True)}
    _check(
        checks,
        failures,
        "coordinate_envelope",
        envelope == EXPECTED_ENVELOPE_M,
        expected=EXPECTED_ENVELOPE_M,
        actual=envelope,
    )
    model_axes = model.get("metadata", {}).get("axis_definition", {})
    analysis_axes = {key: analysis.get("axes", {}).get(key) for key in EXPECTED_AXES}
    _check(
        checks,
        failures,
        "coordinate_axes",
        model_axes == EXPECTED_MODEL_AXES and analysis_axes == EXPECTED_AXES,
        expected_model=EXPECTED_MODEL_AXES,
        actual_model=model_axes,
        expected_analysis=EXPECTED_AXES,
        actual_analysis=analysis_axes,
    )

    actual_supports = {
        name: {
            key: model.get("supports", {}).get(name, {}).get(key)
            for key in ("nodes", "restrained_dofs", "free_dofs")
        }
        for name in EXPECTED_SUPPORTS
    }
    _check(
        checks,
        failures,
        "support_dofs",
        actual_supports == EXPECTED_SUPPORTS,
        expected=EXPECTED_SUPPORTS,
        actual=actual_supports,
    )
    model_load_nodes = model.get("load_nodes")
    analysis_load_nodes = analysis.get("static_design", {}).get("load_nodes")
    _check(
        checks,
        failures,
        "load_nodes",
        model_load_nodes == EXPECTED_LOAD_NODES and analysis_load_nodes == EXPECTED_LOAD_NODES,
        expected=EXPECTED_LOAD_NODES,
        model=model_load_nodes,
        analysis=analysis_load_nodes,
    )

    metadata = model.get("metadata", {})
    declared_counts = metadata.get("expected_counts", {})
    declared_family_counts = metadata.get("element_counts", {})
    metadata_counts_pass = declared_counts == {
        "nodes": EXPECTED_NODE_COUNT,
        "elements": EXPECTED_ELEMENT_COUNT,
    } and declared_family_counts == {"FRAME3D_red": 58, "TRUSS3D_blue": 39}
    _check(
        checks,
        failures,
        "metadata_counts",
        metadata_counts_pass,
        expected_counts=declared_counts,
        element_counts=declared_family_counts,
    )

    total_length = math.fsum(lengths.values())
    _check(
        checks,
        failures,
        "total_member_length",
        math.isclose(total_length, EXPECTED_TOTAL_LENGTH_M, abs_tol=1.0e-9),
        expected_m=EXPECTED_TOTAL_LENGTH_M,
        actual_m=total_length,
        absolute_tolerance_m=1.0e-9,
    )

    coordinate_nodes = {_coordinate_key(point): node_id for node_id, point in coordinates.items()}
    elements_by_pair = {
        tuple(sorted((element["n1"], element["n2"]))): element["id"] for element in elements
    }
    mirror_maps: dict[str, dict[int, int]] = {}
    mirror_functions = {
        "X": lambda point: (24.0 - point[0], point[1], point[2]),
        "Z": lambda point: (point[0], point[1], 6.0 - point[2]),
    }
    for axis, mirror in mirror_functions.items():
        missing_mirrors: list[int] = []
        element_map: dict[int, int] = {}
        for element in elements:
            mirrored_nodes = [
                coordinate_nodes.get(_coordinate_key(mirror(coordinates[element[node_key]])))
                for node_key in ("n1", "n2")
            ]
            if None in mirrored_nodes:
                missing_mirrors.append(element["id"])
                continue
            pair = tuple(sorted(mirrored_nodes))
            mirrored_element = elements_by_pair.get(pair)
            if mirrored_element is None:
                missing_mirrors.append(element["id"])
            else:
                element_map[element["id"]] = mirrored_element
        mirror_maps[axis] = element_map
        _check(
            checks,
            failures,
            f"{axis.lower()}_symmetry",
            not missing_mirrors and len(element_map) == EXPECTED_ELEMENT_COUNT,
            missing_mirror_element_ids=missing_mirrors,
        )

    member_records: list[dict[str, Any]] = []
    assigned_ids: list[int] = []
    for element in sorted(elements, key=lambda item: item["id"]):
        element_id = element["id"]
        p1, p2 = coordinates[element["n1"]], coordinates[element["n2"]]
        design_group = _design_group(element, p1, p2)
        assigned_ids.append(element_id)
        member_records.append(
            {
                "element_id": element_id,
                "n1": element["n1"],
                "n2": element["n2"],
                "element_family": element["element_family"],
                "source_group": element["source_group"],
                "design_domain": element["design_domain"],
                "design_group": design_group,
                "symmetry_design_variable": design_group,
                "length_m": lengths[element_id],
                "dx_m": deltas[element_id][0],
                "dy_m": deltas[element_id][1],
                "dz_m": deltas[element_id][2],
                "x_mirror_element_id": mirror_maps["X"][element_id],
                "z_mirror_element_id": mirror_maps["Z"][element_id],
            }
        )

    group_counts = dict(sorted(Counter(r["design_group"] for r in member_records).items()))
    duplicate_assignments = sorted(
        element_id for element_id, count in Counter(assigned_ids).items() if count != 1
    )
    unassigned_ids = sorted(set(element_ids) - set(assigned_ids))
    _check(
        checks,
        failures,
        "design_group_counts",
        group_counts == dict(sorted(EXPECTED_GROUP_COUNTS.items())),
        expected=dict(sorted(EXPECTED_GROUP_COUNTS.items())),
        actual=group_counts,
    )
    _check(
        checks,
        failures,
        "design_group_coverage",
        len(assigned_ids) == EXPECTED_ELEMENT_COUNT
        and not duplicate_assignments
        and not unassigned_ids,
        assigned_count=len(assigned_ids),
        duplicate_assignment_element_ids=duplicate_assignments,
        unassigned_element_ids=unassigned_ids,
    )
    group_by_id = {record["element_id"]: record["design_group"] for record in member_records}
    symmetry_group_mismatches = {
        axis: [
            element_id
            for element_id, mirror_id in mirror_maps[axis].items()
            if group_by_id[element_id] != group_by_id[mirror_id]
        ]
        for axis in mirror_maps
    }
    _check(
        checks,
        failures,
        "symmetry_linked_design_groups",
        all(not ids for ids in symmetry_group_mismatches.values()),
        mismatched_element_ids=symmetry_group_mismatches,
    )

    if failures:
        raise ModelAuditError("Model audit failed: " + "; ".join(failures))

    report = {
        "schema_version": 1,
        "status": "passed",
        "summary": {
            "node_count": len(nodes),
            "element_count": len(elements),
            "element_family_counts": family_counts,
            "design_group_count": len(group_counts),
            "total_member_length_m": total_length,
            "envelope_m": envelope,
        },
        "checks": checks,
        "design_groups": {
            group: {
                "count": group_counts[group],
                "element_ids": [
                    record["element_id"]
                    for record in member_records
                    if record["design_group"] == group
                ],
            }
            for group in group_counts
        },
    }
    return AuditResult(report=report, member_records=tuple(member_records))
