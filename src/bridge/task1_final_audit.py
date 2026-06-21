"""Final cross-artifact consistency audit for Task 1."""

from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path
from typing import Any


EXPECTED_MODEL_HASH = "3efcd21d7a5d7d81d88e397db6740e2b47cdf42200a072382aa6a6116c439a96"
EXPECTED_M1_HASH = "1f67aa12865c56ed2a3340bd19c0806856b54491091be20cdbe4834fed1d8305"
EXPECTED_GROUP_HASH = "6d66b4ef42e8cc3ce2e33229cef9119860e69488dc2131bfca93ef23f493a807"
EXPECTED_SECTION_HASH = "3fae42e3f9901df80b7c811a7c2846c13b1a7f9a6676d1ff43d50cfd93674b97"
FROZEN_TASK1_MASS_KG = 3697.3522012636263


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def audit_task1_results(project_root: str | Path) -> dict[str, Any]:
    """Raise on any inconsistency among Task-1 data files and the final report."""

    root = Path(project_root)
    result_dir = root / "results/task1"
    history = _csv(result_dir / "iteration_history.csv")
    assignments = _csv(result_dir / "section_assignments.csv")
    members = _csv(result_dir / "member_checks.csv")
    controls = _csv(result_dir / "group_controls.csv")
    raw = json.loads((result_dir / "task1_design_raw.json").read_text(encoding="utf-8"))
    sensitivity = json.loads(
        (result_dir / "sensitivity_results.json").read_text(encoding="utf-8")
    )
    report_path = root / "docs/TASK1_DESIGN_REPORT.md"
    report = report_path.read_text(encoding="utf-8")

    if _sha256(root / "data/model.json") != EXPECTED_MODEL_HASH:
        raise ValueError("Authoritative model hash changed")
    if _sha256(root / "data/model_variants/m1.json") != EXPECTED_M1_HASH:
        raise ValueError("M1 topology hash changed")
    if len(history) != 9 or len(assignments) != 26 or len(members) != 94 or len(controls) != 26:
        raise ValueError("Task-1 artifact row counts are inconsistent")

    group_payload = json.dumps(
        {
            record["group_id"]: json.loads(record["member_ids"])
            for record in assignments
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    group_hash = hashlib.sha256(group_payload.encode()).hexdigest()
    if group_hash != EXPECTED_GROUP_HASH:
        raise ValueError("Design-group hash changed")
    section_hash = history[-1]["section_vector_hash"]
    if section_hash != EXPECTED_SECTION_HASH:
        raise ValueError("Final section vector hash changed")

    member_ids = [int(record["member_id"]) for record in members]
    expected_ids = set(range(1, 98)) - {62, 68, 93}
    if len(set(member_ids)) != 94 or set(member_ids) != expected_ids:
        raise ValueError("Final member IDs are incomplete or duplicated")
    assignment_by_group = {record["group_id"]: record for record in assignments}
    raw_assignment_by_group = {
        record["group_id"]: record for record in raw["section_assignments"]
    }
    for group_id, assignment in assignment_by_group.items():
        source = raw_assignment_by_group[group_id]
        if assignment["section_id"] != source["section_id"]:
            raise ValueError(f"Section mismatch for {group_id}")
        if json.loads(assignment["member_ids"]) != source["member_ids"]:
            raise ValueError(f"Member mismatch for {group_id}")
        if not math.isclose(
            float(assignment["group_mass_kg"]), source["group_mass_kg"], rel_tol=1.0e-12
        ):
            raise ValueError(f"Mass mismatch for {group_id}")

    summary = raw["summary"]
    if not math.isclose(summary["total_mass_kg"], FROZEN_TASK1_MASS_KG, rel_tol=1.0e-12):
        raise ValueError("Frozen M_Task1 changed")
    if not math.isclose(
        sum(float(record["mass_kg"]) for record in members),
        FROZEN_TASK1_MASS_KG,
        rel_tol=1.0e-12,
    ):
        raise ValueError("Member masses do not sum to M_Task1")
    if summary["maximum_strength_member_id"] != 5:
        raise ValueError("Strength control member changed")
    if summary["maximum_stability_member_id"] != 9:
        raise ValueError("Stability control member changed")

    cases = {case["case_id"]: case for case in sensitivity["cases"]}
    if len(cases) != 4 or sensitivity["redesign_performed"] is not False:
        raise ValueError("Sensitivity cases or fixed-section flag changed")
    if any(case["section_vector_hash"] != EXPECTED_SECTION_HASH for case in cases.values()):
        raise ValueError("Sensitivity section vector changed")
    warning = cases["load_60k_K_1_2"]
    if warning["maximum_stability_member_id"] != 9 or not math.isclose(
        warning["maximum_stability_utilization"], 1.4214607715040188, rel_tol=1.0e-12
    ):
        raise ValueError("K=1.2 warning changed")

    required_report_text = (
        "M_Task1 = 3697.352201 kg",
        "60 kN/节点，K=1.0",
        "0.893657，构件5",
        "0.995873，构件9",
        "0.045558 m，节点27",
        "1.421461，构件9",
        "不是完整GB 50017规范验算",
        EXPECTED_MODEL_HASH,
        EXPECTED_M1_HASH,
        EXPECTED_GROUP_HASH,
        EXPECTED_SECTION_HASH,
    )
    missing_text = [text for text in required_report_text if text not in report]
    missing_groups = [group_id for group_id in assignment_by_group if group_id not in report]
    if missing_text or missing_groups:
        raise ValueError(
            f"Final report is incomplete: missing_text={missing_text}, "
            f"missing_groups={missing_groups}"
        )

    return {
        "schema_version": 1,
        "status": "passed",
        "M_Task1_kg": FROZEN_TASK1_MASS_KG,
        "active_members": 94,
        "design_groups": 26,
        "iterations": 9,
        "maximum_strength_utilization": summary["maximum_strength_utilization"],
        "maximum_strength_member_id": summary["maximum_strength_member_id"],
        "maximum_stability_utilization": summary["maximum_stability_utilization"],
        "maximum_stability_member_id": summary["maximum_stability_member_id"],
        "maximum_vertical_displacement_m": summary["maximum_vertical_displacement_m"],
        "maximum_vertical_node_id": summary["maximum_vertical_node_id"],
        "sensitivity_K_1_2_warning": warning["maximum_stability_utilization"],
        "hashes": {
            "model_sha256": EXPECTED_MODEL_HASH,
            "m1_sha256": EXPECTED_M1_HASH,
            "design_groups_sha256": EXPECTED_GROUP_HASH,
            "final_section_vector_sha256": EXPECTED_SECTION_HASH,
            "report_sha256": _sha256(report_path),
        },
        "artifact_consistency": True,
        "report_consistency": True,
        "course_level_not_full_code_design": True,
    }


def write_final_audit(
    project_root: str | Path, output_path: str | Path | None = None
) -> dict[str, Any]:
    root = Path(project_root)
    result = audit_task1_results(root)
    output = (
        root / "results/task1/final_audit.json"
        if output_path is None
        else Path(output_path)
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    write_final_audit(Path(__file__).resolve().parents[2])
