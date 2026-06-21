"""Twelve-DOF Euler-Bernoulli space-frame element."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from bridge.properties import Material, Section

FloatArray = NDArray[np.float64]


def local_axes(p1: FloatArray, p2: FloatArray) -> tuple[FloatArray, float]:
    delta = np.asarray(p2, dtype=float) - np.asarray(p1, dtype=float)
    length = float(np.linalg.norm(delta))
    if length <= 1.0e-12:
        raise ValueError("FRAME3D element length must be positive")
    ex = delta / length
    reference = np.array([0.0, 0.0, 1.0])
    if abs(float(ex @ reference)) > 0.9:
        reference = np.array([0.0, 1.0, 0.0])
    ey = reference - float(reference @ ex) * ex
    ey /= np.linalg.norm(ey)
    ez = np.cross(ex, ey)
    rotation = np.vstack((ex, ey, ez))
    return rotation, length


def transformation_matrix(rotation: FloatArray) -> FloatArray:
    transform = np.zeros((12, 12), dtype=float)
    for start in (0, 3, 6, 9):
        transform[start : start + 3, start : start + 3] = rotation
    return transform


def _add_submatrix(matrix: FloatArray, indices: tuple[int, ...], values: FloatArray) -> None:
    matrix[np.ix_(indices, indices)] += values


def local_stiffness(length: float, material: Material, section: Section) -> FloatArray:
    E, G = material.E, material.G
    A, Iy, Iz, J = section.A, section.Iy, section.Iz, section.J
    L, L2, L3 = length, length**2, length**3
    stiffness = np.zeros((12, 12), dtype=float)

    _add_submatrix(stiffness, (0, 6), E * A / L * np.array([[1.0, -1.0], [-1.0, 1.0]]))
    _add_submatrix(stiffness, (3, 9), G * J / L * np.array([[1.0, -1.0], [-1.0, 1.0]]))

    bending_v = E * Iz / L3 * np.array(
        [
            [12.0, 6.0 * L, -12.0, 6.0 * L],
            [6.0 * L, 4.0 * L2, -6.0 * L, 2.0 * L2],
            [-12.0, -6.0 * L, 12.0, -6.0 * L],
            [6.0 * L, 2.0 * L2, -6.0 * L, 4.0 * L2],
        ]
    )
    _add_submatrix(stiffness, (1, 5, 7, 11), bending_v)

    bending_w = E * Iy / L3 * np.array(
        [
            [12.0, -6.0 * L, -12.0, -6.0 * L],
            [-6.0 * L, 4.0 * L2, 6.0 * L, 2.0 * L2],
            [-12.0, 6.0 * L, 12.0, 6.0 * L],
            [-6.0 * L, 2.0 * L2, 6.0 * L, 4.0 * L2],
        ]
    )
    _add_submatrix(stiffness, (2, 4, 8, 10), bending_w)
    return stiffness


def local_consistent_mass(length: float, material: Material, section: Section) -> FloatArray:
    L, L2 = length, length**2
    mass = np.zeros((12, 12), dtype=float)
    line_mass = material.rho * section.A
    _add_submatrix(mass, (0, 6), line_mass * L / 6.0 * np.array([[2.0, 1.0], [1.0, 2.0]]))

    bending_v = line_mass * L / 420.0 * np.array(
        [
            [156.0, 22.0 * L, 54.0, -13.0 * L],
            [22.0 * L, 4.0 * L2, 13.0 * L, -3.0 * L2],
            [54.0, 13.0 * L, 156.0, -22.0 * L],
            [-13.0 * L, -3.0 * L2, -22.0 * L, 4.0 * L2],
        ]
    )
    _add_submatrix(mass, (1, 5, 7, 11), bending_v)

    bending_w = line_mass * L / 420.0 * np.array(
        [
            [156.0, -22.0 * L, 54.0, 13.0 * L],
            [-22.0 * L, 4.0 * L2, -13.0 * L, -3.0 * L2],
            [54.0, -13.0 * L, 156.0, 22.0 * L],
            [13.0 * L, -3.0 * L2, 22.0 * L, 4.0 * L2],
        ]
    )
    _add_submatrix(mass, (2, 4, 8, 10), bending_w)
    polar_line_mass = material.rho * section.J
    _add_submatrix(
        mass,
        (3, 9),
        polar_line_mass * L / 6.0 * np.array([[2.0, 1.0], [1.0, 2.0]]),
    )
    return mass


def element_matrices(
    p1: FloatArray,
    p2: FloatArray,
    material: Material,
    section: Section,
) -> tuple[FloatArray, FloatArray, FloatArray, FloatArray, float]:
    rotation, length = local_axes(p1, p2)
    transform = transformation_matrix(rotation)
    local_k = local_stiffness(length, material, section)
    local_m = local_consistent_mass(length, material, section)
    return transform.T @ local_k @ transform, transform.T @ local_m @ transform, local_k, transform, length


def recover_local_end_forces(local_k: FloatArray, transform: FloatArray, global_u: FloatArray) -> FloatArray:
    return local_k @ (transform @ global_u)
