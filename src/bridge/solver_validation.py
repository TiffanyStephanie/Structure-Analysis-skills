"""Run and export M1 baseline feasibility diagnostics."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import numpy as np

from bridge.assembly import assemble_system
from bridge.config import load_project_inputs
from bridge.model_variant import active_geometry_issues, file_sha256, load_effective_model
from bridge.properties import Material, Section
from bridge.static import equilibrium_residuals, solve_static, stiffness_diagnostics

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _debug_section(catalog_path: Path) -> Section:
    import csv

    with catalog_path.open(encoding="utf-8-sig", newline="") as stream:
        row = next(row for row in csv.DictReader(stream) if row["section_id"] == "CHS-480x20")
    return Section(
        A=float(row["A_m2"]),
        Iy=float(row["Iy_m4"]),
        Iz=float(row["Iz_m4"]),
        J=float(row["J_m4"]),
        name="CHS-480x20-debug-only",
        debug_only=True,
    )


def build_diagnostic_loads(system, analysis: dict) -> dict[str, np.ndarray]:
    dofs = system.dof_map
    load_nodes = analysis["static_design"]["load_nodes"]

    def empty() -> np.ndarray:
        return np.zeros(dofs.ndof)

    cases: dict[str, np.ndarray] = {}
    baseline = empty()
    for node_id in load_nodes:
        baseline[dofs.node_dofs[node_id]["UY"]] = analysis["static_design"][
            "design_vertical_load_per_node_N"
        ]
    cases["baseline_vertical"] = baseline

    longitudinal = empty()
    transverse = empty()
    torsion = empty()
    asymmetric = empty()
    coordinates = {node["id"]: node["xyz"] for node in system.model["nodes"]}
    for node_id in load_nodes:
        longitudinal[dofs.node_dofs[node_id]["UX"]] = 1.0
        transverse[dofs.node_dofs[node_id]["UZ"]] = 1.0
        if coordinates[node_id][2] == 0.0:
            torsion[dofs.node_dofs[node_id]["UY"]] = -1.0
            asymmetric[dofs.node_dofs[node_id]["UY"]] = -1.0
        else:
            torsion[dofs.node_dofs[node_id]["UY"]] = 1.0
    cases["unit_longitudinal"] = longitudinal
    cases["unit_transverse"] = transverse
    cases["unit_torsion"] = torsion
    cases["unit_asymmetric_vertical"] = asymmetric
    return cases


def validate_load_case(system, name: str, loads: np.ndarray) -> dict:
    result = solve_static(system, loads)
    free = np.asarray(result.free_dofs)
    reduced = system.K[np.ix_(free, free)]
    linear_residual = float(
        np.linalg.norm(reduced @ result.displacements[free] - loads[free])
        / max(float(np.linalg.norm(loads[free])), 1.0)
    )
    if linear_residual > 1.0e-10:
        raise RuntimeError(f"{name} linear residual exceeds tolerance: {linear_residual}")
    if not np.all(np.isfinite(result.displacements)):
        raise RuntimeError(f"{name} contains non-finite displacement")
    displacement_norm = float(np.linalg.norm(result.displacements[free]))
    spectral_bound = 10.0 * float(np.linalg.norm(loads[free])) / float(
        result.diagnostics["minimum_singular_value"]
    )
    if displacement_norm > spectral_bound:
        raise RuntimeError(f"{name} displacement violates spectral bound")
    residuals = equilibrium_residuals(system, loads, result)
    if residuals["relative_force_residual"] > 1.0e-8:
        raise RuntimeError(f"{name} force equilibrium failed: {residuals}")
    if residuals["relative_moment_residual"] > 1.0e-8:
        raise RuntimeError(f"{name} moment equilibrium failed: {residuals}")
    translation_indices = [
        index
        for node_dofs in system.dof_map.node_dofs.values()
        for dof_name, index in node_dofs.items()
        if dof_name in {"UX", "UY", "UZ"}
    ]
    return {
        "linear_residual": linear_residual,
        "maximum_translation_m": float(np.max(np.abs(result.displacements[translation_indices]))),
        "displacement_norm": displacement_norm,
        "spectral_bound": spectral_bound,
        "equilibrium": residuals,
        "stiffness_diagnostics": result.diagnostics,
    }


def main() -> int:
    inputs = load_project_inputs(
        PROJECT_ROOT / "data" / "model.json",
        PROJECT_ROOT / "data" / "analysis_config.yaml",
    )
    variant_path = PROJECT_ROOT / "data" / "model_variants" / "m1.json"
    effective_model = load_effective_model(inputs.model_path, variant_path)
    m0_model = load_effective_model(
        inputs.model_path, PROJECT_ROOT / "data" / "model_variants" / "m0.json"
    )
    material_config = inputs.analysis["material"]
    material = Material(
        E=float(material_config["E"]),
        nu=float(material_config["nu"]),
        rho=float(material_config["rho"]),
        name=f"{material_config['name']}-debug",
    )
    section = _debug_section(PROJECT_ROOT / "data" / "chs_candidates.csv")
    system = assemble_system(effective_model, material, section)
    m0_system = assemble_system(m0_model, material, section)
    m0_constrained = m0_system.dof_map.constrained_dofs(m0_system.model["supports"])
    m0_free = tuple(
        index for index in range(m0_system.dof_map.ndof) if index not in set(m0_constrained)
    )
    m0_diagnostics = stiffness_diagnostics(m0_system.K[np.ix_(m0_free, m0_free)])
    case_reports = {
        name: validate_load_case(system, name, loads)
        for name, loads in build_diagnostic_loads(system, inputs.analysis).items()
    }
    baseline_translation = case_reports["baseline_vertical"]["maximum_translation_m"]
    if baseline_translation > 0.24:
        raise RuntimeError(
            f"M1 baseline translation {baseline_translation} m exceeds 1% of 24 m span"
        )

    output = PROJECT_ROOT / "results"
    output.mkdir(exist_ok=True)
    report = {
        "status": "passed",
        "scope": "M1 baseline feasibility only; not a section design or modal result",
        "data_levels": {
            "original_model_records": 97,
            "m1_deduplicated_physical_members": 94,
            "task2_optimization_removed_members": 0,
            "deduplication_is_not_weight_optimization": True,
        },
        "variant": effective_model["variant"],
        "variant_file": str(variant_path.relative_to(PROJECT_ROOT)),
        "variant_file_sha256": file_sha256(variant_path),
        "material": asdict(material),
        "debug_section": asdict(section),
        "dof_count": system.dof_map.ndof,
        "free_dof_count": system.dof_map.ndof
        - len(system.dof_map.constrained_dofs(system.model["supports"])),
        "active_element_count": len(system.elements),
        "frame_element_count": sum(
            state.element["element_family"] == "FRAME3D" for state in system.elements.values()
        ),
        "truss_element_count": sum(
            state.element["element_family"] == "TRUSS3D" for state in system.elements.values()
        ),
        "stiffness_diagnostics": next(iter(case_reports.values()))["stiffness_diagnostics"],
        "geometry_audit": active_geometry_issues(effective_model),
        "m0_failure_control": {
            "active_element_count": len(m0_system.elements),
            "dof_count": m0_system.dof_map.ndof,
            "free_dof_count": len(m0_free),
            "stiffness_diagnostics": m0_diagnostics,
        },
        "diagnostic_load_cases": case_reports,
    }
    (output / "m1_feasibility.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"M1 feasibility passed: {system.dof_map.ndof} DOFs, "
        f"{report['frame_element_count']} FRAME3D, {report['truss_element_count']} TRUSS3D"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
