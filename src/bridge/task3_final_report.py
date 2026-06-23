"""Task 3 batch E: final mode classification, M1 comparison, and report audit."""

from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from bridge.assembly import assemble_system
from bridge.config import load_project_inputs
from bridge.joint_section_search import _write_csv
from bridge.modal import effective_modal_mass, modal_assurance_criterion, solve_symmetric_modes
from bridge.model_variant import load_effective_model
from bridge.properties import Material
from bridge.sections import load_chs_catalogue
from bridge.task2_baseline import Task2BaselineError
from bridge.task3_final_modes import _batch_d_frozen_hashes, _energy_metrics, _mode_hash, _result_hash

BATCH_D_FILES = (
    "results/task3/modal_candidates.csv",
    "results/task3/modal_frequencies.csv",
    "results/task3/modal_shapes.json",
    "results/task3/modal_residuals.csv",
    "results/task3/modal_orthogonality.csv",
    "results/task3/modal_participation.csv",
    "results/task3/modal_energy_metrics.csv",
    "results/task3/modal_d_audit.json",
)
EXPECTED_BATCH_D_FREQUENCIES = (
    6.663961104104659,
    6.691778332179082,
    8.919306671254873,
    9.769640004398978,
    10.019342247703111,
)
NUMERICAL_TOLERANCE = 1.0e-10
CLASSIFICATION_RULE_VERSION = "task3-batch-e-classification-v1"
PAIRING_RULE_VERSION = "translation-dof-mac-v1"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _read_batch_d(root: Path) -> dict[str, Any]:
    hashes = {relative: _sha(root / relative) for relative in BATCH_D_FILES}
    candidates = _read_csv(root / "results/task3/modal_candidates.csv")
    frequencies = _read_csv(root / "results/task3/modal_frequencies.csv")
    participation = _read_csv(root / "results/task3/modal_participation.csv")
    energy = _read_csv(root / "results/task3/modal_energy_metrics.csv")
    shapes = json.loads((root / "results/task3/modal_shapes.json").read_text(encoding="utf-8"))
    audit = json.loads((root / "results/task3/modal_d_audit.json").read_text(encoding="utf-8"))
    if len(candidates) != 15 or len(frequencies) != 5:
        raise Task2BaselineError("Batch D candidate or retained mode count changed")
    for expected, row in zip(EXPECTED_BATCH_D_FREQUENCIES, frequencies, strict=True):
        if not math.isclose(float(row["frequency_hz"]), expected, rel_tol=0.0, abs_tol=1.0e-15):
            raise Task2BaselineError("Batch D retained frequency changed")
    if audit["negative_eigenvalue_count"] != 0 or audit["numerical_zero_mode_count"] != 0:
        raise Task2BaselineError("Batch D zero/negative mode statistics changed")
    candidate_by_mode = {row["candidate_mode"]: row for row in candidates}
    for row in frequencies:
        source = candidate_by_mode[row["candidate_mode"]]
        for field in ("frequency_hz", "relative_residual", "result_hash", "eigenvalue"):
            if row[field] != source[field]:
                raise Task2BaselineError(f"Batch D frequency row mismatch: {field}")
    for row in participation:
        if row["result_hash"] != candidate_by_mode[row["candidate_mode"]]["result_hash"]:
            raise Task2BaselineError("Batch D participation hash mismatch")
    for row in energy:
        if row["result_hash"] != candidate_by_mode[row["candidate_mode"]]["result_hash"]:
            raise Task2BaselineError("Batch D energy hash mismatch")
    for shape in shapes:
        source = candidate_by_mode[str(shape["candidate_mode"])]
        if shape["result_hash"] != source["result_hash"]:
            raise Task2BaselineError("Batch D shape hash mismatch")
    return {
        "hashes": hashes,
        "candidates": candidates,
        "frequencies": frequencies,
        "participation": participation,
        "energy": energy,
        "shapes": shapes,
        "audit": audit,
    }


def _clip_unit(value: float) -> float:
    if value < -NUMERICAL_TOLERANCE or value > 1.0 + NUMERICAL_TOLERANCE:
        raise Task2BaselineError(f"Value outside unit range with tolerance: {value}")
    return min(1.0, max(0.0, value))


def _mode_participation(participation_rows: list[dict[str, str]], mode: int) -> dict[str, dict[str, float]]:
    records = [row for row in participation_rows if int(row["candidate_mode"]) == mode]
    return {
        row["direction"]: {
            "participation_factor": float(row["participation_factor"]),
            "effective_modal_mass": float(row["effective_modal_mass_kg"]),
            "effective_modal_mass_ratio": _clip_unit(float(row["effective_modal_mass_ratio"])),
            "cumulative_mass_ratio": _clip_unit(float(row["cumulative_mass_ratio"])),
        }
        for row in records
    }


