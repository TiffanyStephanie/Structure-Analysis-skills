"""Validated, reproducible overlays for M0 and M1 structural variants."""

from __future__ import annotations

import copy
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any


class ModelVariantError(ValueError):
    """Raised when a variant cannot be applied without changing authoritative geometry."""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_variant(path: str | Path) -> dict[str, Any]:
    variant_path = Path(path)
    with variant_path.open(encoding="utf-8") as stream:
        variant = json.load(stream)
    if variant.get("schema_version") != 1:
        raise ModelVariantError(f"Unsupported variant schema: {variant.get('schema_version')}")
    return variant


def apply_variant(
    model: dict[str, Any],
    variant: dict[str, Any],
    *,
    base_model_path: str | Path,
    variant_path: str | Path | None = None,
) -> dict[str, Any]:
    """Return a deep-copied effective model; never mutate the authoritative input."""

    actual_hash = file_sha256(Path(base_model_path))
    expected_hash = str(variant.get("base_model_sha256", "")).lower()
    if actual_hash != expected_hash:
        raise ModelVariantError(
            f"Base model SHA-256 mismatch: expected {expected_hash}, found {actual_hash}"
        )
    elements = model.get("elements", [])
    element_ids = {element["id"] for element in elements}
    if element_ids != set(range(1, 98)):
        raise ModelVariantError("Base model element IDs must be exactly 1..97")

    inactive = set(variant.get("inactive_element_ids", []))
    inactive_records = variant.get("inactive_elements", [])
    recorded_inactive = {record.get("element_id") for record in inactive_records}
    if inactive_records and recorded_inactive != inactive:
        raise ModelVariantError(
            "inactive_element_ids must match inactive_elements records exactly"
        )
    for record in inactive_records:
        if record.get("topology_status") != "replaced_by_subdivided_members":
            raise ModelVariantError(
                f"Invalid topology_status for inactive element {record.get('element_id')}"
            )
        replacements = record.get("replacement_members", [])
        if len(replacements) != 2 or any(item in inactive for item in replacements):
            raise ModelVariantError(
                f"Invalid replacement_members for inactive element {record.get('element_id')}"
            )
    overrides = variant.get("element_family_overrides", {})
    frame_overrides = set(overrides.get("FRAME3D", []))
    truss_overrides = set(overrides.get("TRUSS3D", []))
    referenced = inactive | frame_overrides | truss_overrides
    unknown = sorted(referenced - element_ids)
    if unknown:
        raise ModelVariantError(f"Variant references unknown element IDs: {unknown}")
    overlap = sorted(frame_overrides & truss_overrides)
    if overlap:
        raise ModelVariantError(f"Conflicting family overrides for elements: {overlap}")

    effective = copy.deepcopy(model)
    active_elements: list[dict[str, Any]] = []
    for element in effective["elements"]:
        element_id = element["id"]
        if element_id in inactive:
            continue
        if element_id in frame_overrides:
            element["element_family"] = "FRAME3D"
            element["connection_model"] = "rigid_frame_member"
            element["effective_domain"] = "m1_frame_system"
        elif element_id in truss_overrides:
            element["element_family"] = "TRUSS3D"
            element["connection_model"] = "pinned_axial_only"
            element["effective_domain"] = "m1_truss_bracing"
        active_elements.append(element)
    effective["elements"] = active_elements

    counts = Counter(element["element_family"] for element in active_elements)
    expected = variant["expected"]
    actual = {
        "active_elements": len(active_elements),
        "FRAME3D": counts["FRAME3D"],
        "TRUSS3D": counts["TRUSS3D"],
    }
    expected_counts = {key: expected[key] for key in actual}
    if actual != expected_counts:
        raise ModelVariantError(f"Variant count mismatch: expected {expected_counts}, found {actual}")

    effective["variant"] = {
        "variant_id": variant["variant_id"],
        "base_model_sha256": actual_hash,
        "variant_sha256": file_sha256(Path(variant_path)) if variant_path else None,
        "inactive_element_ids": sorted(inactive),
        "inactive_elements": copy.deepcopy(inactive_records),
        "intentional_unconnected_crossings": copy.deepcopy(
            variant.get("intentional_unconnected_crossings", [])
        ),
        "effective_counts": actual,
        "expected_mechanism_count": expected["mechanism_count"],
    }
    return effective


