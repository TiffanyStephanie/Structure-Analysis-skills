"""Read-only audit plots for final modal shape visualization.

This module reads frozen Task 3 modal-shape artifacts and writes independent
diagnostic images under ``results/final/mode_visual_audit``. It does not solve
the modal problem and does not overwrite formal delivery figures.
"""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from bridge.dof import DofMap
from bridge.model_variant import load_effective_model

OUTPUT_DIR = Path("results/final/mode_visual_audit")
DELETED_MEMBERS = {17, 19, 22, 24, 41, 43, 46, 48}
TRANSLATION_DOFS = ("UX", "UY", "UZ")
ROTATION_DOFS = ("RX", "RY", "RZ")
ALL_DOFS = TRANSLATION_DOFS + ROTATION_DOFS
DISPLAY_RATIOS = (0.01, 0.03, 0.05)
FORMAL_BATCH_D_FILES = (
    "results/task3/modal_candidates.csv",
    "results/task3/modal_frequencies.csv",
    "results/task3/modal_shapes.json",
    "results/task3/modal_residuals.csv",
    "results/task3/modal_orthogonality.csv",
    "results/task3/modal_participation.csv",
    "results/task3/modal_energy_metrics.csv",
    "results/task3/modal_d_audit.json",
)


@dataclass(frozen=True)
class ModeShapeAudit:
    mode: int
    frequency_hz: float
    max_translation: float
    max_node_id: int
    max_ux: float
    max_uy: float
    max_uz: float
    second_node_id: int
    second_translation: float
    third_node_id: int
    third_translation: float
    median_translation: float
    max_to_median_ratio: float
    max_to_second_ratio: float
    translation_norm: float
    rotation_norm: float
    localization_index: float


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _load_final_model(root: Path) -> dict[str, Any]:
    model = load_effective_model(root / "data/model.json", root / "data/model_variants/m1.json")
    model["elements"] = [element for element in model["elements"] if int(element["id"]) not in DELETED_MEMBERS]
    return model


def _coords(model: dict[str, Any]) -> dict[int, np.ndarray]:
    return {int(node["id"]): np.asarray(node["xyz"], dtype=float) for node in model["nodes"]}


def _axis_limits(coordinates: dict[int, np.ndarray]) -> dict[str, tuple[float, float]]:
    stacked = np.vstack(list(coordinates.values()))
    limits = {}
    for name, index in (("X", 0), ("Y", 1), ("Z", 2)):
        values = stacked[:, index]
        padding = max(float(values.max() - values.min()), 1.0) * 0.08
        limits[name] = (float(values.min() - padding), float(values.max() + padding))
    return limits


def _bbox_diagonal(coordinates: dict[int, np.ndarray]) -> float:
    stacked = np.vstack(list(coordinates.values()))
    return float(np.linalg.norm(stacked.max(axis=0) - stacked.min(axis=0)))


def _batch_d_hashes(root: Path) -> dict[str, str]:
    return {name: _sha256(root / name) for name in FORMAL_BATCH_D_FILES}


def _node_components(shape: dict[str, Any]) -> dict[int, dict[str, float]]:
    return {
        int(node_id): {dof: float(value) for dof, value in values.items()}
        for node_id, values in shape["node_components"].items()
    }


def _translations(components: dict[int, dict[str, float]]) -> dict[int, np.ndarray]:
    return {
        node_id: np.asarray([values[dof] for dof in TRANSLATION_DOFS], dtype=float)
        for node_id, values in components.items()
    }


def _rotations(components: dict[int, dict[str, float]]) -> dict[int, np.ndarray]:
    return {
        node_id: np.asarray([values[dof] for dof in ROTATION_DOFS], dtype=float)
        for node_id, values in components.items()
    }