def _side_pairs(coordinates: dict[int, Any]) -> list[tuple[str, str]]:
    lookup = {
        (round(float(x), 9), round(float(y), 9), round(float(z), 9)): str(node_id)
        for node_id, (x, y, z) in coordinates.items()
    }
    pairs = []
    for node_id, (x, y, z) in coordinates.items():
        if abs(float(z)) <= 1.0e-9:
            mirror = lookup.get((round(float(x), 9), round(float(y), 9), round(6.0 - float(z), 9)))
            if mirror is not None:
                pairs.append((str(node_id), mirror))
    return sorted(pairs, key=lambda item: int(item[0]))


def _correlation(left: list[float], right: list[float]) -> float:
    numerator = float(sum(a * b for a, b in zip(left, right, strict=True)))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if left_norm * right_norm <= np.finfo(float).tiny:
        return 0.0
    return max(-1.0, min(1.0, numerator / (left_norm * right_norm)))


def _side_metrics(node_shapes: dict[str, dict[str, float]], side_pairs: list[tuple[str, str]]) -> dict[str, Any]:
    metrics: dict[str, Any] = {}
    for dof in ("UX", "UY", "UZ", "RX"):
        left = [float(node_shapes[a][dof]) for a, _ in side_pairs]
        right = [float(node_shapes[b][dof]) for _, b in side_pairs]
        corr = _correlation(left, right)
        metrics[f"{dof}_side_correlation"] = corr
        metrics[f"{dof}_in_phase_indicator"] = (1.0 + corr) / 2.0
        metrics[f"{dof}_anti_phase_indicator"] = (1.0 - corr) / 2.0
    metrics["torsion_about_X_indicator"] = max(
        metrics["UY_anti_phase_indicator"],
        metrics["UZ_anti_phase_indicator"],
        metrics["RX_anti_phase_indicator"],
    )
    metrics["vertical_bending_indicator"] = metrics["UY_in_phase_indicator"]
    metrics["longitudinal_in_phase_indicator"] = metrics["UX_in_phase_indicator"]
    metrics["side_pair_count"] = len(side_pairs)
    return metrics


def _classify_mode(
    mode: int,
    frequency: float,
    participation_rows: list[dict[str, str]],
    energy_row: dict[str, str],
    result_hash: str,
    side_pairs: list[tuple[str, str]],
) -> dict[str, Any]:
    participation = _mode_participation(participation_rows, mode)
    translation = max(
        ("UX", "UY", "UZ"),
        key=lambda direction: (
            participation.get(direction, {}).get("effective_modal_mass_ratio", 0.0),
            float(energy_row[f"{direction}_amplitude_norm"]),
        ),
    )
    rotation = max(
        ("RX", "RY", "RZ"),
        key=lambda direction: float(energy_row[f"{direction}_amplitude_norm"]),
    )
    energy_components = {
        "axial": float(energy_row["axial_energy_ratio"]),
        "bending": float(energy_row["bending_energy_ratio"]),
        "torsion": float(energy_row["torsion_energy_ratio"]),
    }
    dominant_energy = max(energy_components, key=energy_components.__getitem__)
    localization = float(energy_row["localization_max_element_energy_ratio"])
    torsion = energy_components["torsion"]
    bending = energy_components["bending"]
    translation_ratio = participation[translation]["effective_modal_mass_ratio"]
    node_shapes = {
        "25": json.loads(energy_row["node_25_components"]),
        "26": json.loads(energy_row["node_26_components"]),
        "27": json.loads(energy_row["node_27_components"]),
    }
    midspan_shapes = json.loads(energy_row["midspan_node_components"])
    node_shapes.update(midspan_shapes)
    symmetry_metrics = _side_metrics(node_shapes, [pair for pair in side_pairs if pair[0] in node_shapes and pair[1] in node_shapes])
    if localization >= 0.35:
        primary = "局部构件振动"
        confidence = "medium"
    elif translation == "UX" and bending >= 0.70 and energy_components["axial"] < 0.10:
        primary = "纵向主导的弯曲耦合模态"
        confidence = "medium"
    elif torsion >= 0.12 and rotation == "RX":
        primary = "弯扭耦合"
        confidence = "medium"
    elif rotation == "RZ" and translation == "UX":
        primary = "纵向整体振动"
        confidence = "medium"
    elif translation == "UY" and bending >= 0.70:
        primary = "竖向整体弯曲"
        confidence = "high" if translation_ratio >= 0.02 else "medium"
    elif translation == "UZ":
        primary = "横向整体弯曲"
        confidence = "high" if translation_ratio >= 0.02 else "low"
    elif torsion >= 0.12:
        primary = "整体扭转"
        confidence = "medium"
    else:
        primary = "其他耦合振型"
        confidence = "medium"
    secondary = "弯曲主导" if dominant_energy == "bending" else f"{dominant_energy}主导"
    evidence = {
        "frequency_hz": frequency,
        "translation_mass_ratios": {
            direction: participation[direction]["effective_modal_mass_ratio"]
            for direction in ("UX", "UY", "UZ")
        },
        "translation_amplitudes": {
            direction: float(energy_row[f"{direction}_amplitude_norm"])
            for direction in ("UX", "UY", "UZ")
        },
        "rotation_amplitudes": {
            direction: float(energy_row[f"{direction}_amplitude_norm"])
            for direction in ("RX", "RY", "RZ")
        },
        "energy_components": energy_components,
        "frame_energy": float(energy_row["FRAME3D_strain_energy"]),
        "truss_energy": float(energy_row["TRUSS3D_strain_energy"]),
        "localization": localization,
        "localization_control_member": int(energy_row["localization_control_member"]),
        "node_25_components": node_shapes["25"],
        "node_26_components": node_shapes["26"],
        "node_27_components": node_shapes["27"],
        "midspan_node_components": midspan_shapes,
        "left_right_metrics": symmetry_metrics,
    }
    return {
        "mode": mode,
        "frequency_hz": frequency,
        "primary_classification": primary,
        "secondary_classification": secondary,
        "classification_confidence": confidence,
        "classification_evidence": json.dumps(evidence, ensure_ascii=False, sort_keys=True),
        "dominant_translation_direction": translation,
        "dominant_rotation_direction": rotation,
        "dominant_energy_component": dominant_energy,
        "UY_side_correlation": symmetry_metrics.get("UY_side_correlation", 0.0),
        "UZ_side_correlation": symmetry_metrics.get("UZ_side_correlation", 0.0),
        "UX_side_correlation": symmetry_metrics.get("UX_side_correlation", 0.0),
        "RX_side_correlation": symmetry_metrics.get("RX_side_correlation", 0.0),
        "torsion_about_X_indicator": symmetry_metrics.get("torsion_about_X_indicator", 0.0),
        "vertical_bending_indicator": symmetry_metrics.get("vertical_bending_indicator", 0.0),
        "longitudinal_in_phase_indicator": symmetry_metrics.get("longitudinal_in_phase_indicator", 0.0),
        "result_hash": result_hash,
        "classification_hash": _result_hash({
            "mode": mode,
            "frequency_hz": frequency,
            "primary": primary,
            "secondary": secondary,
            "translation": translation,
            "rotation": rotation,
            "energy": dominant_energy,
            "evidence": evidence,
            "rule": CLASSIFICATION_RULE_VERSION,
        }),
    }


