"""Nodal and element-equivalent loads for the mixed structural model."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from bridge.assembly import AssembledSystem

FloatArray = NDArray[np.float64]


@dataclass(frozen=True)
class SelfWeightLoads:
    """One freshly assembled structural self-weight load vector."""

    global_vector: FloatArray
    element_global_vectors: dict[int, FloatArray]
    frame_local_line_loads: dict[int, FloatArray]
    frame_local_equivalent_vectors: dict[int, FloatArray]
    total_mass_kg: float
    expected_force_vector_N: FloatArray
    expected_moment_vector_Nm: FloatArray


def frame_uniform_equivalent_local(length: float, local_line_load: FloatArray) -> FloatArray:
    """Consistent local nodal loads for a uniform 3D frame line load."""

    qx, qy, qz = np.asarray(local_line_load, dtype=float)
    load = np.zeros(12, dtype=float)
    load[[0, 6]] = qx * length / 2.0
    load[[1, 7]] = qy * length / 2.0
    load[5] = qy * length**2 / 12.0
    load[11] = -qy * length**2 / 12.0
    load[[2, 8]] = qz * length / 2.0
    load[4] = -qz * length**2 / 12.0
    load[10] = qz * length**2 / 12.0
    return load


def _nodal_resultants(
    system: AssembledSystem, global_vector: FloatArray
) -> tuple[FloatArray, FloatArray]:
    coordinates = {
        node["id"]: np.asarray(node["xyz"], dtype=float) for node in system.model["nodes"]
    }
    force = np.zeros(3, dtype=float)
    moment = np.zeros(3, dtype=float)
    for node_id, dofs in system.dof_map.node_dofs.items():
        nodal_force = global_vector[[dofs[name] for name in ("UX", "UY", "UZ")]]
        force += nodal_force
        moment += np.cross(coordinates[node_id], nodal_force)
        if all(name in dofs for name in ("RX", "RY", "RZ")):
            moment += global_vector[[dofs[name] for name in ("RX", "RY", "RZ")]]
    return force, moment


def structural_self_weight(
    system: AssembledSystem,
    *,
    gravity_vector_m_s2: tuple[float, float, float] = (0.0, -9.80665, 0.0),
) -> SelfWeightLoads:
    """Assemble self-weight once from the current per-element sections."""

    gravity = np.asarray(gravity_vector_m_s2, dtype=float)
    if gravity.shape != (3,) or not np.all(np.isfinite(gravity)):
        raise ValueError("gravity_vector_m_s2 must contain three finite values")
    global_vector = np.zeros(system.dof_map.ndof, dtype=float)
    element_vectors: dict[int, FloatArray] = {}
    frame_line_loads: dict[int, FloatArray] = {}
    frame_local_vectors: dict[int, FloatArray] = {}
    coordinates = {
        node["id"]: np.asarray(node["xyz"], dtype=float) for node in system.model["nodes"]
    }
    total_mass = 0.0
    expected_moment = np.zeros(3, dtype=float)

    for element_id, state in sorted(system.elements.items()):
        line_mass = system.material.rho * state.section.A
        element_mass = line_mass * state.length
        element_force = element_mass * gravity
        total_mass += element_mass
        n1, n2 = state.element["n1"], state.element["n2"]
        centroid = (coordinates[n1] + coordinates[n2]) / 2.0
        expected_moment += np.cross(centroid, element_force)

        if state.element["element_family"] == "FRAME3D":
            assert state.transform is not None
            rotation = state.transform[:3, :3]
            local_line_load = rotation @ (line_mass * gravity)
            local_equivalent = frame_uniform_equivalent_local(
                state.length, local_line_load
            )
            element_global = state.transform.T @ local_equivalent
            frame_local_vectors[element_id] = local_equivalent
            frame_line_loads[element_id] = local_line_load
        else:
            half_force = element_force / 2.0
            element_global = np.concatenate((half_force, half_force))

        global_vector[list(state.dofs)] += element_global
        element_vectors[element_id] = element_global

    actual_force, actual_moment = _nodal_resultants(system, global_vector)
    expected_force = total_mass * gravity
    if not np.allclose(actual_force, expected_force, rtol=1.0e-12, atol=1.0e-8):
        raise ValueError(
            f"Self-weight force mismatch: expected {expected_force}, found {actual_force}"
        )
    if not np.allclose(actual_moment, expected_moment, rtol=1.0e-12, atol=1.0e-8):
        raise ValueError(
            f"Self-weight moment mismatch: expected {expected_moment}, found {actual_moment}"
        )
    return SelfWeightLoads(
        global_vector=global_vector,
        element_global_vectors=element_vectors,
        frame_local_line_loads=frame_line_loads,
        frame_local_equivalent_vectors=frame_local_vectors,
        total_mass_kg=total_mass,
        expected_force_vector_N=expected_force,
        expected_moment_vector_Nm=expected_moment,
    )
