from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from bridge.task2_baseline import load_task2_baseline, load_task2_config


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = PROJECT_ROOT / "data/task2_optimization.yaml"


@pytest.fixture(scope="module")
def baseline():
    return load_task2_baseline(PROJECT_ROOT, CONFIG_PATH)


def test_baseline_reads_formal_task1_audit_and_git_provenance(baseline) -> None:
    assert baseline.source_tag == "task1-baseline-m1"
    assert len(baseline.source_commit) == 40
    assert baseline.baseline_mass_kg == pytest.approx(3697.3522012636263)
    assert baseline.reference_iterations == 9
    assert baseline.reference_max_abs_UY_m == pytest.approx(0.045558043895423984)
    assert baseline.reference_max_strength_utilization == pytest.approx(0.8936567313465552)
    assert baseline.reference_max_stability_utilization == pytest.approx(0.9958726099625066)


def test_baseline_has_frozen_counts_groups_and_section_vector(baseline) -> None:
    assert len(baseline.active_member_ids) == 94
    assert len(baseline.design_groups) == 26
    assert len(baseline.section_assignments) == 26
    assert baseline.active_member_ids == frozenset(set(range(1, 98)) - {62, 68, 93})
    assert len({member for group in baseline.design_groups for member in group.member_ids}) == 94
    assert tuple(item.group_id for item in baseline.section_assignments) == tuple(
        sorted(item.group_id for item in baseline.section_assignments)
    )


def test_baseline_families_are_74_frame_and_20_truss(baseline) -> None:
    families = [family for _, family in baseline.element_families]
    assert families.count("FRAME3D") == 74
    assert families.count("TRUSS3D") == 20


def test_task2_config_contains_no_manually_copied_hashes() -> None:
    config = load_task2_config(CONFIG_PATH)

    def keys(value):
        if isinstance(value, dict):
            yield from value
            for child in value.values():
                yield from keys(child)
        elif isinstance(value, list):
            for child in value:
                yield from keys(child)

    assert not any("hash" in str(key).lower() for key in keys(config))
    assert config["sensitivity"]["K_1_2_is_hard_constraint"] is False
    assert config["search"]["topology_optimization_enabled"] is False
    assert config["numerical_tolerances"]["force_balance_relative"] == 1.0e-10
    assert config["numerical_tolerances"]["moment_balance_relative"] == 1.0e-10


def test_baseline_is_deeply_immutable(baseline) -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        baseline.baseline_mass_kg = 1.0
    with pytest.raises(AttributeError):
        baseline.active_member_ids.add(62)
    assert isinstance(baseline.design_groups, tuple)
    assert all(isinstance(group.member_ids, tuple) for group in baseline.design_groups)
