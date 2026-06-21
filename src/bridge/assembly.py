"""Global assembly for mixed FRAME3D and TRUSS3D systems."""

from __future__ import annotations

from dataclasses import dataclass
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
    dofs: tuple[int, ...]
    length: float
    local_k: FloatArray | None = None
    transform: FloatArray | None = None
    direction: FloatArray | None = None


@dataclass(frozen=True)
class AssembledSystem:
    model: dict[str, Any]
    material: Material
    section: Section
    dof_map: DofMap
    K: FloatArray
    M: FloatArray
    elements: dict[int, ElementState]


def assemble_system(
    model: dict[str, Any],
    material: Material,
    section: Section,
) -> AssembledSystem:
    dof_map = DofMap.from_model(model)
    stiffness = np.zeros((dof_map.ndof, dof_map.ndof), dtype=float)
    mass = np.zeros_like(stiffness)
    coordinates = {node["id"]: np.asarray(node["xyz"], dtype=float) for node in model["nodes"]}
    states: dict[int, ElementState] = {}

    for element in model["elements"]:
        n1, n2 = element["n1"], element["n2"]
        if element["element_family"] == "FRAME3D":
            dofs = dof_map.frame_element_dofs(n1, n2)
            global_k, global_m, local_k, transform, length = frame3d.element_matrices(
                coordinates[n1], coordinates[n2], material, section
            )
            state = ElementState(element, dofs, length, local_k=local_k, transform=transform)
        elif element["element_family"] == "TRUSS3D":
            dofs = dof_map.truss_element_dofs(n1, n2)
            global_k, global_m, direction, length = truss3d.element_matrices(
                coordinates[n1], coordinates[n2], material, section
            )
            state = ElementState(element, dofs, length, direction=direction)
        else:
            raise ValueError(f"Unsupported element family: {element['element_family']}")
        indices = np.ix_(dofs, dofs)
        stiffness[indices] += global_k
        mass[indices] += global_m
        states[element["id"]] = state

    return AssembledSystem(model, material, section, dof_map, stiffness, mass, states)
