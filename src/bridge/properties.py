"""Material and section properties used by finite-element kernels."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Material:
    E: float
    nu: float
    rho: float
    name: str = "unnamed"

    @property
    def G(self) -> float:
        return self.E / (2.0 * (1.0 + self.nu))


@dataclass(frozen=True)
class Section:
    A: float
    Iy: float
    Iz: float
    J: float
    name: str = "unnamed"
    debug_only: bool = True

    def __post_init__(self) -> None:
        if min(self.A, self.Iy, self.Iz, self.J) <= 0.0:
            raise ValueError("Section properties must all be positive")
