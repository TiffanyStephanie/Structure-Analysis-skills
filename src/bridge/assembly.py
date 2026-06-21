"""Global assembly for mixed FRAME3D and TRUSS3D systems."""

from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Mapping
from typing import Any

import numpy as np
from numpy.typing import NDArray

from bridge import frame3d, truss3d
from bridge.dof import DofMap
from bridge.properties import Material, Section

FloatArray = NDArray[np.float64]


@dataclass(frozen=True)
class ElementState:
    element: dict[str, Any]
    section: Section
    dofs: tuple[int, ...]
    length: float
    local_k: FloatArray | None = None
    transform: FloatArray | None = None
    direction: FloatArray | None = None


@dataclass(frozen=True)
class AssembledSystem:
    model: dict[str, Any]
    material: Material
    section: Section | Mapping[int, Section]
    dof_map: DofMap
    K: FloatArray
    M: FloatArray
    elements: dict[int, ElementState]


def assemble_system(
    model: dict[str, Any],
    material: Material,
    section: Section | Mapping[int, Section],
) -> AssembledSystem:
    dof_map = DofMap.from_model(model)
    stiffness = np.zeros((dof_map.ndof, dof_map.ndof), dtype=float)
    mass = np.zeros_like(stiffness)
    coordinates = {node["id"]: np.asarray(node["xyz"], dtype=float) for node in model["nodes"]}
    states: dict[int, ElementState] = {}
    active_ids = {element["id"] for element in model["elements"]}
    if isinstance(section, Mapping):
        section_ids = set(section)
        if section_ids != active_ids:
            raise ValueError(
                "Section mapping must match active element IDs exactly: "
                f"missing={sorted(active_ids - section_ids)}, "
                f"unknown={sorted(section_ids - active_ids)}"
            )

    for element in model["elements"]:
        element_section = section[element["id"]] if isinstance(section, Mapping) else section
        n1, n2 = element["n1"], element["n2"]
        if element["element_family"] == "FRAME3D":
            dofs = dof_map.frame_element_dofs(n1, n2)
            global_k, global_m, local_k, transform, length = frame3d.element_matrices(
                coordinates[n1], coordinates[n2], material, element_section
            )
            state = ElementState(
                element,
                element_section,
                dofs,
                length,
                local_k=local_k,
                transform=transform,
            )
        elif element["element_family"] == "TRUSS3D":
            dofs = dof_map.truss_element_dofs(n1, n2)
            global_k, global_m, direction, length = truss3d.element_matrices(
                coordinates[n1], coordinates[n2], material, element_section
            )
            state = ElementState(element, element_section, dofs, length, direction=direction)
        else:
            raise ValueError(f"Unsupported element family: {element['element_family']}")
        indices = np.ix_(dofs, dofs)
        stiffness[indices] += global_k
        mass[indices] += global_m
        states[element["id"]] = state

    return AssembledSystem(model, material, section, dof_map, stiffness, mass, states)