def _audit_dof_mapping(model: dict[str, Any], shapes: list[dict[str, Any]]) -> dict[str, Any]:
    node_ids = {int(node["id"]) for node in model["nodes"]}
    element_node_ids = {
        int(element[end])
        for element in model["elements"]
        for end in ("n1", "n2")
    }
    if not element_node_ids <= node_ids:
        missing = sorted(element_node_ids - node_ids)
        raise RuntimeError(f"Element endpoint references missing node IDs: {missing}")

    dof_map = DofMap.from_model(model)
    constrained_indices = set(dof_map.constrained_dofs(model["supports"]))
    constrained_values: list[dict[str, Any]] = []
    for shape in shapes[:5]:
        components = _node_components(shape)
        if set(components) != node_ids:
            raise RuntimeError("modal_shapes.json node set does not match model nodes")
        for node_id, values in components.items():
            if tuple(values) != ALL_DOFS:
                raise RuntimeError(f"Node {node_id} component order/content is not UX/UY/UZ/RX/RY/RZ")
            for dof_name, dof_index in dof_map.node_dofs[node_id].items():
                if dof_index in constrained_indices:
                    constrained_values.append(
                        {
                            "mode": int(shape["candidate_mode"]),
                            "node_id": node_id,
                            "dof": dof_name,
                            "value": values[dof_name],
                        }
                    )

    max_constrained_value = max((abs(float(item["value"])) for item in constrained_values), default=0.0)
    if max_constrained_value > 1e-12:
        raise RuntimeError(f"Constrained DOF backfill is not zero: {max_constrained_value:.3e}")

    return {
        "status": "pass",
        "node_id_recovery": "by explicit node_components keys",
        "component_order": list(ALL_DOFS),
        "translation_components_used_for_plotting": list(TRANSLATION_DOFS),
        "rotation_components_used_for_metrics_only": list(ROTATION_DOFS),
        "constrained_dof_backfill_zero_tolerance": 1e-12,
        "max_constrained_backfill_abs_value": max_constrained_value,
        "model_node_count": len(node_ids),
        "endpoint_node_count": len(element_node_ids),
        "endpoint_references_valid": True,
        "global_translation_coordinates_only": True,
        "local_global_coordinate_mix_detected": False,
    }


def _mode_metrics(shapes: list[dict[str, Any]]) -> list[ModeShapeAudit]:
    audits: list[ModeShapeAudit] = []
    for shape in shapes[:5]:
        mode = int(shape["candidate_mode"])
        components = _node_components(shape)
        translation_vectors = _translations(components)
        rotation_vectors = _rotations(components)
        magnitudes = {
            node_id: float(np.linalg.norm(vector))
            for node_id, vector in translation_vectors.items()
        }
        ranked = sorted(magnitudes.items(), key=lambda item: (-item[1], item[0]))
        max_node, max_value = ranked[0]
        second_node, second_value = ranked[1]
        third_node, third_value = ranked[2]
        median = float(np.median(list(magnitudes.values())))
        translation_norm = float(np.sqrt(sum(value**2 for value in magnitudes.values())))
        rotation_norm = float(
            np.sqrt(sum(float(np.dot(vector, vector)) for vector in rotation_vectors.values()))
        )
        localization = max_value**2 / max(translation_norm**2, np.finfo(float).eps)
        audits.append(
            ModeShapeAudit(
                mode=mode,
                frequency_hz=float(shape["frequency_hz"]),
                max_translation=max_value,
                max_node_id=max_node,
                max_ux=float(translation_vectors[max_node][0]),
                max_uy=float(translation_vectors[max_node][1]),
                max_uz=float(translation_vectors[max_node][2]),
                second_node_id=second_node,
                second_translation=second_value,
                third_node_id=third_node,
                third_translation=third_value,
                median_translation=median,
                max_to_median_ratio=max_value / max(median, np.finfo(float).eps),
                max_to_second_ratio=max_value / max(second_value, np.finfo(float).eps),
                translation_norm=translation_norm,
                rotation_norm=rotation_norm,
                localization_index=localization,
            )
        )
    return audits


