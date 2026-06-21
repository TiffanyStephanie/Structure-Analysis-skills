from __future__ import annotations

import json
from pathlib import Path

from bridge.task1_final_audit import (
    EXPECTED_GROUP_HASH,
    EXPECTED_M1_HASH,
    EXPECTED_MODEL_HASH,
    EXPECTED_SECTION_HASH,
    FROZEN_TASK1_MASS_KG,
    audit_task1_results,
    write_final_audit,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_final_task1_artifacts_and_report_are_consistent() -> None:
    result = audit_task1_results(PROJECT_ROOT)
    assert result["status"] == "passed"
    assert result["artifact_consistency"] is True
    assert result["report_consistency"] is True
    assert result["M_Task1_kg"] == FROZEN_TASK1_MASS_KG
    assert result["active_members"] == 94
    assert result["design_groups"] == 26


def test_final_hashes_remain_frozen() -> None:
    result = audit_task1_results(PROJECT_ROOT)
    assert result["hashes"]["model_sha256"] == EXPECTED_MODEL_HASH
    assert result["hashes"]["m1_sha256"] == EXPECTED_M1_HASH
    assert result["hashes"]["design_groups_sha256"] == EXPECTED_GROUP_HASH
    assert result["hashes"]["final_section_vector_sha256"] == EXPECTED_SECTION_HASH


def test_final_report_lists_all_groups_and_course_level_limitations() -> None:
    report = (PROJECT_ROOT / "docs/TASK1_DESIGN_REPORT.md").read_text(encoding="utf-8")
    assert report.count("| frame_") == 21
    assert report.count("| truss_") == 5
    assert "不是完整GB 50017规范验算" in report
    assert "不因此改变任务一基准截面" in report
    assert "M_Task1 = 3697.352201 kg" in report


def test_final_audit_writer_matches_live_audit(tmp_path: Path) -> None:
    live = audit_task1_results(PROJECT_ROOT)
    output = tmp_path / "final_audit.json"
    generated = write_final_audit(PROJECT_ROOT, output)
    saved = json.loads(output.read_text(encoding="utf-8"))
    assert generated == live == saved
