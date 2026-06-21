from __future__ import annotations

import math
from pathlib import Path

import pytest

from bridge.sections import CHSSection, load_chs_catalogue


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_chs_properties_match_closed_form_equations() -> None:
    section = CHSSection.from_dimensions("test", 0.3, 0.012)
    inner = 0.3 - 2.0 * 0.012
    expected_area = math.pi * (0.3**2 - inner**2) / 4.0
    expected_inertia = math.pi * (0.3**4 - inner**4) / 64.0
    assert section.A_m2 == pytest.approx(expected_area, rel=1.0e-14)
    assert section.Iy_m4 == pytest.approx(expected_inertia, rel=1.0e-14)
    assert section.Iz_m4 == pytest.approx(expected_inertia, rel=1.0e-14)
    assert section.J_m4 == pytest.approx(2.0 * expected_inertia, rel=1.0e-14)
    assert section.Wy_m3 == pytest.approx(expected_inertia / 0.15, rel=1.0e-14)
    assert section.Wz_m3 == pytest.approx(expected_inertia / 0.15, rel=1.0e-14)
    assert section.iy_m == pytest.approx(math.sqrt(expected_inertia / expected_area))
    assert section.iz_m == pytest.approx(section.iy_m)
    assert section.Imin_m4 == pytest.approx(expected_inertia)


def test_all_computational_candidates_pass_independent_property_validation() -> None:
    catalogue = load_chs_catalogue(PROJECT_ROOT / "data" / "chs_candidates.csv")
    assert len(catalogue) == 98
    assert catalogue[0].section_id == "CHS-60x4"
    assert catalogue[-1].section_id == "CHS-480x20"
    assert all(
        section.catalog_status == "computational_candidate_not_verified_standard"
        for section in catalogue
    )


def test_chs_rejects_invalid_dimensions() -> None:
    with pytest.raises(ValueError, match="D > 2t"):
        CHSSection.from_dimensions("invalid", 0.02, 0.01)
