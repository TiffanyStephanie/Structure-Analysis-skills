"""Generate phase-1 model audit artifacts without structural analysis."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bridge.config import ConfigurationError, load_project_inputs
from bridge.model import AuditResult, ModelAuditError, audit_model

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL_PATH = PROJECT_ROOT / "data" / "model.json"
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "data" / "analysis_config.yaml"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "results"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git_commit() -> str | None:
    completed = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )
    return completed.stdout.strip() if completed.returncode == 0 else None


def _git_working_tree_dirty() -> bool | None:
    completed = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )
    return bool(completed.stdout.strip()) if completed.returncode == 0 else None


def _write_csv(path: Path, result: AuditResult) -> None:
    fieldnames = list(result.member_records[0])
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(result.member_records)


def _set_equal_2d(ax: Any, first: list[float], second: list[float]) -> None:
    first_mid = (min(first) + max(first)) / 2.0
    second_mid = (min(second) + max(second)) / 2.0
    radius = max(max(first) - min(first), max(second) - min(second)) / 2.0 + 0.5
    ax.set_xlim(first_mid - radius, first_mid + radius)
    ax.set_ylim(second_mid - radius, second_mid + radius)
    ax.set_aspect("equal", adjustable="box")


def _plot_views(model: dict[str, Any], output_dir: Path) -> list[str]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    coordinates = {node["id"]: node["xyz"] for node in model["nodes"]}
    colors = {"FRAME3D": "#d62728", "TRUSS3D": "#1f77b4"}
    outputs: list[str] = []

    figure = plt.figure(figsize=(12, 8))
    axis = figure.add_subplot(111, projection="3d")
    for element in model["elements"]:
        p1, p2 = coordinates[element["n1"]], coordinates[element["n2"]]
        axis.plot(
            [p1[0], p2[0]],
            [p1[2], p2[2]],
            [p1[1], p2[1]],
            color=colors[element["element_family"]],
            linewidth=1.2,
        )
        midpoint = [(p1[index] + p2[index]) / 2.0 for index in range(3)]
        axis.text(midpoint[0], midpoint[2], midpoint[1], str(element["id"]), fontsize=5)
    for node_id, point in coordinates.items():
        axis.scatter(point[0], point[2], point[1], color="black", s=8)
        axis.text(point[0], point[2], point[1], f"N{node_id}", fontsize=6)
    axis.set_xlabel("X longitudinal (m)")
    axis.set_ylabel("Z transverse (m)")
    axis.set_zlabel("Y vertical (m)")
    axis.set_title("Model audit — isometric")
    axis.set_box_aspect((24, 6, 4))
    figure.tight_layout()
    isometric_path = output_dir / "model_isometric.png"
    figure.savefig(isometric_path, dpi=180)
    plt.close(figure)
    outputs.append(isometric_path.name)

    projections = {
        "xy": (0, 1, "X longitudinal (m)", "Y vertical (m)"),
        "xz": (0, 2, "X longitudinal (m)", "Z transverse (m)"),
        "yz": (2, 1, "Z transverse (m)", "Y vertical (m)"),
    }
    for name, (first_index, second_index, first_label, second_label) in projections.items():
        figure, axis = plt.subplots(figsize=(13, 7))
        for element in model["elements"]:
            p1, p2 = coordinates[element["n1"]], coordinates[element["n2"]]
            axis.plot(
                [p1[first_index], p2[first_index]],
                [p1[second_index], p2[second_index]],
                color=colors[element["element_family"]],
                linewidth=1.2,
            )
            midpoint = [
                (p1[first_index] + p2[first_index]) / 2.0,
                (p1[second_index] + p2[second_index]) / 2.0,
            ]
            axis.text(*midpoint, str(element["id"]), fontsize=5)
        for node_id, point in coordinates.items():
            axis.scatter(point[first_index], point[second_index], color="black", s=8)
            axis.text(
                point[first_index],
                point[second_index],
                f"N{node_id}",
                fontsize=6,
            )
        _set_equal_2d(
            axis,
            [point[first_index] for point in coordinates.values()],
            [point[second_index] for point in coordinates.values()],
        )
        axis.set_xlabel(first_label)
        axis.set_ylabel(second_label)
        axis.set_title(f"Model audit — {name.upper()} projection")
        axis.grid(alpha=0.25)
        figure.tight_layout()
        path = output_dir / f"model_{name}.png"
        figure.savefig(path, dpi=180)
        plt.close(figure)
        outputs.append(path.name)
    return outputs


def _write_markdown(path: Path, report: dict[str, Any]) -> None:
    summary = report["summary"]
    lines = [
        "# 阶段1模型审计报告",
        "",
        f"- 状态：{report['status']}",
        f"- 节点：{summary['node_count']}",
        f"- 单元：{summary['element_count']}",
        f"- FRAME3D：{summary['element_family_counts']['FRAME3D']}",
        f"- TRUSS3D：{summary['element_family_counts']['TRUSS3D']}",
        f"- 总杆长：{summary['total_member_length_m']:.10f} m",
        f"- 设计组：{summary['design_group_count']}",
        "",
        "## 不变量",
        "",
    ]
    lines.extend(
        f"- {name}: {'PASS' if check['passed'] else 'FAIL'}"
        for name, check in report["checks"].items()
    )
    lines.extend(["", "## 构件分组", ""])
    lines.extend(
        f"- {name}: {group['count']} 根 — {group['element_ids']}"
        for name, group in report["design_groups"].items()
    )
    lines.extend(["", "本报告仅审计模型与构件分组，不包含有限元求解。", ""])
    path.write_text("\n".join(lines), encoding="utf-8")


def generate_audit_artifacts(
    model_path: Path = DEFAULT_MODEL_PATH,
    config_path: Path = DEFAULT_CONFIG_PATH,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> AuditResult:
    """Audit authoritative inputs and write all phase-1 deliverables after they pass."""

    inputs = load_project_inputs(model_path, config_path)
    result = audit_model(inputs.model, inputs.analysis)
    output_dir.mkdir(parents=True, exist_ok=True)
    image_names = _plot_views(inputs.model, output_dir)
    csv_path = output_dir / "member_groups.csv"
    _write_csv(csv_path, result)

    report = dict(result.report)
    report["provenance"] = {
        "generated_utc": datetime.now(UTC).isoformat(),
        "git_base_commit": _git_commit(),
        "git_working_tree_dirty": _git_working_tree_dirty(),
        "model_path": str(model_path.resolve()),
        "model_sha256": _sha256(model_path),
        "analysis_config_path": str(config_path.resolve()),
        "analysis_config_sha256": _sha256(config_path),
    }
    report["artifacts"] = {
        "member_groups_csv": csv_path.name,
        "diagnostic_images": image_names,
        "human_report": "model_audit.md",
    }
    json_path = output_dir / "model_audit.json"
    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    _write_markdown(output_dir / "model_audit.md", report)
    return AuditResult(report=report, member_records=result.member_records)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Audit the authoritative bridge model.")
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL_PATH)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_DIR)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = generate_audit_artifacts(args.model, args.config, args.output)
    except (ConfigurationError, ModelAuditError) as exc:
        print(f"Model audit failed: {exc}")
        return 2
    summary = result.report["summary"]
    print(
        "Model audit passed: "
        f"{summary['node_count']} nodes, {summary['element_count']} elements, "
        f"{summary['design_group_count']} design groups"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
