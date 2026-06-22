"""Side-effect-free course-level member force recovery and design checks."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

import numpy as np
from numpy.typing import NDArray

from bridge import truss3d
from bridge.assembly import AssembledSystem, ElementState
from bridge.sections import CHSSection

FloatArray = NDArray[np.float64]
FORCE_NAMES = ("N", "Vy", "Vz", "T", "My", "Mz")
DEFAULT_STATIONS = (0.0, 0.25, 0.5, 0.75, 1.0)


@dataclass(frozen=True)
class MemberLoadCase:
    """Distributed FRAME3D loads retained alongside their equivalent nodal loads."""

    case_id: str
    frame_local_line_loads: Mapping[int, FloatArray]
    frame_local_equivalent_loads: Mapping[int, FloatArray]


@dataclass(frozen=True)
class MemberDesignResult:
    members: tuple[dict[str, Any], ...]
    group_controls: dict[str, dict[str, Any]]
    maximum_utilization: float
    controlling_member_id: int


def euler_compression_properties(
    section: CHSSection,
    *,
    E_Pa: float,
    fy_Pa: float,
    length_m: float,
    K: float,
) -> dict[str, float]:
    """Return the transparent Euler-yield compression envelope."""

    if min(E_Pa, fy_Pa, length_m, K) <= 0.0:
        raise ValueError("E, fy, member length, and K must be positive")
    afy = section.A_m2 * fy_Pa
    ncr = math.pi**2 * E_Pa * section.Imin_m4 / (K * length_m) ** 2
    return {
        "Afy_N": afy,
        "Ncr_N": ncr,
        "resistance_N": min(afy, ncr),
        "slenderness": K * length_m / min(section.iy_m, section.iz_m),
    }


def frame_section_utilization(
    *,
    N_N: float,
    My_Nm: float,
    Mz_Nm: float,
    section: CHSSection,
    fy_Pa: float,
    compression_resistance_N: float,
) -> dict[str, float | str | None]:
    """Course-level additive axial and biaxial-bending interaction."""

    denominators = (
        section.A_m2 * fy_Pa,
        section.Wy_m3 * fy_Pa,
        section.Wz_m3 * fy_Pa,
        compression_resistance_N,
    )
    if not all(math.isfinite(value) and value > 0.0 for value in denominators):
        raise ValueError("FRAME3D design denominators must be finite and positive")
    bending = abs(My_Nm) / denominators[1] + abs(Mz_Nm) / denominators[2]
    strength = abs(N_N) / denominators[0] + bending
    if N_N < 0.0:
        stability: float | None = abs(N_N) / compression_resistance_N + bending
        governing = stability
        limit_state = "compression_stability_and_biaxial_bending"
    else:
        stability = None
        governing = strength
        limit_state = "tension_strength_and_biaxial_bending"
    return {
        "strength_utilization": strength,
        "stability_utilization": stability,
        "governing_utilization": governing,
        "governing_limit_state": limit_state,
    }


def _validate_fixed_end_load(
    state: ElementState, line_load: FloatArray, equivalent_load: FloatArray
) -> None:
    from bridge.loads import frame_uniform_equivalent_local

    expected = frame_uniform_equivalent_local(state.length, line_load)
    if not np.allclose(equivalent_load, expected, rtol=1.0e-12, atol=1.0e-10):
        raise ValueError(f"Inconsistent fixed-end load for element {state.element['id']}")


def recover_frame_section_forces(
    state: ElementState,
    element_global_displacement: FloatArray,
    *,
    local_line_load: FloatArray | None = None,
    local_equivalent_load: FloatArray | None = None,
) -> tuple[dict[str, float], ...]:
    """Recover local section resultants; tension N is positive.

    Local end-force convention is ``k_local u_local - f_equivalent``. Section
    resultants act on the positive-x cut face. Local axes are those returned by
    ``frame3d.local_axes``; shear/moment signs follow the kernel DOF ordering
    ``[u, v, w, rx, ry, rz]``.
    """

    if state.local_k is None or state.transform is None:
        raise ValueError("FRAME3D state requires local stiffness and transformation")
    q = np.zeros(3) if local_line_load is None else np.asarray(local_line_load, dtype=float)
    fixed = (
        np.zeros(12)
        if local_equivalent_load is None
        else np.asarray(local_equivalent_load, dtype=float)
    )
    if q.shape != (3,) or fixed.shape != (12,):
        raise ValueError("FRAME3D distributed and equivalent load shapes must be (3,) and (12,)")
    _validate_fixed_end_load(state, q, fixed)
    local_u = state.transform @ np.asarray(element_global_displacement, dtype=float)
    end_force = state.local_k @ local_u - fixed
    length = state.length
    stations = set(DEFAULT_STATIONS)
    for shear_index, line_index in ((1, 1), (2, 2)):
        if abs(q[line_index]) > 1.0e-14:
            root = -end_force[shear_index] / q[line_index]
            if 0.0 < root < length:
                stations.add(root / length)

    samples: list[dict[str, float]] = []
    for ratio in sorted(stations):
        x = ratio * length
        samples.append(
            {
                "x_over_L": ratio,
                "N_N": -end_force[0] - q[0] * x,
                "Vy_N": -end_force[1] - q[1] * x,
                "Vz_N": -end_force[2] - q[2] * x,
                "T_Nm": -end_force[3],
                "My_Nm": end_force[4] - end_force[2] * x - q[2] * x**2 / 2.0,
                "Mz_Nm": -end_force[5] + end_force[1] * x + q[1] * x**2 / 2.0,
            }
        )
    return tuple(samples)


def _extreme(samples: tuple[dict[str, float], ...], key: str) -> dict[str, float]:
    minimum = min(samples, key=lambda sample: sample[key])
    maximum = max(samples, key=lambda sample: sample[key])
    absolute = max(samples, key=lambda sample: abs(sample[key]))
    return {
        "minimum": minimum[key],
        "minimum_x_over_L": minimum["x_over_L"],
        "maximum": maximum[key],
        "maximum_x_over_L": maximum["x_over_L"],
        "absolute_maximum": abs(absolute[key]),
        "absolute_maximum_x_over_L": absolute["x_over_L"],
    }


def _section_matches_state(section: CHSSection, state: ElementState) -> bool:
    return all(
        math.isclose(actual, expected, rel_tol=1.0e-12, abs_tol=1.0e-16)
        for actual, expected in (
            (state.section.A, section.A_m2),
            (state.section.Iy, section.Iy_m4),
            (state.section.Iz, section.Iz_m4),
            (state.section.J, section.J_m4),
        )
    )


def _frame_check(
    system: AssembledSystem,
    state: ElementState,
    displacement: FloatArray,
    section: CHSSection,
    group_id: str,
    load_case: MemberLoadCase,
    fy_Pa: float,
    K: float,
) -> dict[str, Any]:
    element_id = state.element["id"]
    samples = recover_frame_section_forces(
        state,
        displacement[list(state.dofs)],
        local_line_load=load_case.frame_local_line_loads.get(element_id),
        local_equivalent_load=load_case.frame_local_equivalent_loads.get(element_id),
    )
    compression = euler_compression_properties(
        section, E_Pa=system.material.E, fy_Pa=fy_Pa, length_m=state.length, K=K
    )
    evaluations: list[dict[str, Any]] = []
    for sample in samples:
        utilization = frame_section_utilization(
            N_N=sample["N_N"],
            My_Nm=sample["My_Nm"],
            Mz_Nm=sample["Mz_Nm"],
            section=section,
            fy_Pa=fy_Pa,
            compression_resistance_N=compression["resistance_N"],
        )
        evaluations.append(
            {
                **sample,
                **utilization,
            }
        )
    control = max(evaluations, key=lambda item: item["governing_utilization"])
    extrema = {
        name: _extreme(samples, key)
        for name, key in zip(
            FORCE_NAMES,
            ("N_N", "Vy_N", "Vz_N", "T_Nm", "My_Nm", "Mz_Nm"),
            strict=True,
        )
    }
    n_min, n_max = extrema["N"]["minimum"], extrema["N"]["maximum"]
    axial_state = "mixed" if n_min < 0.0 < n_max else ("compression" if n_max < 0.0 else "tension")
    has_compression = n_min < 0.0
    return {
        "member_id": element_id,
        "group_id": group_id,
        "element_family": "FRAME3D",
        "section_id": section.section_id,
        "length_m": state.length,
        "axial_state": axial_state,
        "N_max_N": n_max,
        "N_min_N": n_min,
        "Vy_abs_max_N": extrema["Vy"]["absolute_maximum"],
        "Vz_abs_max_N": extrema["Vz"]["absolute_maximum"],
        "T_abs_max_Nm": extrema["T"]["absolute_maximum"],
        "My_abs_max_Nm": extrema["My"]["absolute_maximum"],
        "Mz_abs_max_Nm": extrema["Mz"]["absolute_maximum"],
        "force_extrema": extrema,
        "section_samples": evaluations,
        "control_x_over_L": control["x_over_L"],
        "control_N_N": control["N_N"],
        "control_My_Nm": control["My_Nm"],
        "control_Mz_Nm": control["Mz_Nm"],
        "Afy_N": compression["Afy_N"],
        "Ncr_N": compression["Ncr_N"] if has_compression else None,
        "resistance_N": compression["resistance_N"] if has_compression else compression["Afy_N"],
        "slenderness": compression["slenderness"] if has_compression else None,
        "strength_utilization": control["strength_utilization"],
        "stability_utilization": control["stability_utilization"],
        "governing_utilization": control["governing_utilization"],
        "governing_limit_state": control["governing_limit_state"],
        "tau_T_max_Pa": extrema["T"]["absolute_maximum"] * (section.D_m / 2.0) / section.J_m4,
        "shear_torsion_design_status": "reported_course_level_non_governing",
        "K": K,
        "mass_kg": section.mass_kg_per_m * state.length,
    }


def _truss_check(
    system: AssembledSystem,
    state: ElementState,
    displacement: FloatArray,
    section: CHSSection,
    group_id: str,
    fy_Pa: float,
    K: float,
) -> dict[str, Any]:
    element_u = displacement[list(state.dofs)]
    assert state.direction is not None
    _, force = truss3d.recover_axial_force(
        element_u, state.direction, state.length, system.material, state.section
    )
    afy = section.A_m2 * fy_Pa
    if force < 0.0:
        compression = euler_compression_properties(
            section, E_Pa=system.material.E, fy_Pa=fy_Pa, length_m=state.length, K=K
        )
        ncr: float | None = compression["Ncr_N"]
        resistance = compression["resistance_N"]
        slenderness: float | None = compression["slenderness"]
        stability: float | None = abs(force) / resistance
        state_name = "compression"
        limit_state = "compression_stability"
    else:
        ncr = None
        resistance = afy
        slenderness = None
        stability = None
        state_name = "tension"
        limit_state = "tension_strength"
    strength = abs(force) / afy
    governing = stability if stability is not None else strength
    return {
        "member_id": state.element["id"],
        "group_id": group_id,
        "element_family": "TRUSS3D",
        "section_id": section.section_id,
        "length_m": state.length,
        "axial_state": state_name,
        "N_max_N": force,
        "N_min_N": force,
        "axial_stress_Pa": force / section.A_m2,
        "end1_axial_force_N": -force,
        "end2_axial_force_N": force,
        "end_force_balance_N": 0.0,
        "Vy_abs_max_N": None,
        "Vz_abs_max_N": None,
        "T_abs_max_Nm": None,
        "My_abs_max_Nm": None,
        "Mz_abs_max_Nm": None,
        "control_x_over_L": None,
        "Afy_N": afy,
        "Ncr_N": ncr,
        "resistance_N": resistance,
        "slenderness": slenderness,
        "strength_utilization": strength,
        "stability_utilization": stability,
        "governing_utilization": governing,
        "governing_limit_state": limit_state,
        "K": K,
        "mass_kg": section.mass_kg_per_m * state.length,
        "bending_design_status": "not_applicable",
        "torsion_design_status": "not_applicable",
    }


def evaluate_member_design(
    system: AssembledSystem,
    displacement: FloatArray,
    task1_config: Mapping[str, Any],
    group_sections: Mapping[str, CHSSection],
    load_case: MemberLoadCase,
    *,
    K: float | None = None,
) -> MemberDesignResult:
    """Evaluate fixed caller-provided sections without mutating or redesigning them."""

    if displacement.shape != (system.dof_map.ndof,):
        raise ValueError("Displacement vector does not match the assembled system")
    groups = task1_config["design_groups"]
    if set(group_sections) != set(groups):
        raise ValueError("Section assignments must match the 26 design groups exactly")
    effective_k = (
        float(task1_config["design_basis"]["effective_length_factor_K"])
        if K is None
        else float(K)
    )
    fy = float(task1_config["design_basis"]["fy_Pa"])
    group_by_element = {
        element_id: group_id for group_id, ids in groups.items() for element_id in ids
    }
    records: list[dict[str, Any]] = []
    for element_id, state in sorted(system.elements.items()):
        group_id = group_by_element[element_id]
        section = group_sections[group_id]
        if not _section_matches_state(section, state):
            raise ValueError(f"Assembled section differs from assignment for element {element_id}")
        if state.element["element_family"] == "FRAME3D":
            record = _frame_check(
                system, state, displacement, section, group_id, load_case, fy, effective_k
            )
        else:
            record = _truss_check(
                system, state, displacement, section, group_id, fy, effective_k
            )
        records.append(record)
    if len(records) != len(system.elements):
        raise ValueError(
            f"Expected {len(system.elements)} active member checks, found {len(records)}"
        )
    controls = {
        group_id: {
            "member_id": control["member_id"],
            "maximum_utilization": control["governing_utilization"],
        }
        for group_id in groups
        for control in [
            max(
                (record for record in records if record["group_id"] == group_id),
                key=lambda record: record["governing_utilization"],
            )
        ]
    }
    overall = max(records, key=lambda record: record["governing_utilization"])
    return MemberDesignResult(
        members=tuple(records),
        group_controls=controls,
        maximum_utilization=overall["governing_utilization"],
        controlling_member_id=overall["member_id"],
    )
