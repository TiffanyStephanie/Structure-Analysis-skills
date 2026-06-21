from __future__ import annotations

from collections import Counter
from pathlib import Path

import numpy as np

from bridge.assembly import assemble_system
from bridge.config import load_project_inputs
from bridge.dof import ROTATIONS
from bridge.model_variant import load_effective_model
from bridge.properties import Material, Section
from bridge.solver_validation import build_diagnostic_loads, validate_load_case
from bridge.static import equilibrium_residuals, solve_static, stiffness_diagnostics

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MATERIAL = Material(E=2.06e11, nu=0.3, rho=7850.0, name="Q235-debug")
DEBUG_SECTION = Section(
    A=0.028902652413026097,
    Iy=0.0007659202889451911,
    Iz=0.0007659202889451911,
    J=0.0015318405778903823,
    name="CHS-480x20-debug-only",
)


def test_mixed_beam_truss_shares_translations_without_truss_moments() -> None:
    model = {
        "nodes": [
            {"id": 1, "xyz": [0.0, 0.0, 0.0]},
            {"id": 2, "xyz": [2.0, 0.0, 0.0]},
            {"id": 3, "xyz": [2.0, -1.5, 1.0]},
        ],
        "elements": [
            {"id": 1, "n1": 1, "n2": 2, "element_family": "FRAME3D"},
            {"id": 2, "n1": 2, "n2": 3, "element_family": "TRUSS3D"},
        ],
        "supports": {
            "fixed": {
                "nodes": [1],
                "restrained_dofs": ["UX", "UY", "UZ", "RX", "RY", "RZ"],
            },
            "anchor": {"nodes": [3], "restrained_dofs": ["UX", "UY", "UZ"]},
        },
    }
    system = assemble_system(model, MATERIAL, DEBUG_SECTION)
    assert system.elements[1].dofs[6:9] == system.elements[2].dofs[0:3]
    assert set(system.dof_map.node_dofs[3]) == {"UX", "UY", "UZ"}
    loads = np.zeros(system.dof_map.ndof)
    loads[system.dof_map.node_dofs[2]["UY"]] = -25_000.0
    result = solve_static(system, loads)
    assert len(result.frame_forces) == 1
    assert len(result.truss_forces) == 1
    assert set(result.truss_forces[0]) == {
        "element_id",
        "n1",
        "n2",
        "extension_m",
        "axial_force_N",
        "state",
    }
    residuals = equilibrium_residuals(system, loads, result)
    assert residuals["relative_force_residual"] < 1.0e-10
    assert residuals["relative_moment_residual"] < 1.0e-10


def _effective_model(inputs, variant: str) -> dict:
    return load_effective_model(
        inputs.model_path,
        PROJECT_ROOT / "data" / "model_variants" / f"{variant}.json",
    )


def test_m0_retains_five_mechanisms_as_failure_control() -> None:
    inputs = load_project_inputs(
        PROJECT_ROOT / "data" / "model.json",
        PROJECT_ROOT / "data" / "analysis_config.yaml",
    )
    system = assemble_system(_effective_model(inputs, "m0"), MATERIAL, DEBUG_SECTION)
    assert system.dof_map.ndof == 165
    assert Counter(state.element["element_family"] for state in system.elements.values()) == {
        "FRAME3D": 58,
        "TRUSS3D": 39,
    }
    for node_id in (25, 26, 27):
        assert set(system.dof_map.node_dofs[node_id]) == {"UX", "UY", "UZ"}
        assert all(rotation not in system.dof_map.node_dofs[node_id] for rotation in ROTATIONS)
    assert np.allclose(system.K, system.K.T, rtol=1.0e-12, atol=1.0e-8)
    assert np.allclose(system.M, system.M.T, rtol=1.0e-12, atol=1.0e-10)
    constrained = system.dof_map.constrained_dofs(system.model["supports"])
    free = tuple(index for index in range(system.dof_map.ndof) if index not in set(constrained))
    diagnostics = stiffness_diagnostics(system.K[np.ix_(free, free)])
    assert diagnostics["size"] == 155
    assert diagnostics["rank"] == 150
    assert diagnostics["zero_mode_count"] == 5
    assert not diagnostics["full_rank"]


def test_m1_is_full_rank_and_all_five_diagnostic_loads_balance() -> None:
    inputs = load_project_inputs(
        PROJECT_ROOT / "data" / "model.json",
        PROJECT_ROOT / "data" / "analysis_config.yaml",
    )
    system = assemble_system(_effective_model(inputs, "m1"), MATERIAL, DEBUG_SECTION)
    assert system.dof_map.ndof == 174
    assert Counter(state.element["element_family"] for state in system.elements.values()) == {
        "FRAME3D": 74,
        "TRUSS3D": 20,
    }
    for node_id in (25, 26, 27):
        assert set(system.dof_map.node_dofs[node_id]) == {
            "UX",
            "UY",
            "UZ",
            "RX",
            "RY",
            "RZ",
        }
    constrained = system.dof_map.constrained_dofs(system.model["supports"])
    free = tuple(index for index in range(system.dof_map.ndof) if index not in set(constrained))
    diagnostics = stiffness_diagnostics(system.K[np.ix_(free, free)])
    assert diagnostics["size"] == 164
    assert diagnostics["full_rank"]
    assert diagnostics["zero_mode_count"] == 0
    assert diagnostics["minimum_eigenvalue"] > diagnostics["zero_tolerance"]
    assert diagnostics["minimum_singular_value"] > diagnostics["zero_tolerance"]

    cases = build_diagnostic_loads(system, inputs.analysis)
    assert set(cases) == {
        "baseline_vertical",
        "unit_longitudinal",
        "unit_transverse",
        "unit_torsion",
        "unit_asymmetric_vertical",
    }
    reports = {name: validate_load_case(system, name, loads) for name, loads in cases.items()}
    assert reports["baseline_vertical"]["maximum_translation_m"] <= 0.24
