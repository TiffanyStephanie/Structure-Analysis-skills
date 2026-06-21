"""Constraint elimination, static solution, reactions, and member-force recovery."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from bridge import frame3d, truss3d
from bridge.assembly import AssembledSystem

FloatArray = NDArray[np.float64]
FORCE_NAMES = ("N", "Vy", "Vz", "T", "My", "Mz")


@dataclass(frozen=True)
class StaticResult:
    displacements: FloatArray
    reactions: FloatArray
    free_dofs: tuple[int, ...]
    constrained_dofs: tuple[int, ...]
    frame_forces: tuple[dict[str, Any], ...]
    truss_forces: tuple[dict[str, Any], ...]
    diagnostics: dict[str, float | int | bool | list[float]]


def stiffness_diagnostics(matrix: FloatArray) -> dict[str, float | int | bool | list[float]]:
    matrix_norm = float(np.linalg.norm(matrix, ord=np.inf))
    symmetry_residual = float(np.linalg.norm(matrix - matrix.T, ord=np.inf) / max(matrix_norm, 1.0))
    symmetric = symmetry_residual <= 1.0e-12
    symmetrized = (matrix + matrix.T) / 2.0
    eigenvalues = np.linalg.eigvalsh(symmetrized)
    singular_values = np.linalg.svd(symmetrized, compute_uv=False)
    maximum_singular = float(np.max(singular_values))
    zero_tolerance = max(
        matrix.shape[0] * np.finfo(float).eps * maximum_singular,
        1.0e-12 * maximum_singular,
    )
    singular_rank = int(np.count_nonzero(singular_values > zero_tolerance))
    eigen_rank = int(np.count_nonzero(eigenvalues > zero_tolerance))
    minimum = float(np.min(eigenvalues))
    return {
        "symmetric": symmetric,
        "symmetry_residual": symmetry_residual,
        "rank": singular_rank,
        "eigen_rank": eigen_rank,
        "size": matrix.shape[0],
        "full_rank": singular_rank == matrix.shape[0] and eigen_rank == matrix.shape[0],
        "zero_mode_count": matrix.shape[0] - min(singular_rank, eigen_rank),
        "minimum_eigenvalue": minimum,
        "maximum_eigenvalue": float(np.max(eigenvalues)),
        "minimum_singular_value": float(np.min(singular_values)),
        "maximum_singular_value": maximum_singular,
        "condition_number": float(maximum_singular / np.min(singular_values)),
        "lowest_ten_eigenvalues": [float(value) for value in eigenvalues[:10]],
        "lowest_ten_singular_values": [float(value) for value in singular_values[-10:][::-1]],
        "zero_tolerance": zero_tolerance,
        "minimum_to_maximum_ratio": minimum / maximum_singular,
    }


def _recover_forces(system: AssembledSystem, displacement: FloatArray) -> tuple[tuple[dict[str, Any], ...], tuple[dict[str, Any], ...]]:
    frame_forces: list[dict[str, Any]] = []
    truss_forces: list[dict[str, Any]] = []
    for element_id, state in sorted(system.elements.items()):
        element_u = displacement[list(state.dofs)]
        if state.element["element_family"] == "FRAME3D":
            assert state.local_k is not None and state.transform is not None
            local_force = frame3d.recover_local_end_forces(
                state.local_k, state.transform, element_u
            )
            frame_forces.append(
                {
                    "element_id": element_id,
                    "n1": state.element["n1"],
                    "n2": state.element["n2"],
                    **{f"end1_{name}_SI": float(local_force[i]) for i, name in enumerate(FORCE_NAMES)},
                    **{
                        f"end2_{name}_SI": float(local_force[i + 6])
                        for i, name in enumerate(FORCE_NAMES)
                    },
                }
            )
        else:
            assert state.direction is not None
            extension, force = truss3d.recover_axial_force(
                element_u,
                state.direction,
                state.length,
                system.material,
                system.section,
            )
            truss_forces.append(
                {
                    "element_id": element_id,
                    "n1": state.element["n1"],
                    "n2": state.element["n2"],
                    "extension_m": extension,
                    "axial_force_N": force,
                    "state": "tension" if force >= 0.0 else "compression",
                }
            )
    return tuple(frame_forces), tuple(truss_forces)


def solve_static(system: AssembledSystem, loads: FloatArray) -> StaticResult:
    if loads.shape != (system.dof_map.ndof,):
        raise ValueError(f"Expected load vector shape {(system.dof_map.ndof,)}, found {loads.shape}")
    constrained = system.dof_map.constrained_dofs(system.model["supports"])
    constrained_set = set(constrained)
    free = tuple(index for index in range(system.dof_map.ndof) if index not in constrained_set)
    reduced_stiffness = system.K[np.ix_(free, free)]
    diagnostics = stiffness_diagnostics(reduced_stiffness)
    if not diagnostics["symmetric"] or not diagnostics["full_rank"]:
        raise np.linalg.LinAlgError(f"Constrained stiffness failed diagnostics: {diagnostics}")
    displacement = np.zeros(system.dof_map.ndof, dtype=float)
    displacement[list(free)] = np.linalg.solve(reduced_stiffness, loads[list(free)])
    reactions = system.K @ displacement - loads
    frame_forces, truss_forces = _recover_forces(system, displacement)
    return StaticResult(
        displacement,
        reactions,
        free,
        constrained,
        frame_forces,
        truss_forces,
        diagnostics,
    )


def equilibrium_residuals(
    system: AssembledSystem,
    loads: FloatArray,
    result: StaticResult,
) -> dict[str, float | list[float]]:
    total = loads + result.reactions
    force = np.zeros(3)
    moment = np.zeros(3)
    coordinates = {node["id"]: np.asarray(node["xyz"], dtype=float) for node in system.model["nodes"]}
    for node_id, dofs in system.dof_map.node_dofs.items():
        nodal_force = total[[dofs[name] for name in ("UX", "UY", "UZ")]]
        force += nodal_force
        moment += np.cross(coordinates[node_id], nodal_force)
        if all(name in dofs for name in ("RX", "RY", "RZ")):
            moment += total[[dofs[name] for name in ("RX", "RY", "RZ")]]
    scale = max(float(np.sum(np.abs(loads))), 1.0)
    coordinate_scale = max(float(np.max(np.abs(list(coordinates.values())))), 1.0)
    return {
        "force_vector_N": force.tolist(),
        "moment_vector_Nm": moment.tolist(),
        "relative_force_residual": float(np.linalg.norm(force) / scale),
        "relative_moment_residual": float(np.linalg.norm(moment) / (scale * coordinate_scale)),
    }
