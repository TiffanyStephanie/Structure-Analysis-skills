"""Final delivery figures generated only from frozen model/result artifacts."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import numpy as np

from bridge.model_variant import load_effective_model

FIGURE_DIR = Path("results/final/figures")
DELETED_MEMBERS = {17, 19, 22, 24, 41, 43, 46, 48}
M_TASK1 = 3697.3522012636263
M_TOPOLOGY = 3313.8659282334884
REDUCTION_PERCENT = 10.371916223258163
CLASS_LABELS = {
    "竖向整体弯曲": "vertical global bending",
    "纵向主导的弯曲耦合模态": "longitudinal bending-coupled",
    "弯扭耦合": "bending-torsion coupled",
    "整体扭转": "global torsion",
    "横向整体弯曲": "lateral global bending",
    "局部构件振动": "local member mode",
}


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _load_final_model(root: Path) -> dict[str, Any]:
    model = load_effective_model(root / "data/model.json", root / "data/model_variants/m1.json")
    model["elements"] = [element for element in model["elements"] if int(element["id"]) not in DELETED_MEMBERS]
    return model


def _coords(model: dict[str, Any]) -> dict[int, np.ndarray]:
    return {int(node["id"]): np.asarray(node["xyz"], dtype=float) for node in model["nodes"]}


def _axis_limits(model: dict[str, Any]) -> dict[str, tuple[float, float]]:
    coordinates = list(_coords(model).values())
    limits = {}
    for name, index in (("X", 0), ("Y", 1), ("Z", 2)):
        values = [point[index] for point in coordinates]
        padding = max(max(values) - min(values), 1.0) * 0.05
        limits[name] = (min(values) - padding, max(values) + padding)
    return limits


def _style(element: dict[str, Any]) -> dict[str, Any]:
    if element["element_family"] == "FRAME3D":
        return {"color": "#c62828", "linestyle": "-", "linewidth": 1.3}
    return {"color": "#1565c0", "linestyle": "--", "linewidth": 1.2}


def _plot_model_3d(axis: Any, model: dict[str, Any], *, alpha: float = 1.0) -> None:
    coordinates = _coords(model)
    for element in model["elements"]:
        p1 = coordinates[int(element["n1"])]
        p2 = coordinates[int(element["n2"])]
        style = _style(element)
        axis.plot(
            [p1[0], p2[0]], [p1[2], p2[2]], [p1[1], p2[1]],
            color=style["color"], linestyle=style["linestyle"],
            linewidth=style["linewidth"], alpha=alpha,
        )
    axis.set_xlabel("X / m")
    axis.set_ylabel("Z / m")
    axis.set_zlabel("Y / m")
    axis.set_box_aspect((24, 6, 4))
    axis.view_init(elev=22, azim=-55)


def _plot_model_xz(axis: Any, model: dict[str, Any], *, alpha: float = 1.0) -> None:
    coordinates = _coords(model)
    for element in model["elements"]:
        p1 = coordinates[int(element["n1"])]
        p2 = coordinates[int(element["n2"])]
        style = _style(element)
        axis.plot(
            [p1[0], p2[0]], [p1[2], p2[2]],
            color=style["color"], linestyle=style["linestyle"],
            linewidth=style["linewidth"], alpha=alpha,
        )
    axis.set_xlabel("X / m")
    axis.set_ylabel("Z / m")
    axis.set_aspect("equal", adjustable="box")
    axis.grid(alpha=0.2)


def _apply_limits_3d(axis: Any, limits: dict[str, tuple[float, float]]) -> None:
    axis.set_xlim(*limits["X"])
    axis.set_ylim(*limits["Z"])
    axis.set_zlim(*limits["Y"])


def _apply_limits_xz(axis: Any, limits: dict[str, tuple[float, float]]) -> None:
    axis.set_xlim(*limits["X"])
    axis.set_ylim(*limits["Z"])


def _save_topology_comparison(root: Path, m1: dict[str, Any], final: dict[str, Any]) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    limits = _axis_limits(m1)
    output = root / FIGURE_DIR
    figure = plt.figure(figsize=(14, 6))
    left = figure.add_subplot(121, projection="3d")
    right = figure.add_subplot(122, projection="3d")
    _plot_model_3d(left, m1)
    _plot_model_3d(right, final)
    _apply_limits_3d(left, limits)
    _apply_limits_3d(right, limits)
    left.set_title(f"M1 baseline: 94 members, {M_TASK1:.1f} kg")
    right.set_title(f"Final topology: 86 members, {M_TOPOLOGY:.1f} kg\\nReduction {REDUCTION_PERCENT:.6f}%")
    figure.suptitle("Topology comparison (FRAME3D solid red, TRUSS3D dashed blue)")
    figure.tight_layout()
    figure.savefig(output / "topology_comparison_isometric.png", dpi=200)
    plt.close(figure)

    figure, axes = plt.subplots(1, 2, figsize=(14, 5))
    _plot_model_xz(axes[0], m1)
    _plot_model_xz(axes[1], final)
    _apply_limits_xz(axes[0], limits)
    _apply_limits_xz(axes[1], limits)
    axes[0].set_title(f"M1 baseline: 94 members, {M_TASK1:.1f} kg")
    axes[1].set_title(f"Final topology: 86 members, {M_TOPOLOGY:.1f} kg; reduction {REDUCTION_PERCENT:.6f}%")
    figure.suptitle("XZ topology comparison")
    figure.tight_layout()
    figure.savefig(output / "topology_comparison_xz.png", dpi=200)
    plt.close(figure)


def _save_deleted_highlight(root: Path, m1: dict[str, Any]) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    coordinates = _coords(m1)
    output = root / FIGURE_DIR
    figure = plt.figure(figsize=(12, 8))
    axis = figure.add_subplot(111, projection="3d")
    for element in m1["elements"]:
        p1 = coordinates[int(element["n1"])]
        p2 = coordinates[int(element["n2"])]
        member_id = int(element["id"])
        if member_id in DELETED_MEMBERS:
            color, linewidth, alpha = "#ff6f00", 3.2, 1.0
            midpoint = (p1 + p2) / 2.0
            axis.text(midpoint[0], midpoint[2], midpoint[1], str(member_id), fontsize=8, color="#bf360c")
        else:
            color, linewidth, alpha = "#b0bec5", 0.9, 0.45
        axis.plot([p1[0], p2[0]], [p1[2], p2[2]], [p1[1], p2[1]], color=color, linewidth=linewidth, alpha=alpha)
    _apply_limits_3d(axis, _axis_limits(m1))
    axis.set_title("Deleted members RED_XZ_01 + RED_XZ_03: 17,19,22,24,41,43,46,48")
    axis.set_xlabel("X / m")
    axis.set_ylabel("Z / m")
    axis.set_zlabel("Y / m")
    axis.set_box_aspect((24, 6, 4))
    axis.view_init(elev=22, azim=-55)
    figure.tight_layout()
    figure.savefig(output / "deleted_members_highlight.png", dpi=220)
    plt.close(figure)


def _save_mass_comparison(root: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    output = root / FIGURE_DIR
    figure, axis = plt.subplots(figsize=(7, 5))
    bars = axis.bar(["Task 1 baseline", "Task 2 final"], [M_TASK1, M_TOPOLOGY], color=["#78909c", "#2e7d32"])
    for bar, value in zip(bars, [M_TASK1, M_TOPOLOGY], strict=True):
        axis.text(bar.get_x() + bar.get_width() / 2.0, value + 25, f"{value:.3f} kg", ha="center")
    axis.text(0.5, max(M_TASK1, M_TOPOLOGY) * 0.86, f"Reduction = {REDUCTION_PERCENT:.6f}%", ha="center")
    axis.set_ylabel("theoretical member steel mass / kg")
    axis.set_title("Task 1 vs optimized topology mass")
    axis.grid(axis="y", alpha=0.25)
    figure.tight_layout()
    figure.savefig(output / "mass_comparison.png", dpi=220)
    plt.close(figure)


def _save_frequency_plot(root: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    output = root / FIGURE_DIR
    classifications = _read_csv(root / "results/task3/final_mode_classification.csv")
    modes = [int(row["mode"]) for row in classifications]
    frequencies = [float(row["frequency_hz"]) for row in classifications]
    labels = [CLASS_LABELS.get(row["primary_classification"], row["primary_classification"]) for row in classifications]
    figure, axis = plt.subplots(figsize=(9, 5))
    bars = axis.bar([str(mode) for mode in modes], frequencies, color="#5e35b1")
    for bar, value in zip(bars, frequencies, strict=True):
        axis.text(bar.get_x() + bar.get_width() / 2.0, value + 0.08, f"{value:.3f}", ha="center")
    axis.set_xlabel("mode")
    axis.set_ylabel("frequency / Hz")
    axis.set_title("Final structure first five natural frequencies")
    axis.text(0.02, 0.96, "\\n".join(f"Mode {m}: {label}" for m, label in zip(modes, labels, strict=True)),
              transform=axis.transAxes, va="top", fontsize=8)
    axis.set_ylim(0.0, max(frequencies) * 1.25)
    axis.grid(axis="y", alpha=0.25)
    figure.tight_layout()
    figure.savefig(output / "final_modal_frequencies.png", dpi=220)
    plt.close(figure)


def _save_mode_figures(root: Path, final_model: dict[str, Any]) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    output = root / FIGURE_DIR
    shapes = json.loads((root / "results/task3/modal_shapes.json").read_text(encoding="utf-8"))
    classifications = {int(row["mode"]): row for row in _read_csv(root / "results/task3/final_mode_classification.csv")}
    coordinates = _coords(final_model)
    limits = _axis_limits(final_model)
    span = max(limits["X"][1] - limits["X"][0], limits["Y"][1] - limits["Y"][0], limits["Z"][1] - limits["Z"][0])
    for mode in range(1, 6):
        shape = shapes[mode - 1]
        translations = {
            int(node_id): np.asarray([values["UX"], values["UY"], values["UZ"]], dtype=float)
            for node_id, values in shape["node_components"].items()
        }
        maximum = max(float(np.linalg.norm(value)) for value in translations.values())
        if maximum <= 0.0:
            raise RuntimeError(f"Mode {mode} has zero translation shape and cannot be plotted reliably")
        scale = span * 0.08 / maximum
        deformed = {node_id: coordinates[node_id] + scale * translations[node_id] for node_id in coordinates}
        figure = plt.figure(figsize=(11, 7))
        axis = figure.add_subplot(111, projection="3d")
        for element in final_model["elements"]:
            p1 = coordinates[int(element["n1"])]
            p2 = coordinates[int(element["n2"])]
            q1 = deformed[int(element["n1"])]
            q2 = deformed[int(element["n2"])]
            axis.plot([p1[0], p2[0]], [p1[2], p2[2]], [p1[1], p2[1]], color="#9e9e9e", linewidth=0.8, alpha=0.45)
            axis.plot([q1[0], q2[0]], [q1[2], q2[2]], [q1[1], q2[1]], color="#d81b60", linewidth=1.5)
        _apply_limits_3d(axis, limits)
        row = classifications[mode]
        label = CLASS_LABELS.get(row["primary_classification"], row["primary_classification"])
        axis.set_title(
            f"Mode {mode}: {float(row['frequency_hz']):.6f} Hz, {label}\\n"
            "Mode shape scaled for display only; not actual displacement"
        )
        axis.set_xlabel("X / m")
        axis.set_ylabel("Z / m")
        axis.set_zlabel("Y / m")
        axis.set_box_aspect((24, 6, 4))
        axis.view_init(elev=22, azim=-55)
        figure.tight_layout()
        figure.savefig(output / f"mode_{mode:02d}.png", dpi=220)
        plt.close(figure)


def _append_report_figures(root: Path) -> None:
    report_path = root / "docs/FINAL_PROJECT_REPORT.md"
    report = report_path.read_text(encoding="utf-8")
    marker = "## 10. 最终交付可视化"
    section = f"""
{marker}

