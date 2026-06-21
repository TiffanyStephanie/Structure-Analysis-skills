"""Validated circular hollow-section properties for course-level design."""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path

from bridge.properties import Section


@dataclass(frozen=True)
class CHSSection:
    """A computational CHS candidate; not a verified commercial catalogue section."""

    section_id: str
    D_m: float
    t_m: float
    A_m2: float
    Iy_m4: float
    Iz_m4: float
    J_m4: float
    Wy_m3: float
    Wz_m3: float
    mass_kg_per_m: float
    catalog_status: str = "computational_candidate_not_verified_standard"

    def __post_init__(self) -> None:
        values = (
            self.D_m,
            self.t_m,
            self.A_m2,
            self.Iy_m4,
            self.Iz_m4,
            self.J_m4,
            self.Wy_m3,
            self.Wz_m3,
            self.mass_kg_per_m,
        )
        if not all(math.isfinite(value) and value > 0.0 for value in values):
            raise ValueError(f"CHS properties must be finite and positive: {self.section_id}")
        if self.D_m <= 2.0 * self.t_m:
            raise ValueError(f"CHS outside diameter must exceed twice its thickness: {self.section_id}")

    @classmethod
    def from_dimensions(
        cls,
        section_id: str,
        D_m: float,
        t_m: float,
        *,
        rho_kg_m3: float = 7850.0,
    ) -> CHSSection:
        if D_m <= 0.0 or t_m <= 0.0 or D_m <= 2.0 * t_m:
            raise ValueError("CHS dimensions require D > 2t > 0")
        inner = D_m - 2.0 * t_m
        area = math.pi * (D_m**2 - inner**2) / 4.0
        inertia = math.pi * (D_m**4 - inner**4) / 64.0
        return cls(
            section_id=section_id,
            D_m=D_m,
            t_m=t_m,
            A_m2=area,
            Iy_m4=inertia,
            Iz_m4=inertia,
            J_m4=2.0 * inertia,
            Wy_m3=inertia / (D_m / 2.0),
            Wz_m3=inertia / (D_m / 2.0),
            mass_kg_per_m=rho_kg_m3 * area,
        )

    @property
    def iy_m(self) -> float:
        return math.sqrt(self.Iy_m4 / self.A_m2)

    @property
    def iz_m(self) -> float:
        return math.sqrt(self.Iz_m4 / self.A_m2)

    @property
    def Imin_m4(self) -> float:
        return min(self.Iy_m4, self.Iz_m4)

    def kernel_section(self) -> Section:
        return Section(
            A=self.A_m2,
            Iy=self.Iy_m4,
            Iz=self.Iz_m4,
            J=self.J_m4,
            name=self.section_id,
            debug_only=False,
        )


def load_chs_catalogue(path: str | Path, *, rho_kg_m3: float = 7850.0) -> tuple[CHSSection, ...]:
    """Read candidates and independently verify every tabulated property."""

    sections: list[CHSSection] = []
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            calculated = CHSSection.from_dimensions(
                row["section_id"],
                float(row["D_mm"]) / 1000.0,
                float(row["t_mm"]) / 1000.0,
                rho_kg_m3=rho_kg_m3,
            )
            tabulated = {
                "A_m2": float(row["A_m2"]),
                "Iy_m4": float(row["Iy_m4"]),
                "Iz_m4": float(row["Iz_m4"]),
                "J_m4": float(row["J_m4"]),
                "Wy_m3": float(row["Wy_m3"]),
                "Wz_m3": float(row["Wz_m3"]),
                "mass_kg_per_m": float(row["mass_kg_per_m"]),
            }
            for name, value in tabulated.items():
                expected = getattr(calculated, name)
                if not math.isclose(value, expected, rel_tol=1.0e-10, abs_tol=1.0e-14):
                    raise ValueError(
                        f"Invalid {name} for {calculated.section_id}: "
                        f"expected {expected}, found {value}"
                    )
            sections.append(
                CHSSection(
                    **{
                        **calculated.__dict__,
                        **tabulated,
                        "catalog_status": row["catalog_status"],
                    }
                )
            )
    if not sections or len({section.section_id for section in sections}) != len(sections):
        raise ValueError("CHS catalogue must be non-empty with unique section IDs")
    return tuple(sections)
