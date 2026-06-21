"""Frozen Task-1 design groups and their M1 consistency audit."""

from __future__ import annotations

import csv
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import yaml


class DesignGroupError(ValueError):
    """Raised when the frozen Task-1 grouping is inconsistent with M1."""


def load_task1_design(path: str | Path) -> dict[str, Any]:
    """Load the Task-1 configuration without modifying it."""

    config_path = Path(path)
    with config_path.open(encoding="utf-8") as stream:
        document = yaml.safe_load(stream)
    if not isinstance(document, dict) or document.get("schema_version") != 1:
        raise DesignGroupError(f"Unsupported Task-1 configuration: {config_path}")
    if not isinstance(document.get("design_groups"), dict):
        raise DesignGroupError("Task-1 configuration must define design_groups")
    return document


def _coordinate_key(point: tuple[float, float, float]) -> tuple[float, float, float]:
    return tuple(round(value, 12) for value in point)


def _mirror_maps(model: dict[str, Any]) -> dict[str, dict[int, int]]:
    coordinates = {
        node["id"]: tuple(float(value) for value in node["xyz"])
        for node in model["nodes"]
    }
    coordinate_nodes = {_coordinate_key(point): node_id for node_id, point in coordinates.items()}
    elements_by_pair = {
        tuple(sorted((element["n1"], element["n2"]))): element["id"]
        for element in model["elements"]
    }
    mirrors = {
        "X": lambda point: (24.0 - point[0], point[1], point[2]),
        "Z": lambda point: (point[0], point[1], 6.0 - point[2]),
    }
    result: dict[str, dict[int, int]] = {}
    for axis, transform in mirrors.items():
        mapping: dict[int, int] = {}
        for element in model["elements"]:
            mirrored_nodes = [
                coordinate_nodes.get(_coordinate_key(transform(coordinates[element[key]])))
                for key in ("n1", "n2")
            ]
            if None in mirrored_nodes:
                raise DesignGroupError(
                    f"Element {element['id']} has no {axis}-mirror node pair"
                )
            mirrored_id = elements_by_pair.get(tuple(sorted(mirrored_nodes)))
            if mirrored_id is None:
                raise DesignGroupError(f"Element {element['id']} has no {axis}-mirror element")
            mapping[element["id"]] = mirrored_id
        result[axis] = mapping
    return result


