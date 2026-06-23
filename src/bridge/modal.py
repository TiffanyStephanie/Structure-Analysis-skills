"""Symmetric generalized modal eigensolver and modal diagnostics."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy.linalg import cholesky, eigh, solve_triangular, svdvals

FloatArray = NDArray[np.float64]


@dataclass(frozen=True)
class ModalResult:
    eigenvalues: FloatArray
    circular_frequencies_rad_s: FloatArray
    frequencies_hz: FloatArray
    modes: FloatArray
    modal_mass_before_normalization: FloatArray
    residuals: FloatArray
    mass_norm_errors: FloatArray
    mass_orthogonality_error: float
    stiffness_orthogonality_error: float
    near_repeated: tuple[bool, ...]
    relative_frequency_gaps: tuple[float | None, ...]
    zero_eigenvalue_count: int
    eigenvalue_tolerance: float
    candidate_count: int


def _relative_symmetry(matrix: FloatArray) -> float:
    return float(
        np.linalg.norm(matrix - matrix.T, ord=np.inf)
        / max(float(np.linalg.norm(matrix, ord=np.inf)), 1.0)
    )


def solve_symmetric_modes(
    stiffness: FloatArray,
    mass: FloatArray,
    *,
    target_modes: int,
    candidate_count: int | None = None,
    near_root_relative_gap: float = 1.0e-3,
) -> ModalResult:
    K = np.asarray(stiffness, dtype=float)
    M = np.asarray(mass, dtype=float)
    if K.ndim != 2 or K.shape[0] != K.shape[1] or M.shape != K.shape:
        raise ValueError("K and M must be square matrices with identical dimensions")
    if target_modes <= 0 or target_modes > K.shape[0]:
        raise ValueError("Invalid target mode count")
    if _relative_symmetry(K) > 1.0e-12 or _relative_symmetry(M) > 1.0e-12:
        raise ValueError("K and M must be symmetric")
    cholesky((M + M.T) / 2.0, lower=True, check_finite=True)
    requested = min(K.shape[0], candidate_count or max(target_modes + 5, target_modes))
    if requested < target_modes:
        raise ValueError("Candidate count must be at least target mode count")
    values, vectors = eigh(
        (K + K.T) / 2.0,
        (M + M.T) / 2.0,
        subset_by_index=(0, requested - 1),
        driver="gvx",
        check_finite=True,
    )
    spectral_scale = max(float(np.max(np.abs(values))), np.finfo(float).tiny)
    tolerance = max(K.shape[0] * np.finfo(float).eps, 1.0e-12) * spectral_scale
    negative = values < -tolerance
    if np.any(negative):
        raise np.linalg.LinAlgError(f"Unexplained negative eigenvalues: {values[negative].tolist()}")
    positive_indices = np.flatnonzero(values > tolerance)
    if len(positive_indices) < target_modes:
        raise np.linalg.LinAlgError("Insufficient positive physical eigenvalues")
    selected = positive_indices[:target_modes]
    eigenvalues = values[selected].copy()
    modes = vectors[:, selected].copy()
    modal_mass_before = np.asarray([
        float(modes[:, index] @ M @ modes[:, index]) for index in range(target_modes)
    ])
    for index in range(target_modes):
        norm = float(np.sqrt(modal_mass_before[index]))
        modes[:, index] /= norm
    frequencies = np.sqrt(eigenvalues) / (2.0 * np.pi)
    gaps: list[float | None] = []
    near = []
    for index, frequency in enumerate(frequencies):
        neighbors = []
        if index:
            neighbors.append(abs(frequency - frequencies[index - 1]) / max(frequency, frequencies[index - 1]))
        if index + 1 < len(frequencies):
            neighbors.append(abs(frequencies[index + 1] - frequency) / max(frequency, frequencies[index + 1]))
        gap = min(neighbors) if neighbors else None
        gaps.append(float(gap) if gap is not None else None)
        near.append(bool(gap is not None and gap < near_root_relative_gap))
    for index in range(target_modes):
        if not near[index]:
            pivot = int(np.argmax(np.abs(modes[:, index])))
            if modes[pivot, index] < 0.0:
                modes[:, index] *= -1.0
    residuals = np.asarray([
        np.linalg.norm(K @ modes[:, i] - eigenvalues[i] * M @ modes[:, i])
        / max(
            np.linalg.norm(K @ modes[:, i])
            + abs(eigenvalues[i]) * np.linalg.norm(M @ modes[:, i]),
            np.finfo(float).tiny,
        )
        for i in range(target_modes)
    ])
    mass_gram = modes.T @ M @ modes
    stiffness_gram = modes.T @ K @ modes
    expected_stiffness = np.diag(eigenvalues)
    return ModalResult(
        eigenvalues=eigenvalues,
        circular_frequencies_rad_s=np.sqrt(eigenvalues),
        frequencies_hz=frequencies,
        modes=modes,
        modal_mass_before_normalization=modal_mass_before,
        residuals=residuals,
        mass_norm_errors=np.abs(np.diag(mass_gram) - 1.0),
        mass_orthogonality_error=float(np.max(np.abs(mass_gram - np.eye(target_modes)))),
        stiffness_orthogonality_error=float(
            np.linalg.norm(stiffness_gram - expected_stiffness, ord=np.inf)
            / max(float(np.linalg.norm(expected_stiffness, ord=np.inf)), 1.0)
        ),
        near_repeated=tuple(near),
        relative_frequency_gaps=tuple(gaps),
        zero_eigenvalue_count=int(np.count_nonzero(np.abs(values) <= tolerance)),
        eigenvalue_tolerance=tolerance,
        candidate_count=requested,
    )


def effective_modal_mass(mode: FloatArray, mass: FloatArray, influence: FloatArray) -> float:
    phi = np.asarray(mode, dtype=float)
    M = np.asarray(mass, dtype=float)
    r = np.asarray(influence, dtype=float)
    denominator = float(phi @ M @ phi)
    if not np.isfinite(denominator) or denominator <= 0.0:
        raise ValueError("Modal mass denominator must be positive")
    participation = float(phi @ M @ r)
    return participation**2 / denominator


def modal_assurance_criterion(
    first: FloatArray, second: FloatArray, mass: FloatArray | None = None
) -> float:
    left = np.asarray(first, dtype=float)
    right = np.asarray(second, dtype=float)
    metric = np.eye(len(left)) if mass is None else np.asarray(mass, dtype=float)
    numerator = float(left @ metric @ right) ** 2
    denominator = float(left @ metric @ left) * float(right @ metric @ right)
    if denominator <= 0.0:
        raise ValueError("MAC vectors must have positive metric norms")
    return numerator / denominator


def subspace_principal_angles(
    first: FloatArray, second: FloatArray, mass: FloatArray
) -> FloatArray:
    M = np.asarray(mass, dtype=float)

    def orthonormalize(vectors: FloatArray) -> FloatArray:
        gram = vectors.T @ M @ vectors
        root = cholesky((gram + gram.T) / 2.0, lower=False)
        return solve_triangular(root.T, vectors.T, lower=True).T

    left = orthonormalize(np.asarray(first, dtype=float))
    right = orthonormalize(np.asarray(second, dtype=float))
    singular = np.clip(svdvals(left.T @ M @ right), 0.0, 1.0)
    return np.arccos(singular)
