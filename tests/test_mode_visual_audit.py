from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
AUDIT_DIR = ROOT / "results" / "final" / "mode_visual_audit"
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
EXPECTED_RATIOS = {0.01, 0.03, 0.05}


def _json(path: str) -> dict:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def _csv(path: str) -> list[dict[str, str]]:
    with (ROOT / path).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def test_mode_visual_audit_outputs_exist_and_are_independent_pngs() -> None:
    for mode in range(1, 6):
        for suffix in ("01", "03", "05"):
            image = AUDIT_DIR / f"mode_{mode:02d}_scale_{suffix}.png"
            assert image.exists()
            assert image.stat().st_size > 1024
            assert image.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    for name in (
        "mode_shape_metrics.csv",
        "scale_audit.csv",
        "dof_mapping_audit.json",
        "mode_visual_audit.json",
        "mode_visual_audit_report.md",
    ):
        assert (AUDIT_DIR / name).exists()


def test_batch_d_formal_hashes_are_unchanged_by_visual_audit() -> None:
    audit = _json("results/final/mode_visual_audit/mode_visual_audit.json")
    task3_final = _json("results/task3/task3_final_audit.json")
    assert set(audit["batch_d_hashes_before"]) == set(FORMAL_BATCH_D_FILES)
    assert audit["batch_d_hashes_before"] == audit["batch_d_hashes_after"]
    assert task3_final["batch_d_file_hashes_before"] == task3_final["batch_d_file_hashes_after"]
    assert audit["batch_d_hashes_before"]["results/task3/modal_shapes.json"] == task3_final[
        "batch_d_file_hashes_before"
    ]["results/task3/modal_shapes.json"]


def test_dof_mapping_audit_uses_global_translations_only_for_plot_coordinates() -> None:
    audit = _json("results/final/mode_visual_audit/mode_visual_audit.json")
    dof = audit["dof_mapping_audit"]
    assert dof["status"] == "pass"
    assert dof["translation_components_used_for_plotting"] == ["UX", "UY", "UZ"]
    assert dof["rotation_components_used_for_metrics_only"] == ["RX", "RY", "RZ"]
    assert dof["max_constrained_backfill_abs_value"] == pytest.approx(0.0)
    assert dof["endpoint_references_valid"] is True
    assert dof["global_translation_coordinates_only"] is True
    assert dof["local_global_coordinate_mix_detected"] is False


def test_scale_rule_changes_display_magnification_without_changing_shape_identity() -> None:
    rows = _csv("results/final/mode_visual_audit/scale_audit.csv")
    by_mode: dict[int, list[dict[str, str]]] = {}
    for row in rows:
        by_mode.setdefault(int(row["mode"]), []).append(row)
    assert set(by_mode) == {1, 2, 3, 4, 5}
    for mode_rows in by_mode.values():
        ratios = {float(row["display_ratio"]) for row in mode_rows}
        assert ratios == EXPECTED_RATIOS
        max_translation = {float(row["max_node_translation"]) for row in mode_rows}
        diagonal = {float(row["bbox_diagonal_m"]) for row in mode_rows}
        assert len(max_translation) == 1
        assert len(diagonal) == 1
        scale_by_ratio = {
            float(row["display_ratio"]): float(row["scale"])
            for row in mode_rows
        }
        assert scale_by_ratio[0.03] / scale_by_ratio[0.01] == pytest.approx(3.0)
        assert scale_by_ratio[0.05] / scale_by_ratio[0.01] == pytest.approx(5.0)


def test_mode_visual_audit_metrics_and_judgment_are_explicit() -> None:
    audit = _json("results/final/mode_visual_audit/mode_visual_audit.json")
    metrics = audit["mode_metrics"]
    assert [row["mode"] for row in metrics] == [1, 2, 3, 4, 5]
    for row in metrics:
        assert row["max_translation"] > 0.0
        assert row["translation_norm"] > 0.0
        assert row["rotation_norm"] >= 0.0
        assert row["max_to_second_ratio"] >= 1.0
        assert 0.0 <= row["localization_index"] <= 1.0
    judgment = audit["judgment"]
    assert judgment["dof_mapping_issue_detected"] is False
    assert judgment["modal_calculation_reaudit_needed"] is False
    assert judgment["formal_plot_program_revision_needed"] is False