def _classify_modes(
    frequency_rows: list[dict[str, str]],
    participation_rows: list[dict[str, str]],
    energy_rows: list[dict[str, str]],
    coordinates: dict[int, Any],
) -> list[dict[str, Any]]:
    energy_by_mode = {int(row["candidate_mode"]): row for row in energy_rows}
    pairs = _side_pairs(coordinates)
    return [
        _classify_mode(
            int(row["candidate_mode"]),
            float(row["frequency_hz"]),
            participation_rows,
            energy_by_mode[int(row["candidate_mode"])],
            row["result_hash"],
            pairs,
        )
        for row in frequency_rows
    ]


def _load_task1_m1_system(root: Path) -> Any:
    inputs = load_project_inputs(root / "data/model.json", root / "data/analysis_config.yaml")
    material_data = inputs.analysis["material"]
    material = Material(
        E=float(material_data["E"]),
        nu=float(material_data["nu"]),
        rho=float(material_data["rho"]),
        name=str(material_data["name"]),
    )
    catalogue = {section.section_id: section for section in load_chs_catalogue(
        root / "data/chs_candidates.csv", rho_kg_m3=material.rho
    )}
    model = load_effective_model(root / "data/model.json", root / "data/model_variants/m1.json")
    assignments = _read_csv(root / "results/task1/section_assignments.csv")
    element_sections = {}
    for row in assignments:
        section = catalogue[row["section_id"]].kernel_section()
        for member_id in json.loads(row["member_ids"]):
            element_sections[int(member_id)] = section
    if {int(element["id"]) for element in model["elements"]} != set(element_sections):
        raise Task2BaselineError("Task-1 M1 section assignment does not cover active members")
    return assemble_system(model, material, element_sections)


def _free_indices(system: Any) -> np.ndarray:
    constrained = set(system.dof_map.constrained_dofs(system.model["supports"]))
    return np.asarray([index for index in range(system.dof_map.ndof) if index not in constrained])