def audit_design_groups(
    model: dict[str, Any], task1_config: dict[str, Any]
) -> dict[str, Any]:
    """Audit complete, unique, family-consistent, symmetric M1 group coverage."""

    groups = task1_config["design_groups"]
    elements = {element["id"]: element for element in model["elements"]}
    assignments: dict[int, list[str]] = defaultdict(list)
    for group_name, member_ids in groups.items():
        if not isinstance(group_name, str) or not isinstance(member_ids, list):
            raise DesignGroupError("Every design group must map a name to an element ID list")
        for element_id in member_ids:
            assignments[element_id].append(group_name)

    active_ids = set(elements)
    assigned_ids = set(assignments)
    missing = sorted(active_ids - assigned_ids)
    unknown = sorted(assigned_ids - active_ids)
    duplicates = {
        element_id: names for element_id, names in assignments.items() if len(names) != 1
    }
    if missing or unknown or duplicates:
        raise DesignGroupError(
            f"Invalid coverage: missing={missing}, unknown={unknown}, duplicates={duplicates}"
        )

    family_by_group: dict[str, str] = {}
    coordinates = {
        node["id"]: tuple(float(value) for value in node["xyz"])
        for node in model["nodes"]
    }
    lengths = {
        element_id: math.dist(coordinates[element["n1"]], coordinates[element["n2"]])
        for element_id, element in elements.items()
    }
    audit_config = task1_config.get("group_audit", {})
    length_tolerance = float(audit_config.get("length_absolute_tolerance_m", 1.0e-9))
    allowed_variations = audit_config.get("allowed_length_variation_reasons", {})
    structural_roles = task1_config.get("structural_roles", {})
    if set(structural_roles) != set(groups):
        raise DesignGroupError("structural_roles must match design_groups exactly")
    if not isinstance(allowed_variations, dict):
        raise DesignGroupError("allowed_length_variation_reasons must be a mapping")
    group_length_ranges: dict[str, tuple[float, float]] = {}
    for group_name, member_ids in groups.items():
        families = {elements[element_id]["element_family"] for element_id in member_ids}
        if len(families) != 1:
            raise DesignGroupError(f"Mixed element families in {group_name}: {sorted(families)}")
        family_by_group[group_name] = next(iter(families))
        member_lengths = [lengths[element_id] for element_id in member_ids]
        minimum, maximum = min(member_lengths), max(member_lengths)
        group_length_ranges[group_name] = (minimum, maximum)
        if maximum - minimum > length_tolerance and not allowed_variations.get(group_name):
            raise DesignGroupError(
                f"Length variation in {group_name} requires an explicit structural reason: "
                f"minimum={minimum}, maximum={maximum}"
            )

    group_by_element = {
        element_id: names[0] for element_id, names in assignments.items()
    }
    mirror_maps = _mirror_maps(model)
    mirror_mismatches = {
        axis: sorted(
            element_id
            for element_id, mirror_id in mapping.items()
            if group_by_element[element_id] != group_by_element[mirror_id]
        )
        for axis, mapping in mirror_maps.items()
    }
    if any(mirror_mismatches.values()):
        raise DesignGroupError(f"Mirror group mismatches: {mirror_mismatches}")

    singleton_groups = sorted(name for name, member_ids in groups.items() if len(member_ids) == 1)
    if singleton_groups:
        raise DesignGroupError(f"Unjustified singleton design groups: {singleton_groups}")

    family_counts = Counter(element["element_family"] for element in elements.values())
    basis = task1_config["design_basis"]
    expected_counts = {
        "active_elements": basis["active_elements"],
        "FRAME3D": basis["frame3d_elements"],
        "TRUSS3D": basis["truss3d_elements"],
    }
    actual_counts = {
        "active_elements": len(elements),
        "FRAME3D": family_counts["FRAME3D"],
        "TRUSS3D": family_counts["TRUSS3D"],
    }
    if actual_counts != expected_counts:
        raise DesignGroupError(
            f"M1 count mismatch: expected {expected_counts}, found {actual_counts}"
        )

    return {
        "status": "passed",
        "design_group_count": len(groups),
        "active_element_count": len(active_ids),
        "family_counts": dict(sorted(family_counts.items())),
        "family_by_group": family_by_group,
        "group_sizes": {name: len(member_ids) for name, member_ids in groups.items()},
        "group_length_ranges_m": group_length_ranges,
        "singleton_groups": singleton_groups,
        "mirror_mismatches": mirror_mismatches,
    }


def design_group_audit_records(
    model: dict[str, Any], task1_config: dict[str, Any]
) -> tuple[dict[str, Any], ...]:
    """Return stable, CSV-ready records after a successful group audit."""

    report = audit_design_groups(model, task1_config)
    groups = task1_config["design_groups"]
    roles = task1_config["structural_roles"]
    symmetry_basis = task1_config["group_audit"]["symmetry_basis"]
    return tuple(
        {
            "group_id": group_name,
            "structural_role": roles[group_name],
            "element_family": report["family_by_group"][group_name],
            "element_ids": " ".join(str(element_id) for element_id in member_ids),
            "member_count": len(member_ids),
            "minimum_length_m": report["group_length_ranges_m"][group_name][0],
            "maximum_length_m": report["group_length_ranges_m"][group_name][1],
            "symmetry_basis": symmetry_basis,
        }
        for group_name, member_ids in groups.items()
    )


def write_design_group_audit_csv(
    path: str | Path, model: dict[str, Any], task1_config: dict[str, Any]
) -> None:
    """Write the reviewed Task-1 group audit table."""

    records = design_group_audit_records(model, task1_config)
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=tuple(records[0]))
        writer.writeheader()
        writer.writerows(records)