以下图片均由冻结CSV/JSON和模型数据生成，未重新求解静力、优化或模态问题。

![Topology isometric comparison](../results/final/figures/topology_comparison_isometric.png)

![Topology XZ comparison](../results/final/figures/topology_comparison_xz.png)

![Deleted members highlight](../results/final/figures/deleted_members_highlight.png)

![Mass comparison](../results/final/figures/mass_comparison.png)

![Final modal frequencies](../results/final/figures/final_modal_frequencies.png)

![Mode 1](../results/final/figures/mode_01.png)

![Mode 2](../results/final/figures/mode_02.png)

![Mode 3](../results/final/figures/mode_03.png)

![Mode 4](../results/final/figures/mode_04.png)

![Mode 5](../results/final/figures/mode_05.png)
"""
    if marker in report:
        report = report[:report.index(marker)].rstrip() + "\n\n" + section
    else:
        report = report.rstrip() + "\n\n" + section
    report_path.write_text(report, encoding="utf-8")


def generate_final_visuals(project_root: str | Path) -> dict[str, Any]:
    root = Path(project_root).resolve()
    output = root / FIGURE_DIR
    output.mkdir(parents=True, exist_ok=True)
    m1 = load_effective_model(root / "data/model.json", root / "data/model_variants/m1.json")
    final = _load_final_model(root)
    _save_topology_comparison(root, m1, final)
    _save_deleted_highlight(root, m1)
    _save_mass_comparison(root)
    _save_frequency_plot(root)
    _save_mode_figures(root, final)
    _append_report_figures(root)
    figures = sorted(path.name for path in output.glob("*.png"))
    manifest = {
        "schema_version": 1,
        "figures": figures,
        "data_sources": {
            "topology": ["data/model.json", "data/model_variants/m1.json", "results/task2/final/final_active_members.csv"],
            "deleted_members": ["results/task2/final/final_deleted_members.csv", "data/model.json"],
            "mass": ["results/task1/final_audit.json", "results/task2/final/final_audit.json"],
            "frequencies": ["results/task3/modal_frequencies.csv", "results/task3/final_mode_classification.csv"],
            "mode_shapes": ["results/task3/modal_shapes.json", "results/task3/final_mode_classification.csv"],
        },
        "no_solver_rerun": True,
    }
    (output / "figure_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    generate_final_visuals(Path(__file__).resolve().parents[2])
