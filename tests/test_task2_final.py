from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import pytest

from bridge.task2_final import _final_frozen_hashes, load_final_config

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results/task2/final"


def j(name):
    return json.loads((OUT / name).read_text(encoding="utf-8"))


def c(name):
    with (OUT / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def test_final_topology_and_integrity():
    audit, topology = j("final_audit.json"), j("final_topology.json")
    assert topology["topology_groups"] == ["RED_XZ_01", "RED_XZ_03"]
    assert topology["removed_member_ids"] == [17, 19, 22, 24, 41, 43, 46, 48]
    assert audit["active_member_count"] == len(topology["active_member_ids"]) == 86
    assert not {62, 68, 93} & set(topology["removed_member_ids"])


def test_mass_and_raw_constraints():
    audit = j("final_audit.json")
    assert audit["M_topology_kg"] == pytest.approx(3313.8659282334884, abs=1e-6)
    assert audit["raw_max_strength_utilization"] == pytest.approx(0.9995762630664775)
    assert audit["raw_max_strength_utilization"] < 1
    assert audit["max_stability_utilization"] < 1 and audit["max_abs_UY_m"] < 0.06


def test_unique_sections_checks_and_envelope():
    active = {int(row["member_id"]) for row in c("final_active_members.csv")}
    checks = [int(row["member_id"]) for row in c("final_member_checks.csv")]
    assigned = [member for row in c("final_section_assignments.csv") for member in json.loads(row["member_ids"])]
    assert active == set(checks) == set(assigned) and len(checks) == len(assigned) == 86
    envelope = c("final_design_case_envelope.csv")
    assert len(envelope) == 258 and len({row["case_id"] for row in envelope}) == 3


def test_fixed_sensitivity_and_k_invariance():
    rows = c("final_sensitivity.csv")
    assert len(rows) == 4 and {row["redesigned"] for row in rows} == {"False"}
    sixty = [row for row in rows if float(row["load_per_node_N"]) == -60000]
    for field in ("section_vector_hash", "mass_kg", "max_abs_UY_m", "max_strength_utilization", "minimum_singular_value"):
        assert len({row[field] for row in sixty}) == 1
    assert {float(row["K"]) for row in sixty} == {0.8, 1.0, 1.2}


def test_mandatory_and_frozen_hashes():
    active = {int(row["member_id"]) for row in c("final_active_members.csv")}
    with (ROOT / "results/task2/topology_audit/mandatory_members.csv").open(encoding="utf-8") as stream:
        mandatory = {int(row["member_id"]) for row in csv.DictReader(stream)}
    assert mandatory <= active
    hashes = j("final_audit.json")["frozen_file_hashes"]
    assert _final_frozen_hashes(ROOT) == hashes
    assert all(hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == value for path, value in hashes.items())


def test_scope_and_report():
    assert load_final_config(ROOT / "data/task2_final.yaml")["final_topology_groups"] == ["RED_XZ_01", "RED_XZ_03"]
    report = (ROOT / "docs/TASK2_OPTIMIZATION_REPORT.md").read_text(encoding="utf-8")
    assert "GB 50017" in report and "K=1.2" in report


def test_report_material_basis_and_mass_scope():
    report = (ROOT / "docs/TASK2_OPTIMIZATION_REPORT.md").read_text(encoding="utf-8")
    for text in ("235 MPa", "215 MPa", "0.9995762630664775", "1.0925610149127", "理论钢材质量"):
        assert text in report
