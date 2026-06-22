"""Freeze and independently audit the final Task 2 topology and sections."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import yaml

from bridge.config import load_project_inputs
from bridge.joint_section_search import _write_csv
from bridge.model_variant import load_effective_model
from bridge.task2_baseline import Task2BaselineError, load_task2_baseline
from bridge.topology_pair_trial import _t2a_frozen_hashes
from bridge.topology_reoptimization import analyze_dynamic_assignment
from bridge.topology_single_delete import _filter_groups, _git, _read_csv, _result_hash, _topology_hash


def load_final_config(path: str | Path) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as stream:
        config = yaml.safe_load(stream)
    if config.get("schema_version") != 1 or config["final_topology_groups"] != ["RED_XZ_01", "RED_XZ_03"]:
        raise Task2BaselineError("Final Task 2 topology is not the approved pair")
    return config


def _final_frozen_hashes(root: Path) -> dict[str, str]:
    hashes = _t2a_frozen_hashes(root)
    for path in sorted((root / "results/task2/topology_pair_trial").rglob("*")):
        if path.is_file():
            hashes[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def _final_inputs(root: Path, config: dict[str, Any]):
    baseline = load_task2_baseline(root, root / config["baseline_config"])
    model = load_effective_model(root / "data/model.json", root / "data/model_variants/m1.json")
    records = {r["topology_group_id"]: r for r in _read_csv(root / config["t0_candidates"])}
    removed = frozenset(
        int(value)
        for group in config["final_topology_groups"]
        for value in json.loads(records[group]["member_ids"])
    )
    model["elements"] = [e for e in model["elements"] if e["id"] not in removed]
    groups = _filter_groups(baseline, removed)
    rows = [
        r for r in _read_csv(root / config["t2a_assignments"])
        if r["candidate_id"] == config["final_candidate_id"]
    ]
    indices = {r["group_id"]: int(r["section_index"]) for r in rows}
    if set(indices) != set(groups):
        raise Task2BaselineError("Final dynamic group assignment is incomplete")
    return baseline, model, groups, indices, removed


def run_final_audit(project_root: str | Path) -> dict[str, Any]:
    root = Path(project_root).resolve()
    config = load_final_config(root / "data/task2_final.yaml")
    if _git(root, "rev-parse", "HEAD") != config["source_commit"]:
        raise Task2BaselineError("Final audit must start from approved T2A commit")
    frozen_before = _final_frozen_hashes(root)
    baseline, model, groups, indices, removed = _final_inputs(root, config)
    inputs = load_project_inputs(root / "data/model.json", root / "data/analysis_config.yaml")
    rules = json.loads((root / config["t0_rules"]).read_text(encoding="utf-8"))
    design_cases = {key: tuple(value) for key, value in config["design_cases"].items()}
    final = analyze_dynamic_assignment(
        model, groups, indices, baseline.candidate_chain, inputs.analysis, design_cases,
        -60000.0, rules, config["gates"], K_factor=1.0,
    )
    if final.max_strength_utilization >= 1.0:
        raise Task2BaselineError("Raw maximum strength utilization is not below 1.0")
    t2a = json.loads((root / config["t2a_summary"]).read_text(encoding="utf-8"))
    expected_mass = float(t2a["best_pair_mass_kg"])
    tolerance = config["tolerances"]
    if abs(final.total_mass_kg - expected_mass) > float(tolerance["mass_absolute_kg"]):
        raise Task2BaselineError("Final mass reproduction failed")
    sensitivity = []
    full = {"full_symmetric": tuple(design_cases["full_symmetric"])}
    for case in config["sensitivity"]:
        result = analyze_dynamic_assignment(
            model, groups, indices, baseline.candidate_chain, inputs.analysis, full,
            float(case["load_per_node_N"]), rules, config["gates"], K_factor=float(case["K"]),
        )
        sensitivity.append({"case_id": case["case_id"], "load_per_node_N": case["load_per_node_N"],
                            "K": case["K"], "redesigned": False, "analysis": result})
    sixty = [item["analysis"] for item in sensitivity if item["load_per_node_N"] == -60000.0]
    for other in sixty[1:]:
        if (other.section_vector_hash != sixty[0].section_vector_hash
                or abs(other.max_abs_UY_m - sixty[0].max_abs_UY_m) > 1.0e-12
                or abs(other.max_strength_utilization - sixty[0].max_strength_utilization) > 1.0e-12
                or other.matrix_diagnostics != sixty[0].matrix_diagnostics):
            raise Task2BaselineError("K changed stiffness, displacement, or strength")
    mandatory = {int(r["member_id"]) for r in _read_csv(root / config["t0_mandatory"])}
    active = {int(e["id"]) for e in model["elements"]}
    if len(active) != 86 or not mandatory <= active or removed & {62, 68, 93}:
        raise Task2BaselineError("Final topology integrity failed")
    task1_mass = float(config["course_frozen_masses"]["M_Task1_kg"])
    section_mass = float(config["course_frozen_masses"]["M_section_kg"])
    payload = {
        "source_commit": config["source_commit"], "topology_groups": config["final_topology_groups"],
        "removed_member_ids": sorted(removed), "active_member_ids": sorted(active),
        "active_member_count": len(active), "dynamic_group_count": len(groups),
        "topology_hash": _topology_hash(baseline.hashes.topology_hash, model, tuple(sorted(removed))),
        "section_vector_hash": final.section_vector_hash, "M_Task1_kg": task1_mass,
        "M_section_kg": section_mass, "M_topology_kg": final.total_mass_kg,
        "section_reduction_kg": task1_mass - section_mass,
        "topology_reduction_kg": section_mass - final.total_mass_kg,
        "total_reduction_kg": task1_mass - final.total_mass_kg,
        "total_reduction_percent": (task1_mass - final.total_mass_kg) / task1_mass * 100.0,
        "raw_max_strength_utilization": final.max_strength_utilization,
        "strength_control_member": final.strength_member_id,
        "max_stability_utilization": final.max_stability_utilization,
        "stability_control_member": final.stability_member_id,
        "max_abs_UY_m": final.max_abs_UY_m, "displacement_control_node": final.displacement_node_id,
        "matrix_diagnostics": final.matrix_diagnostics, "stiffness_gates": final.stiffness_gates,
        "force_balance_error": final.force_balance_error, "moment_balance_error": final.moment_balance_error,
        "solve_residual_error": final.solve_residual_error, "frozen_file_hashes": frozen_before,
        "final_result_hash": final.result_hash, "status": "pass",
    }
    if _final_frozen_hashes(root) != frozen_before:
        raise Task2BaselineError("Frozen files changed during final audit")
    return {"audit": payload, "analysis": final, "sensitivity": sensitivity,
            "model": model, "groups": groups, "indices": indices, "removed": removed,
            "candidate_chain": baseline.candidate_chain}


def write_final_results(result: dict[str, Any], project_root: str | Path) -> None:
    root = Path(project_root).resolve()
    output = root / "results/task2/final"
    output.mkdir(parents=True, exist_ok=True)
    audit = result["audit"]
    analysis = result["analysis"]
    (output / "final_topology.json").write_text(json.dumps({key: audit[key] for key in (
        "topology_groups", "removed_member_ids", "active_member_ids", "topology_hash",
        "section_vector_hash", "final_result_hash")}, indent=2), encoding="utf-8")
    elements = {int(e["id"]): e for e in result["model"]["elements"]}
    _write_csv(output / "final_active_members.csv", [{"member_id": i, "element_family": elements[i]["element_family"],
        "n1": elements[i]["n1"], "n2": elements[i]["n2"]} for i in sorted(elements)])
    _write_csv(output / "final_deleted_members.csv", [{"member_id": i, "deletion_basis": "task2_topology_optimization"} for i in sorted(result["removed"])])
    assignments = [json.loads(item) for item in analysis.section_assignments_json]
    checks = [json.loads(item) for item in analysis.member_envelopes_json]
    _write_csv(output / "final_section_assignments.csv", assignments)
    _write_csv(output / "final_member_checks.csv", checks)
    envelope = [{"member_id": row["member_id"], "case_id": case_id, **case}
                for row in checks for case_id, case in row["case_results"].items()]
    _write_csv(output / "final_design_case_envelope.csv", envelope)
    sensitivity_rows = []
    for item in result["sensitivity"]:
        a = item["analysis"]
        sensitivity_rows.append({"case_id": item["case_id"], "load_per_node_N": item["load_per_node_N"],
            "K": item["K"], "redesigned": False, "mass_kg": a.total_mass_kg,
            "section_vector_hash": a.section_vector_hash, "max_abs_UY_m": a.max_abs_UY_m,
            "displacement_node": a.displacement_node_id, "max_strength_utilization": a.max_strength_utilization,
            "strength_member": a.strength_member_id, "max_stability_utilization": a.max_stability_utilization,
            "stability_member": a.stability_member_id, "Kff_size": a.matrix_diagnostics["size"],
            "Kff_rank": a.matrix_diagnostics["rank"], "minimum_singular_value": a.matrix_diagnostics["minimum_singular_value"],
            "force_balance_error": a.force_balance_error, "moment_balance_error": a.moment_balance_error,
            "result": "pass" if a.max_strength_utilization < 1 and a.max_stability_utilization < 1 and a.max_abs_UY_m <= .06 else "sensitivity_warning"})
    _write_csv(output / "final_sensitivity.csv", sensitivity_rows)
    report = f"""# 任务二结构轻量化优化正式报告