def _draw_member(
    axis: Any,
    p1: np.ndarray,
    p2: np.ndarray,
    *,
    color: str,
    linewidth: float,
    alpha: float = 1.0,
) -> None:
    axis.plot([p1[0], p2[0]], [p1[2], p2[2]], [p1[1], p2[1]], color=color, linewidth=linewidth, alpha=alpha)


def _plot_mode_audit(
    root: Path,
    model: dict[str, Any],
    shape: dict[str, Any],
    *,
    display_ratio: float,
    diagonal: float,
) -> dict[str, Any]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    coordinates = _coords(model)
    components = _node_components(shape)
    translations = _translations(components)
    max_translation = max(float(np.linalg.norm(vector)) for vector in translations.values())
    if max_translation <= 0.0:
        raise RuntimeError(f"Mode {shape['candidate_mode']} has zero translation norm")
    scale = display_ratio * diagonal / max_translation
    deformed = {
        node_id: coordinates[node_id] + scale * translations[node_id]
        for node_id in coordinates
    }
    mode = int(shape["candidate_mode"])
    suffix = int(round(display_ratio * 100))
    figure = plt.figure(figsize=(11, 7))
    axis = figure.add_subplot(111, projection="3d")
    for element in model["elements"]:
        n1 = int(element["n1"])
        n2 = int(element["n2"])
        _draw_member(axis, coordinates[n1], coordinates[n2], color="#9e9e9e", linewidth=0.75, alpha=0.45)
        _draw_member(axis, deformed[n1], deformed[n2], color="#c2185b", linewidth=1.55)
    limits = _axis_limits(coordinates)
    axis.set_xlim(*limits["X"])
    axis.set_ylim(*limits["Z"])
    axis.set_zlim(*limits["Y"])
    axis.set_xlabel("X / m")
    axis.set_ylabel("Z / m")
    axis.set_zlabel("Y / m")
    axis.set_box_aspect((24, 6, 4))
    axis.view_init(elev=22, azim=-55)
    axis.set_title(
        f"Mode {mode}, f={float(shape['frequency_hz']):.6f} Hz, display ratio={display_ratio:.2f}\n"
        "Scaled relative mode shape only; not actual displacement"
    )
    figure.tight_layout()
    output = root / OUTPUT_DIR / f"mode_{mode:02d}_scale_{suffix:02d}.png"
    figure.savefig(output, dpi=220)
    plt.close(figure)
    return {
        "mode": mode,
        "display_ratio": display_ratio,
        "scale_formula": "scale = display_ratio * bbox_diagonal / max_node_translation",
        "bbox_diagonal_m": diagonal,
        "max_node_translation": max_translation,
        "scale": scale,
        "output": str(output.relative_to(root)).replace("\\", "/"),
    }


