"""Six-DOF axial-only three-dimensional truss element."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from bridge.properties import Material, Section

FloatArray = NDArray[np.float64]


def element_matrices(
    p1: FloatArray,
    p2: FloatArray,
    material: Material,
    section: Section,
) -> tuple[FloatArray, FloatArray, FloatArray, float]:
    delta = np.asarray(p2, dtype=float) - np.asarray(p1, dtype=float)
    length = float(np.linalg.norm(delta))
    if length <= 1.0e-12:
        raise ValueError("TRUSS3D element length must be positive")
    direction = delta / length
    projection = np.outer(direction, direction)
    stiffness = material.E * section.A / length * np.block(
        [[projection, -projection], [-projection, projection]]
    )
    total_mass = material.rho * section.A * length
    identity = np.eye(3)
    mass = total_mass / 6.0 * np.block(
        [[2.0 * identity, identity], [identity, 2.0 * identity]]
    )
    return stiffness, mass, direction, length


def recover_axial_force(
    global_u: FloatArray,
    direction: FloatArray,
    length: float,
    material: Material,
    section: Section,
) -> tuple[float, float]:
    extension = float(direction @ (global_u[3:6] - global_u[0:3]))
    force = material.E * section.A / length * extension
    return extension, force