最终方案删除RED_XZ_01与RED_XZ_03，保留86根活跃构件；几何去重构件62、68、93不计入优化减重。

## 质量结果

- M_Task1：{audit['M_Task1_kg']:.12f} kg
- M_section：{audit['M_section_kg']:.12f} kg
- M_topology：{audit['M_topology_kg']:.12f} kg
- 总减重：{audit['total_reduction_kg']:.12f} kg
- 总减重率：{audit['total_reduction_percent']:.12f}%

## 控制结果

- 强度：{audit['raw_max_strength_utilization']:.15f}，构件{audit['strength_control_member']}
- 稳定：{audit['max_stability_utilization']:.15f}，构件{audit['stability_control_member']}
- 最大竖向位移：{audit['max_abs_UY_m']:.15f} m，节点{audit['displacement_control_node']}

## 方法边界

结果采用课程级Euler稳定、组合应力和有效长度假定，不含节点详细设计、初始缺陷、二阶效应、局部屈曲、疲劳、腐蚀、焊接残余应力、港口环境作用及完整施工阶段分析。该结果是限定离散搜索下的局部可行方案，不是全局最优，也不是实际工程施工图设计。K=1.2仅为敏感性警告，不触发重新设计。
"""
    report_path = root / "docs/TASK2_OPTIMIZATION_REPORT.md"
    if not report_path.exists():
        report_path.write_text(report, encoding="utf-8")
    audit["report_sha256"] = hashlib.sha256(report_path.read_bytes()).hexdigest()
    audit["formal_results_hash"] = _result_hash({"assignments": assignments, "checks": checks, "sensitivity": sensitivity_rows})
    (output / "final_audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")


def run_project_final(project_root: str | Path) -> dict[str, Any]:
    result = run_final_audit(project_root)
    write_final_results(result, project_root)
    return result

if __name__ == "__main__":
    run_project_final(Path(__file__).resolve().parents[2])