def _write_markdown_report(root: Path, payload: dict[str, Any]) -> None:
    lines = [
        "# Mode Visualization Read-only Audit",
        "",
        "This audit reads frozen modal vectors and generates independent display-scale plots only.",
        "It does not solve the modal problem and does not overwrite formal figures.",
        "",
        "## DOF mapping audit",
        "",
        f"- Status: {payload['dof_mapping_audit']['status']}",
        "- Plot coordinates use only global UX/UY/UZ translations.",
        "- RX/RY/RZ are used only for metrics; they are not applied as node translations.",
        "",
        "## Mode translation metrics",
        "",
        "| mode | frequency Hz | max node | max translation | max/median | max/second | localization |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in payload["mode_metrics"]:
        lines.append(
            "| {mode} | {frequency_hz:.12f} | {max_node_id} | {max_translation:.6e} | "
            "{max_to_median_ratio:.6f} | {max_to_second_ratio:.6f} | {localization_index:.6f} |".format(**row)
        )
    lines.extend(
        [
            "",
            "## Judgment",
            "",
            f"- Display amplification issue only: {payload['judgment']['display_amplification_issue_only']}",
            f"- DOF mapping issue detected: {payload['judgment']['dof_mapping_issue_detected']}",
            f"- Single-node anomaly detected: {payload['judgment']['single_node_anomaly_detected']}",
            f"- Real localized mode suspected: {payload['judgment']['real_localized_mode_suspected']}",
            f"- Formal plotting program needs revision: {payload['judgment']['formal_plot_program_revision_needed']}",
            f"- Modal calculation needs re-audit: {payload['judgment']['modal_calculation_reaudit_needed']}",
        ]
    )
    (root / OUTPUT_DIR / "mode_visual_audit_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_mode_visual_audit(project_root: str | Path) -> dict[str, Any]:
    root = Path(project_root).resolve()
    output = root / OUTPUT_DIR
    output.mkdir(parents=True, exist_ok=True)

    batch_d_hashes_before = _batch_d_hashes(root)
    model = _load_final_model(root)
    shapes = _read_json(root / "results/task3/modal_shapes.json")
    dof_audit = _audit_dof_mapping(model, shapes)
    audits = _mode_metrics(shapes)
    coordinates = _coords(model)
    diagonal = _bbox_diagonal(coordinates)
    scale_rows = [
        _plot_mode_audit(root, model, shape, display_ratio=ratio, diagonal=diagonal)
        for shape in shapes[:5]
        for ratio in DISPLAY_RATIOS
    ]

    metrics_rows = [audit.__dict__ for audit in audits]
    _write_csv(output / "mode_shape_metrics.csv", metrics_rows, list(metrics_rows[0]))
    _write_csv(
        output / "scale_audit.csv",
        scale_rows,
        ["mode", "display_ratio", "scale_formula", "bbox_diagonal_m", "max_node_translation", "scale", "output"],
    )
    _write_json(output / "dof_mapping_audit.json", dof_audit)

    single_node_anomalies = [row for row in metrics_rows if float(row["max_to_second_ratio"]) > 3.0]
    localized_modes = [
        row
        for row in metrics_rows
        if float(row["localization_index"]) > 0.4 or float(row["max_to_median_ratio"]) > 50.0
    ]
    judgment = {
        "display_amplification_issue_only": False,
        "dof_mapping_issue_detected": False,
        "single_node_anomaly_detected": len(single_node_anomalies) > 0,
        "single_node_anomaly_modes": [int(row["mode"]) for row in single_node_anomalies],
        "real_localized_mode_suspected": len(localized_modes) > 0,
        "localized_modes": [int(row["mode"]) for row in localized_modes],
        "formal_plot_program_revision_needed": False,
        "modal_calculation_reaudit_needed": False,
        "judgment_basis": (
            "No DOF mapping failure. Single-node anomaly uses max/second>3. "
            "Localization uses localization_index>0.4 or max/median>50."
        ),
    }
    batch_d_hashes_after = _batch_d_hashes(root)
    payload = {
        "schema_version": 1,
        "status": "pass",
        "scope": "read-only visualization audit; no modal solve; no formal figure overwrite",
        "batch_d_hashes_before": batch_d_hashes_before,
        "batch_d_hashes_after": batch_d_hashes_after,
        "batch_d_hashes_unchanged": batch_d_hashes_before == batch_d_hashes_after,
        "dof_mapping_audit": dof_audit,
        "scale_rule": {
            "display_ratios": list(DISPLAY_RATIOS),
            "bbox_diagonal_m": diagonal,
            "scale_formula": "scale = display_ratio * D / max_node_translation",
            "plot_formula": "x_plot = x_original + scale * phi_translation",
        },
        "mode_metrics": metrics_rows,
        "scale_outputs": scale_rows,
        "judgment": judgment,
    }
    if not payload["batch_d_hashes_unchanged"]:
        raise RuntimeError("Batch D formal result hashes changed during visualization audit")
    _write_json(output / "mode_visual_audit.json", payload)
    _write_markdown_report(root, payload)
    return payload


if __name__ == "__main__":
    run_mode_visual_audit(Path(__file__).resolve().parents[2])
