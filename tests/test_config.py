from __future__ import annotations

import copy
from pathlib import Path

import pytest

from bridge.config import ConfigurationError, EXPECTED_UNITS, load_project_inputs, validate_units


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = PROJECT_ROOT / "data" / "model.json"
ANALYSIS_PATH = PROJECT_ROOT / "data" / "analysis_config.yaml"


@pytest.fixture(scope="module")
def inputs():
    return load_project_inputs(MODEL_PATH, ANALYSIS_PATH)


def test_authoritative_model_counts(inputs) -> None:
    assert inputs.node_count == 29
    assert inputs.element_count == 97


def test_authoritative_inputs_use_expected_si_units(inputs) -> None:
    assert inputs.model["metadata"]["units"] == EXPECTED_UNITS
    assert inputs.analysis["units"] == EXPECTED_UNITS


def test_unit_check_rejects_inconsistent_units(inputs) -> None:
    altered_analysis = copy.deepcopy(inputs.analysis)
    altered_analysis["units"]["force"] = "kN"
    with pytest.raises(ConfigurationError, match="units must be"):
        validate_units(inputs.model, altered_analysis)

