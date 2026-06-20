"""Read and minimally validate the authoritative project input files."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


EXPECTED_UNITS = {
    "length": "m",
    "force": "N",
    "mass": "kg",
    "stress": "Pa",
}


class ConfigurationError(ValueError):
    """Raised when an authoritative input file is missing or inconsistent."""


@dataclass(frozen=True)
class ProjectInputs:
    """Raw model and analysis configuration loaded from disk."""

    model: dict[str, Any]
    analysis: dict[str, Any]
    model_path: Path
    analysis_path: Path

    @property
    def node_count(self) -> int:
        return len(self.model["nodes"])

    @property
    def element_count(self) -> int:
        return len(self.model["elements"])


def _load_json(path: Path) -> dict[str, Any]:
    try:
        with path.open(encoding="utf-8") as stream:
            document = json.load(stream)
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigurationError(f"Cannot read JSON configuration {path}: {exc}") from exc
    if not isinstance(document, dict):
        raise ConfigurationError(f"JSON root must be an object: {path}")
    return document


def _load_yaml(path: Path) -> dict[str, Any]:
    try:
        with path.open(encoding="utf-8") as stream:
            document = yaml.safe_load(stream)
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigurationError(f"Cannot read YAML configuration {path}: {exc}") from exc
    if not isinstance(document, dict):
        raise ConfigurationError(f"YAML root must be a mapping: {path}")
    return document


def _require_mapping(document: dict[str, Any], key: str, source: Path) -> dict[str, Any]:
    value = document.get(key)
    if not isinstance(value, dict):
        raise ConfigurationError(f"Expected mapping '{key}' in {source}")
    return value


def validate_units(model: dict[str, Any], analysis: dict[str, Any]) -> None:
    """Require both authoritative inputs to declare the project's SI units."""

    metadata = _require_mapping(model, "metadata", Path("model.json"))
    model_units = _require_mapping(metadata, "units", Path("model.json"))
    analysis_units = _require_mapping(analysis, "units", Path("analysis_config.yaml"))
    if model_units != EXPECTED_UNITS:
        raise ConfigurationError(
            f"model.json units must be {EXPECTED_UNITS}, found {model_units}"
        )
    if analysis_units != EXPECTED_UNITS:
        raise ConfigurationError(
            f"analysis_config.yaml units must be {EXPECTED_UNITS}, found {analysis_units}"
        )


def load_project_inputs(
    model_path: str | Path = "data/model.json",
    analysis_path: str | Path = "data/analysis_config.yaml",
) -> ProjectInputs:
    """Load the model and analysis settings without performing structural analysis."""

    resolved_model = Path(model_path)
    resolved_analysis = Path(analysis_path)
    model = _load_json(resolved_model)
    analysis = _load_yaml(resolved_analysis)
    validate_units(model, analysis)
    return ProjectInputs(model, analysis, resolved_model, resolved_analysis)

