"""Command-line entry point for stage 0 configuration checks."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from bridge.config import ConfigurationError, load_project_inputs
from bridge.logging_config import configure_logging

LOGGER = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL_PATH = PROJECT_ROOT / "data" / "model.json"
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "data" / "analysis_config.yaml"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nianyuwan-bridge",
        description="Read and report the authoritative bridge configuration.",
    )
    parser.add_argument(
        "--model",
        help=f"Path to model JSON (default: {DEFAULT_MODEL_PATH})",
    )
    parser.add_argument(
        "--config",
        help=f"Path to analysis YAML (default: {DEFAULT_CONFIG_PATH})",
    )
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging")
    return parser


def _resolve_input_path(value: str | None, default: Path, option: str) -> Path:
    path = Path(value) if value is not None else default
    if not path.is_file():
        raise ConfigurationError(
            f"{option} file not found: {path}. Provide an existing file with {option}."
        )
    return path


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    configure_logging(args.verbose)
    try:
        model_path = _resolve_input_path(args.model, DEFAULT_MODEL_PATH, "--model")
        config_path = _resolve_input_path(args.config, DEFAULT_CONFIG_PATH, "--config")
        inputs = load_project_inputs(model_path, config_path)
    except ConfigurationError as exc:
        print(f"Configuration check failed: {exc}", file=sys.stderr)
        return 2

    project = inputs.analysis.get("project", {})
    print(f"project: {project.get('name', 'unknown')}")
    print(f"structural_system: {project.get('structural_system', 'unknown')}")
    print(f"nodes: {inputs.node_count}")
    print(f"elements: {inputs.element_count}")
    print("units: SI (m, N, kg, Pa)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