def load_effective_model(
    model_path: str | Path,
    variant_path: str | Path,
) -> dict[str, Any]:
    model_file = Path(model_path)
    with model_file.open(encoding="utf-8") as stream:
        model = json.load(stream)
    variant_file = Path(variant_path)
    return apply_variant(
        model,
        load_variant(variant_file),
        base_model_path=model_file,
        variant_path=variant_file,
    )


def find_collinear_overlaps(
    model: dict[str, Any],
    *,
    angular_tolerance: float = 1.0e-10,
    overlap_tolerance_m: float = 1.0e-9,
) -> list[tuple[int, int]]:
    """Return active element pairs whose collinear interiors overlap by positive length."""

    import numpy as np

    points = {node["id"]: np.asarray(node["xyz"], dtype=float) for node in model["nodes"]}
    overlaps: list[tuple[int, int]] = []
    elements = model["elements"]
    for index, first in enumerate(elements):
        p1, p2 = points[first["n1"]], points[first["n2"]]
        d1 = p2 - p1
        length1 = float(np.linalg.norm(d1))
        unit = d1 / length1
        first_interval = (0.0, length1)
        for second in elements[index + 1 :]:
            q1, q2 = points[second["n1"]], points[second["n2"]]
            d2 = q2 - q1
            length2 = float(np.linalg.norm(d2))
            if np.linalg.norm(np.cross(d1, d2)) > angular_tolerance * length1 * length2:
                continue
            if np.linalg.norm(np.cross(q1 - p1, d1)) > angular_tolerance * length1 * max(
                float(np.linalg.norm(q1 - p1)), 1.0
            ):
                continue
            projected = sorted((float((q1 - p1) @ unit), float((q2 - p1) @ unit)))
            overlap_length = min(first_interval[1], projected[1]) - max(
                first_interval[0], projected[0]
            )
            if overlap_length > overlap_tolerance_m:
                overlaps.append((first["id"], second["id"]))
    return overlaps


def active_geometry_issues(
    model: dict[str, Any],
    *,
    tolerance_m: float = 1.0e-9,
) -> dict[str, list[Any]]:
    """Audit active topology for duplicates, degeneracy, isolation, and missed intersections."""

    import numpy as np

    points = {node["id"]: np.asarray(node["xyz"], dtype=float) for node in model["nodes"]}
    pair_owner: dict[tuple[int, int], int] = {}
    duplicates: list[tuple[int, int]] = []
    zero_length: list[int] = []
    incident: set[int] = set()
    for element in model["elements"]:
        pair = tuple(sorted((element["n1"], element["n2"])))
        if pair in pair_owner:
            duplicates.append((pair_owner[pair], element["id"]))
        pair_owner[pair] = element["id"]
        incident.update(pair)
        if np.linalg.norm(points[element["n2"]] - points[element["n1"]]) <= tolerance_m:
            zero_length.append(element["id"])

    unconnected_intersections: list[tuple[int, int]] = []
    elements = model["elements"]
    for index, first in enumerate(elements):
        p1, p2 = points[first["n1"]], points[first["n2"]]
        first_nodes = {first["n1"], first["n2"]}
        direction1 = p2 - p1
        for second in elements[index + 1 :]:
            if first_nodes & {second["n1"], second["n2"]}:
                continue
            q1, q2 = points[second["n1"]], points[second["n2"]]
            direction2 = q2 - q1
            system = np.column_stack((direction1, -direction2))
            parameters, _, rank, _ = np.linalg.lstsq(system, q1 - p1, rcond=None)
            if rank < 2:
                continue
            closest_first = p1 + parameters[0] * direction1
            closest_second = q1 + parameters[1] * direction2
            if np.linalg.norm(closest_first - closest_second) > tolerance_m:
                continue
            if -tolerance_m <= parameters[0] <= 1.0 + tolerance_m and -tolerance_m <= parameters[
                1
            ] <= 1.0 + tolerance_m:
                unconnected_intersections.append((first["id"], second["id"]))

    approved_crossings = {
        tuple(sorted(pair)) for pair in model.get("variant", {}).get(
            "intentional_unconnected_crossings", []
        )
    }
    found_crossings = {tuple(sorted(pair)) for pair in unconnected_intersections}
    return {
        "duplicate_node_pairs": duplicates,
        "zero_length_element_ids": zero_length,
        "isolated_node_ids": sorted(set(points) - incident),
        "collinear_overlaps": find_collinear_overlaps(model),
        "intentional_unconnected_crossings": sorted(found_crossings & approved_crossings),
        "unapproved_intersections_without_node": sorted(found_crossings - approved_crossings),
        "missing_approved_crossings": sorted(approved_crossings - found_crossings),
    }