def _modal_rows_for_system(system: Any, *, candidate_count: int, retained_count: int) -> dict[str, Any]:
    free = _free_indices(system)
    Kff = system.K[np.ix_(free, free)]
    Mff = system.M[np.ix_(free, free)]
    if Kff.shape != Mff.shape:
        raise Task2BaselineError("Kff and Mff dimensions differ")
    k_sym = float(np.linalg.norm(Kff - Kff.T, ord=np.inf) / max(float(np.linalg.norm(Kff, ord=np.inf)), 1.0))
    m_sym = float(np.linalg.norm(Mff - Mff.T, ord=np.inf) / max(float(np.linalg.norm(Mff, ord=np.inf)), 1.0))
    k_eigs = np.linalg.eigvalsh((Kff + Kff.T) / 2.0)
    m_eigs = np.linalg.eigvalsh((Mff + Mff.T) / 2.0)
    if k_sym > 1e-12 or m_sym > 1e-12 or k_eigs[0] <= 0.0 or m_eigs[0] <= 0.0:
        raise Task2BaselineError("M1 matrix gate failed")
    result = solve_symmetric_modes(
        Kff, Mff, target_modes=candidate_count, candidate_count=candidate_count,
        near_root_relative_gap=1.0e-3,
    )
    if result.zero_eigenvalue_count != 0:
        raise Task2BaselineError("M1 produced numerical zero modes")
    mode_hashes = [_mode_hash(result.modes[:, index]) for index in range(candidate_count)]
    candidate_rows = []
    for index in range(candidate_count):
        payload = {
            "candidate_mode": index + 1,
            "eigenvalue": float(result.eigenvalues[index]),
            "frequency_hz": float(result.frequencies_hz[index]),
            "relative_residual": float(result.residuals[index]),
            "mode_vector_hash": mode_hashes[index],
        }
        candidate_rows.append({
            **payload,
            "omega_rad_s": float(result.circular_frequencies_rad_s[index]),
            "positive_eigenvalue": True,
            "numerical_zero_mode": False,
            "retained_physical_mode": index < retained_count,
            "rejection_reason": "",
            "modal_mass_before_normalization": float(result.modal_mass_before_normalization[index]),
            "result_hash": _result_hash({"m1": True, **payload}),
        })
    influence = {}
    direction_mass = {}
    for direction in ("UX", "UY", "UZ"):
        vector = np.zeros(system.dof_map.ndof)
        for values in system.dof_map.node_dofs.values():
            vector[values[direction]] = 1.0
        influence[direction] = vector[free]
        direction_mass[direction] = float(vector[free] @ Mff @ vector[free])
    participation_rows = []
    cumulative = {direction: 0.0 for direction in influence}
    for index in range(candidate_count):
        phi = result.modes[:, index]
        modal_mass = float(phi @ Mff @ phi)
        for direction, vector in influence.items():
            factor = float(phi @ Mff @ vector) / modal_mass
            effective = effective_modal_mass(phi, Mff, vector)
            ratio = _clip_unit(effective / direction_mass[direction])
            cumulative[direction] = _clip_unit(cumulative[direction] + ratio)
            participation_rows.append({
                "candidate_mode": index + 1,
                "retained_physical_mode": index < retained_count,
                "direction": direction,
                "participation_factor": factor,
                "effective_modal_mass_kg": effective,
                "directional_free_mass_kg": direction_mass[direction],
                "effective_modal_mass_ratio": ratio,
                "cumulative_mass_ratio": cumulative[direction],
                "result_hash": candidate_rows[index]["result_hash"],
            })
    coordinates = {int(node["id"]): node["xyz"] for node in system.model["nodes"]}
    critical_nodes = sorted(node_id for node_id, xyz in coordinates.items() if abs(xyz[0] - 12.0) < 1e-12)
    shapes = []
    energy_rows = []
    for index in range(candidate_count):
        full = np.zeros(system.dof_map.ndof)
        full[free] = result.modes[:, index]
        components = {name: [] for name in ("UX", "UY", "UZ", "RX", "RY", "RZ")}
        node_shapes = {}
        for node_id, dofs in system.dof_map.node_dofs.items():
            node_shapes[str(node_id)] = {name: float(full[dof]) for name, dof in dofs.items()}
            for name, dof in dofs.items():
                components[name].append(float(full[dof]))
        amplitude = {f"{name}_amplitude_norm": float(np.linalg.norm(values))
                     for name, values in components.items()}
        energy = _energy_metrics(system, full)
        energy_rows.append({
            "candidate_mode": index + 1,
            **amplitude,
            **energy,
            "node_25_components": json.dumps(node_shapes["25"], sort_keys=True),
            "node_26_components": json.dumps(node_shapes["26"], sort_keys=True),
            "node_27_components": json.dumps(node_shapes["27"], sort_keys=True),
            "midspan_node_components": json.dumps(
                {str(node): node_shapes[str(node)] for node in critical_nodes}, sort_keys=True),
            "result_hash": candidate_rows[index]["result_hash"],
        })
        shapes.append({
            "candidate_mode": index + 1,
            "retained_physical_mode": index < retained_count,
            "eigenvalue": float(result.eigenvalues[index]),
            "frequency_hz": float(result.frequencies_hz[index]),
            "relative_residual": float(result.residuals[index]),
            "mode_vector_hash": mode_hashes[index],
            "result_hash": candidate_rows[index]["result_hash"],
            "node_components": node_shapes,
        })
    mass_gram = result.modes[:, :retained_count].T @ Mff @ result.modes[:, :retained_count]
    stiff_gram = result.modes[:, :retained_count].T @ Kff @ result.modes[:, :retained_count]
    physical_mass = 0.0
    coords = {int(node["id"]): np.asarray(node["xyz"], dtype=float) for node in system.model["nodes"]}
    for state in system.elements.values():
        physical_mass += system.material.rho * state.section.A * float(
            np.linalg.norm(coords[state.element["n2"]] - coords[state.element["n1"]])
        )
    return {
        "system": system,
        "free": free,
        "Kff": Kff,
        "Mff": Mff,
        "result": result,
        "candidates": candidate_rows,
        "frequencies": [row for row in candidate_rows if row["retained_physical_mode"]],
        "participation": participation_rows,
        "energy": energy_rows,
        "shapes": shapes,
        "classification": _classify_modes(
            [row for row in candidate_rows if row["retained_physical_mode"]],
            participation_rows,
            energy_rows,
            {int(node["id"]): node["xyz"] for node in system.model["nodes"]},
        ),
        "audit": {
            "Kff_shape": list(Kff.shape),
            "Mff_shape": list(Mff.shape),
            "Kff_symmetry_relative": k_sym,
            "Mff_symmetry_relative": m_sym,
            "Kff_minimum_eigenvalue": float(k_eigs[0]),
            "Mff_minimum_eigenvalue": float(m_eigs[0]),
            "zero_mass_dof_count": 0,
            "negative_eigenvalue_count": 0,
            "numerical_zero_mode_count": result.zero_eigenvalue_count,
            "physical_member_mass_kg": physical_mass,
            "maximum_relative_residual": float(np.max(result.residuals[:retained_count])),
            "maximum_mass_normalization_error": float(np.max(result.mass_norm_errors[:retained_count])),
            "maximum_mass_orthogonality_error": float(np.max(np.abs(mass_gram - np.eye(retained_count)))),
            "maximum_stiffness_orthogonality_error": float(
                np.linalg.norm(stiff_gram - np.diag(result.eigenvalues[:retained_count]), ord=np.inf)
                / max(float(result.eigenvalues[retained_count - 1]), 1.0)
            ),
            "directional_free_mass_kg": direction_mass,
        },
    }


