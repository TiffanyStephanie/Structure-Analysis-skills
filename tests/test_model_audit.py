from __future__ import annotations

import copy
import csv
import json
from collections import Counter
from pathlib import Path

import pytest

from bridge.audit import generate_audit_artifacts
from bridge.config import load_project_inputs
from bridge.model import (
    EXPECTED_GROUP_COUNTS,
    EXPECTED_LOAD_NODES,
    ModelAuditError,
    audit_model,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = PROJECT_ROOT / "data" / "model.json"
CONFIG_PATH = PROJECT_ROOT / "data" / "analysis_config.yaml"


@pytest.fixture(scope="module")
def inputs():
    return load_project_inputs(MODEL_PATH, CONFIG_PATH)


@pytest.fixture(scope="module")
def audit(inputs):
    return audit_model(inputs.model, inputs.analysis)


def test_all_authoritative_model_invariants_pass(audit) -> None:
    summary = audit.report["summary"]
    assert audit.report["status"] == "passed"
    assert summary["node_count"] == 29
    assert summary["element_count"] == 97
    assert summary["element_family_counts"] == {"FRAME3D": 58, "TRUSS3D": 39}
    assert summary["envelope_m"] == {"span_X": 24.0, "height_Y": 4.0, "width_Z": 6.0}
    assert summary["total_member_length_m"] == pytest.approx(505.32200033880133, abs=1e-9)
    assert all(check["passed"] for check in audit.report["checks"].values())


def test_support_axes_and_load_nodes_are_exact(audit) -> None:
    checks = audit.report["checks"]
    assert checks["coordinate_axes"]["passed"]
    assert checks["support_dofs"]["passed"]
    assert checks["load_nodes"]["model"] == EXPECTED_LOAD_NODES
    assert checks["load_nodes"]["analysis"] == EXPECTED_LOAD_NODES


def test_all_members_are_assigned_once_to_symmetry_linked_groups(audit) -> None:
    records = audit.member_records
    element_ids = [record["element_id"] for record in records]
    assert len(records) == 97
    assert sorted(element_ids) == list(range(1, 98))
    assert len(set(element_ids)) == 97
    assert Counter(record["design_group"] for record in records) == EXPECTED_GROUP_COUNTS
    assert audit.report["checks"]["x_symmetry"]["passed"]
    assert audit.report["checks"]["z_symmetry"]["passed"]
    assert audit.report["checks"]["symmetry_linked_design_groups"]["passed"]


@pytest.mark.parametrize("failure", ["invalid_reference", "duplicate_pair", "zero_length"])
def test_invalid_topology_stops_audit_without_repair(inputs, failure) -> None:
    model = copy.deepcopy(inputs.model)
    if failure == "invalid_reference":
        model["elements"][0]["n2"] = 999
        expected = "valid_node_references"
    elif failure == "duplicate_pair":
        model["elements"][1]["n1"] = model["elements"][0]["n1"]
        model["elements"][1]["n2"] = model["elements"][0]["n2"]
        expected = "no_duplicate_unordered_elements"
    else:
        model["elements"][0]["n2"] = model["elements"][0]["n1"]
        expected = "no_zero_length_elements"
    with pytest.raises(ModelAuditError, match=expected):
        audit_model(model, inputs.analysis)


def test_generated_artifacts_cover_every_member(inputs, tmp_path) -> None:
    generate_audit_artifacts(MODEL_PATH, CONFIG_PATH, tmp_path)
    report_path = tmp_path / "model_audit.json"
    csv_path = tmp_path / "member_groups.csv"
    assert report_path.is_file()
    assert csv_path.is_file()
    assert (tmp_path / "model_audit.md").is_file()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["status"] == "passed"
    assert "git_base_commit" in report["provenance"]
    assert "git_working_tree_dirty" in report["provenance"]
    assert "git_commit" not in report["provenance"]
    with csv_path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 97
    assert len({int(row["element_id"]) for row in rows}) == 97
    for image_name in ("model_isometric.png", "model_xy.png", "model_xz.png", "model_yz.png"):
        image = tmp_path / image_name
        assert image.is_file()
        assert image.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