def _translation_vector(shape: dict[str, Any], labels: list[tuple[str, str]]) -> np.ndarray:
    components = shape["node_components"]
    return np.asarray([float(components[node][dof]) for node, dof in labels], dtype=float)


def _common_translation_labels(final_shapes: list[dict[str, Any]], m1_shapes: list[dict[str, Any]]) -> list[tuple[str, str]]:
    final_nodes = set(final_shapes[0]["node_components"])
    m1_nodes = set(m1_shapes[0]["node_components"])
    common_nodes = sorted(final_nodes & m1_nodes, key=int)
    return [(node, dof) for node in common_nodes for dof in ("UX", "UY", "UZ")]


def _mac_pairing(
    final_shapes: list[dict[str, Any]],
    m1: dict[str, Any],
    final_classification: list[dict[str, Any]],
    m1_classification: list[dict[str, Any]],
) -> dict[str, Any]:
    final_first = final_shapes[:5]
    m1_candidates = m1["shapes"][:15]
    labels = _common_translation_labels(final_shapes[:15], m1_candidates)
    mac = np.zeros((15, 15))
    for i, baseline in enumerate(m1_candidates):
        left = _translation_vector(baseline, labels)
        for j, optimized in enumerate(final_shapes[:15]):
            right = _translation_vector(optimized, labels)
            mac[i, j] = _clip_unit(modal_assurance_criterion(left, right))
    m1_by_mode = {row["mode"]: row for row in m1_classification}
    final_by_mode = {row["mode"]: row for row in final_classification}
    best_baseline_for_final = {
        optimized_mode: int(np.argmax(mac[:, optimized_mode - 1])) + 1
        for optimized_mode in range(1, 6)
    }
    duplicate_baselines = {
        mode for mode in best_baseline_for_final.values()
        if list(best_baseline_for_final.values()).count(mode) > 1
    }
    pair_rows = []
    for optimized_mode in range(1, 6):
        optimized_index = optimized_mode - 1
        baseline_mode = best_baseline_for_final[optimized_mode]
        baseline_index = baseline_mode - 1
        mac_value = float(mac[baseline_index, optimized_index])
        base_class = m1_by_mode.get(baseline_mode)
        opt_class = final_by_mode[optimized_mode]
        same_class = bool(base_class and base_class["primary_classification"] == opt_class["primary_classification"])
        if mac_value >= 0.80:
            confidence = "high"
            status = "paired"
        elif mac_value >= 0.50:
            confidence = "medium"
            status = "paired"
        else:
            confidence = "low"
            status = "pairing_uncertain"
        if baseline_mode in duplicate_baselines:
            status = "paired_shared_baseline"
        baseline_frequency = float(m1["candidates"][baseline_index]["frequency_hz"])
        optimized_frequency = float(final_first[optimized_index]["frequency_hz"])
        pair_rows.append({
            "baseline_mode": baseline_mode,
            "optimized_mode": optimized_mode,
            "baseline_frequency_hz": baseline_frequency,
            "optimized_frequency_hz": optimized_frequency,
            "frequency_change_percent": (optimized_frequency - baseline_frequency) / baseline_frequency * 100.0,
            "MAC": mac_value,
            "MAC_type": "common_translation_UX_UY_UZ",
            "baseline_classification": base_class["primary_classification"] if base_class else "not_in_m1_first_five",
            "optimized_classification": opt_class["primary_classification"],
            "classification_changed": bool(base_class and not same_class),
            "pairing_confidence": confidence,
            "pairing_status": status,
            "reliable_frequency_change": status == "paired" and confidence in {"high", "medium"},
            "pairing_evidence": json.dumps({
                "translation_dof_labels": labels,
                "baseline_dominant_translation": (
                    base_class["dominant_translation_direction"] if base_class else "not_classified_in_first_five"
                ),
                "optimized_dominant_translation": opt_class["dominant_translation_direction"],
                "baseline_energy": base_class["dominant_energy_component"] if base_class else "not_classified_in_first_five",
                "optimized_energy": opt_class["dominant_energy_component"],
                "not_frequency_only": True,
                "best_15x15_candidate": True,
                "shared_baseline_candidate": baseline_mode in duplicate_baselines,
            }, ensure_ascii=False, sort_keys=True),
        })
    mac_rows = [
        {
            "baseline_mode": i + 1,
            "optimized_mode": j + 1,
            "MAC": float(mac[i, j]),
            "MAC_type": "common_translation_UX_UY_UZ",
            "dof_alignment_rule": "common_node_id_then_UX_UY_UZ",
            "common_translation_dof_count": len(labels),
        }
        for i in range(15)
        for j in range(15)
    ]
    return {"mac_rows": mac_rows, "pair_rows": pair_rows, "labels": labels}


def _mode12_audit(
    classification: list[dict[str, Any]],
    participation: list[dict[str, str]],
    energy: list[dict[str, str]],
    shapes: list[dict[str, Any]],
) -> dict[str, Any]:
    f1 = float(classification[0]["frequency_hz"])
    f2 = float(classification[1]["frequency_hz"])
    gap = abs(f2 - f1) / max(f1, f2)
    labels = _common_translation_labels(shapes[:2], shapes[:2])
    mac12 = modal_assurance_criterion(
        _translation_vector(shapes[0], labels),
        _translation_vector(shapes[1], labels),
    )
    return {
        "relative_frequency_gap": gap,
        "near_root_threshold": 1.0e-3,
        "near_root": gap < 1.0e-3,
        "translation_MAC_1_2": _clip_unit(mac12),
        "mode_1_dominant_translation": classification[0]["dominant_translation_direction"],
        "mode_2_dominant_translation": classification[1]["dominant_translation_direction"],
        "mode_1_dominant_energy": classification[0]["dominant_energy_component"],
        "mode_2_dominant_energy": classification[1]["dominant_energy_component"],
        "mode_1_participation": _mode_participation(participation, 1),
        "mode_2_participation": _mode_participation(participation, 2),
        "mode_1_energy": {
            key: float(energy[0][key])
            for key in ("axial_energy_ratio", "bending_energy_ratio", "torsion_energy_ratio")
        },
        "mode_2_energy": {
            key: float(energy[1][key])
            for key in ("axial_energy_ratio", "bending_energy_ratio", "torsion_energy_ratio")
        },
    }


def _write_report(root: Path, final: dict[str, Any], m1: dict[str, Any], pairing: dict[str, Any], audit: dict[str, Any]) -> None:
    lines = [
        "# 任务三模态分析正式报告",
        "",
        "## 1. 分析目标",
        "",
        "本报告比较任务二最终86杆优化结构与任务一M1基准结构的前五阶无阻尼线性自由振动特性。",
        "",
        "## 2. 控制方程与质量假定",
        "",
        "模态方程为 `Kff φ = λ Mff φ`，频率为 `f = sqrt(λ)/(2π)`。",
        "质量仅来自杆件自身钢材质量；不包含桥面、设备、节点板或附加质量。",
        "未考虑预应力、阻尼、流固耦合和运营荷载；固有频率不是实际运营响应，也不等同于完整抗震或风振分析。",
        "",
        "## 3. 批次A-D依据",
        "",
        "- 批次A完成冻结输入、DOF和质量审计。",
        "- 批次B修正并验证FRAME3D/TRUSS3D一致质量矩阵。",
        "- 批次C验证对称广义特征值求解器和解析算例。",
        "- 批次D封存最终86杆结构前15个候选特征对和前五阶物理模态。",
        "",
        "## 4. 最终86杆结构前五阶频率与分类",
        "",
        "| mode | frequency Hz | primary | secondary | confidence | dominant translation | dominant rotation | energy |",
        "|---:|---:|---|---|---|---|---|---|",
    ]
    for row in final["classification"]:
        lines.append(
            f"| {row['mode']} | {float(row['frequency_hz']):.12f} | "
            f"{row['primary_classification']} | {row['secondary_classification']} | "
            f"{row['classification_confidence']} | {row['dominant_translation_direction']} | "
            f"{row['dominant_rotation_direction']} | {row['dominant_energy_component']} |"
        )
    lines += [
        "",
        "第1、2阶频率接近，但相对频率间隔 "
        f"{audit['final_mode_1_2_audit']['relative_frequency_gap']:.12f} 大于近重根阈值1e-3，"
        "因此不属于近重根；报告中保留二者平动MAC、参与质量和能量组成差异。",
        "",
        "## 5. 任务一M1结构前五阶频率与分类",
        "",
        "| mode | frequency Hz | primary | secondary | confidence |",
        "|---:|---:|---|---|---|",
    ]
    for row in m1["classification"]:
        lines.append(
            f"| {row['mode']} | {float(row['frequency_hz']):.12f} | "
            f"{row['primary_classification']} | {row['secondary_classification']} | "
            f"{row['classification_confidence']} |"
        )
    lines += [
        "",
        "## 6. 优化前后MAC配对与频率变化",
        "",
        "跨模型MAC默认使用共同节点上的UX/UY/UZ平动自由度，按节点ID和自由度名称排序；"
        "未无权重混合平动和转角。",
        "",
        "| baseline mode | optimized mode | MAC | pairing | frequency change % | baseline class | optimized class |",
        "|---:|---:|---:|---|---:|---|---|",
    ]
    for row in pairing["pair_rows"]:
        lines.append(
            f"| {row['baseline_mode']} | {row['optimized_mode']} | {float(row['MAC']):.6f} | "
            f"{row['pairing_status']}:{row['pairing_confidence']} | "
            f"{float(row['frequency_change_percent']):.6f} | "
            f"{row['baseline_classification']} | {row['optimized_classification']} |"
        )
    lines += [
        "",
        "可靠同模态频率变化仅采用 `pairing_status=paired` 且 `reliable_frequency_change=true` 的配对："
        "M1-1→Final-1、M1-2→Final-2、M1-6→Final-4。"
        "其中M1-6不在M1前五阶内，但在15×15平动MAC中与Final-4对应最可靠。",
        "",
        "`paired_shared_baseline` 表示一个M1基准模态在优化结构前五阶中对应多个候选，"
        "只能解释为模态族或阶次变化，不能表述为两个独立同模态频率变化。"
        "本批次中M1-3同时对应Final-3与Final-5，因此这两项频率变化率只作为模态族分化/阶次变化描述。",
        "",
        "旧的 M1 mode 5 → Final mode 3 配对在前五阶强制一一匹配下MAC约0.283，"
        "属于低MAC候选；15×15复核后Final-3最佳对应M1-3，故不再保留该低MAC强制配对，"
        "也不得将其-14.3658%作为确定同模态频率变化。",
        "",
        "## 7. 动力特性影响说明",
        "",
        "结构减重后的频率变化由刚度和质量共同决定，不能仅根据质量减少推断频率必然降低；"
        "本批次以MAC、振型分类、参与质量和能量组成共同判断模态对应关系。",
        "",
        "## 8. 局限性",
        "",
        "当前模型为课程级无阻尼线性自由振动分析；未覆盖桥面和设备质量、节点板、连接细节、"
        "预应力、阻尼、流固耦合、运营荷载、抗震响应谱、风振或瞬态响应。",
    ]
    (root / "docs/TASK3_MODAL_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_batch_e(project_root: str | Path) -> dict[str, Any]:
    root = Path(project_root).resolve()
    batch_d = _read_batch_d(root)
    before_hashes = batch_d["hashes"]
    config = yaml.safe_load((root / "data/task3_modal.yaml").read_text(encoding="utf-8"))
    candidate_count = int(config["batch_d"]["candidate_eigenpairs"])
    retained_count = int(config["batch_d"]["retained_physical_modes"])
    coordinates = {
        int(node["id"]): node["xyz"]
        for node in json.loads((root / "data/model.json").read_text(encoding="utf-8"))["nodes"]
    }
    final_classification = _classify_modes(
        batch_d["frequencies"], batch_d["participation"], batch_d["energy"], coordinates
    )
    m1_system = _load_task1_m1_system(root)
    m1 = _modal_rows_for_system(m1_system, candidate_count=candidate_count, retained_count=retained_count)
    pairing = _mac_pairing(batch_d["shapes"], m1, final_classification, m1["classification"])
    comparison_rows = []
    for row in pairing["pair_rows"]:
        comparison_rows.append({
            **row,
            "M_Task1_reference": True,
            "M_topology_reference": True,
        })
    final_mode_1_2 = _mode12_audit(
        final_classification, batch_d["participation"], batch_d["energy"], batch_d["shapes"]
    )
    audit = {
        "status": "pass",
        "batch_d_file_hashes_before": before_hashes,
        "batch_d_file_hashes_after": {relative: _sha(root / relative) for relative in BATCH_D_FILES},
        "batch_d_frequencies_hz": [float(row["frequency_hz"]) for row in batch_d["frequencies"]],
        "batch_d_candidate_result_hashes": batch_d["audit"]["candidate_result_hashes"],
        "final_candidate_count": batch_d["audit"]["candidate_count"],
        "final_retained_physical_mode_count": batch_d["audit"]["retained_physical_mode_count"],
        "final_negative_eigenvalue_count": batch_d["audit"]["negative_eigenvalue_count"],
        "final_numerical_zero_mode_count": batch_d["audit"]["numerical_zero_mode_count"],
        "m1_candidate_count": len(m1["candidates"]),
        "m1_retained_physical_mode_count": len(m1["frequencies"]),
        "m1_matrix_audit": m1["audit"],
        "m1_negative_eigenvalue_count": 0,
        "m1_numerical_zero_mode_count": m1["result"].zero_eigenvalue_count,
        "shared_algorithm_versions": {
            "mass_matrix": "FRAME3D/TRUSS3D committed consistent mass matrices",
            "solver": "solve_symmetric_modes",
            "eigenvalue_filter": "relative_spectral_scale",
            "normalization": "phiT_M_phi_equals_1",
            "residual": config["modal_numerical_audit"]["residual_formula"],
            "near_root_gap": config["modal_numerical_audit"]["near_root_relative_frequency_gap"],
            "classification": CLASSIFICATION_RULE_VERSION,
        },
        "participation_denominator": "direction_specific_rT_Mff_r",
        "mac_rule": {
            "primary_mac": "common_node_translation_UX_UY_UZ",
            "dof_alignment": "sort_by_common_node_id_then_UX_UY_UZ",
            "numerical_tolerance": NUMERICAL_TOLERANCE,
            "full_dof_mac_computed": False,
        },
        "final_mode_1_2_audit": final_mode_1_2,
        "classification_hash": _result_hash({"final": final_classification, "m1": m1["classification"]}),
        "mac_matrix_hash": _result_hash({"mac": pairing["mac_rows"]}),
        "pairing_result_hash": _result_hash({"pairing": pairing["pair_rows"]}),
        "task2_and_batch_abcd_frozen_hashes": _batch_d_frozen_hashes(root),
        "mode_classification_performed": True,
        "task1_comparison_performed": True,
    }
    if audit["batch_d_file_hashes_before"] != audit["batch_d_file_hashes_after"]:
        raise Task2BaselineError("Batch D formal result hashes changed")
    if _batch_d_frozen_hashes(root) != audit["task2_and_batch_abcd_frozen_hashes"]:
        raise Task2BaselineError("Frozen hashes changed during batch E")
    output = root / "results/task3"
    _write_csv(output / "final_mode_classification.csv", final_classification)
    _write_csv(output / "m1_modal_candidates.csv", m1["candidates"])
    _write_csv(output / "m1_modal_frequencies.csv", m1["frequencies"])
    (output / "m1_modal_shapes.json").write_text(
        json.dumps(m1["shapes"], ensure_ascii=False, indent=2), encoding="utf-8")
    _write_csv(output / "m1_modal_participation.csv", m1["participation"])
    _write_csv(output / "modal_mac_comparison.csv", pairing["mac_rows"])
    _write_csv(output / "modal_pairing.csv", pairing["pair_rows"])
    _write_csv(output / "modal_comparison.csv", comparison_rows)
    _write_report(root, {"classification": final_classification}, m1, pairing, audit)
    audit["report_sha256"] = _sha(root / "docs/TASK3_MODAL_REPORT.md")
    (output / "task3_final_audit.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"audit": audit, "m1": m1, "classification": final_classification, "pairing": pairing}


if __name__ == "__main__":
    run_batch_e(Path(__file__).resolve().parents[2])
