"""T0 topology audit: no member deletion and no deleted-topology finite-element solve."""

from __future__ import annotations

import copy
import csv
import hashlib
import json
import math
from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

import numpy as np
import yaml

from bridge.assembly import AssembledSystem, assemble_system
from bridge.config import load_project_inputs
from bridge.joint_section_search import _write_csv
from bridge.loads import structural_self_weight
from bridge.model_variant import load_effective_model
from bridge.properties import Material
from bridge.static import solve_static, stiffness_diagnostics
from bridge.task2_baseline import (
    GroupSectionAssignment,
    Task2Baseline,
    Task2BaselineError,
    load_task2_baseline,
)


@dataclass(frozen=True)
class SymmetryGroup:
    symmetry_group_id: str
    member_ids: tuple[int, ...]
    symmetry_basis: str
    element_family: str
    preserves_x_mirror: bool
    preserves_z_mirror: bool
    preserves_y_axis_180_rotation: bool


@dataclass(frozen=True)
class TopologyCandidateGroup:
    topology_group_id: str
    member_ids: tuple[int, ...]
    symmetry_basis: str
    structural_role: str
    element_family: str
    total_mass_kg: float
    mandatory_or_candidate: str
    deletion_mode: str
    alternative_set_id: str
    mutually_exclusive_with: str
    equivalence_class_id: str
    canonical_representative: bool
    mirror_equivalent_group_id: str
    topology_equivalent: bool
    mass_equivalent: bool
    numerical_equivalence: str
    quick_gate_passed: bool
    quick_gate_failures: tuple[str, ...]
    engineering_reason: str


@dataclass(frozen=True)
class TopologyAuditResult:
    mandatory_members: tuple[dict[str, Any], ...]
    candidate_groups: tuple[TopologyCandidateGroup, ...]
    symmetry_groups: tuple[SymmetryGroup, ...]
    member_metrics: tuple[dict[str, Any], ...]
    screening_rules: dict[str, Any]
    baseline_hashes: dict[str, str]


def element_strain_energy(element_stiffness: np.ndarray, element_displacement: np.ndarray) -> float:
    """Return the finite-element elastic strain energy for one member."""

    return 0.5 * float(element_displacement @ element_stiffness @ element_displacement)


def deletion_displacement_sensitivity(kff: np.ndarray, residual: np.ndarray) -> np.ndarray:
    """First derivative of displacement for proportional element removal."""

    return np.linalg.solve(kff, residual)


def minimum_stiffness_loss(element_stiffness: np.ndarray, mode: np.ndarray) -> float:
    """First-order loss in the minimum stiffness eigenvalue."""

    return float(mode @ element_stiffness @ mode)


def load_topology_audit_config(path: str | Path) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as stream:
        config = yaml.safe_load(stream)
    if not isinstance(config, dict) or config.get("schema_version") != 1:
        raise Task2BaselineError("Unsupported T0 topology-audit configuration")
    scope = config.get("scope", {})
    if not scope.get("audit_only") or scope.get("delete_members"):
        raise Task2BaselineError("T0 must remain a non-deleting audit")
    if scope.get("run_deleted_topology_fea") or scope.get("modal_analysis"):
        raise Task2BaselineError("T0 cannot run deleted-topology FEA or modal analysis")
    symmetry = config["symmetry"]
    if symmetry["allow_x_only"] or symmetry["allow_z_only"]:
        raise Task2BaselineError("Single-axis-only topology symmetry is prohibited")
    return config


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _protected_hashes(root: Path) -> dict[str, str]:
    paths = [
        root / "data/model.json",
        root / "data/model_variants/m1.json",
        root / "docs/TASK1_DESIGN_REPORT.md",
        root / "results/task2/batch_a_baseline_gate.json",
        *sorted((root / "results/task1").glob("*")),
        *sorted((root / "results/task2/section_search").glob("*")),
        *sorted((root / "results/task2/joint_section_search").glob("*")),
    ]
    return {
        path.relative_to(root).as_posix(): _sha256(path)
        for path in paths
        if path.is_file()
    }


def _load_fixed_vector(
    baseline: Task2Baseline, summary_path: Path
) -> tuple[tuple[GroupSectionAssignment, ...], dict[str, Any]]:
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    vector = tuple(
        sorted(
            (GroupSectionAssignment(**record) for record in summary["final_section_vector"]),
            key=lambda record: record.group_id,
        )
    )
    if len(vector) != 26:
        raise Task2BaselineError("Fixed topology must contain 26 section groups")
    if float(summary["M_section_kg"]) != float(summary["M_section_single_kg"]):
        raise Task2BaselineError("T0 requires the frozen Batch-C fixed-topology result")
    for record in vector:
        if baseline.candidate_chain[record.section_index].section_id != record.section_id:
            raise Task2BaselineError("Fixed-topology section index/ID mismatch")
    return vector, summary


def _material(config: Mapping[str, Any]) -> Material:
    item = config["material"]
    return Material(
        E=float(item["E"]),
        nu=float(item["nu"]),
        rho=float(item["rho"]),
        name=str(item["name"]),
    )


def _assemble_fixed_system(
    baseline: Task2Baseline,
    model: dict[str, Any],
    analysis: Mapping[str, Any],
    vector: tuple[GroupSectionAssignment, ...],
) -> AssembledSystem:
    sections = {
        item.group_id: baseline.candidate_chain[item.section_index].kernel_section()
        for item in vector
    }
    element_sections = {
        member_id: sections[group.group_id]
        for group in baseline.design_groups
        for member_id in group.member_ids
    }
    return assemble_system(model, _material(analysis), element_sections)


def _coordinate_maps(model: Mapping[str, Any]) -> tuple[
    dict[int, tuple[float, float, float]], dict[tuple[float, float, float], int], float, float
]:
    coordinates = {
        int(node["id"]): tuple(float(value) for value in node["xyz"])
        for node in model["nodes"]
    }
    reverse = {coordinate: node_id for node_id, coordinate in coordinates.items()}
    xs = [value[0] for value in coordinates.values()]
    zs = [value[2] for value in coordinates.values()]
    return coordinates, reverse, (min(xs) + max(xs)) / 2.0, (min(zs) + max(zs)) / 2.0


def build_member_symmetry_maps(model: Mapping[str, Any]) -> dict[str, dict[int, int]]:
    coordinates, reverse, center_x, center_z = _coordinate_maps(model)
    elements = {int(element["id"]): element for element in model["elements"]}
    edges = {
        tuple(sorted((int(element["n1"]), int(element["n2"])))): int(element["id"])
        for element in model["elements"]
    }

    def mapped_member(member_id: int, mode: str) -> int:
        endpoints = []
        for node_id in (elements[member_id]["n1"], elements[member_id]["n2"]):
            x, y, z = coordinates[int(node_id)]
            if mode in {"x", "y180"}:
                x = 2.0 * center_x - x
            if mode in {"z", "y180"}:
                z = 2.0 * center_z - z
            try:
                endpoints.append(reverse[(x, y, z)])
            except KeyError as exc:
                raise Task2BaselineError(f"Missing {mode} mirror node for member {member_id}") from exc
        edge = tuple(sorted(endpoints))
        if edge not in edges:
            raise Task2BaselineError(f"Missing {mode} mirror member for {member_id}")
        mapped = edges[edge]
        if elements[mapped]["element_family"] != elements[member_id]["element_family"]:
            raise Task2BaselineError("Symmetry mapping crossed element families")
        return mapped

    return {
        mode: {member_id: mapped_member(member_id, mode) for member_id in elements}
        for mode in ("x", "z", "y180")
    }


def _orbit(seed: int, maps: Mapping[str, Mapping[int, int]], modes: Iterable[str]) -> tuple[int, ...]:
    values = {seed}
    changed = True
    while changed:
        changed = False
        for member_id in tuple(values):
            for mode in modes:
                mapped = maps[mode][member_id]
                if mapped not in values:
                    values.add(mapped)
                    changed = True
    return tuple(sorted(values))


def build_symmetry_groups(model: Mapping[str, Any]) -> tuple[SymmetryGroup, ...]:
    maps = build_member_symmetry_maps(model)
    elements = {int(element["id"]): element for element in model["elements"]}
    records: list[SymmetryGroup] = []
    full_orbits = sorted({_orbit(member_id, maps, ("x", "z")) for member_id in elements})
    for orbit in full_orbits:
        records.append(
            SymmetryGroup(
                f"FULL_XZ_{orbit[0]:03d}", orbit, "full_x_z_mirror",
                str(elements[orbit[0]]["element_family"]), True, True, True,
            )
        )
    blue_ids = {
        member_id
        for member_id, element in elements.items()
        if element["element_family"] == "TRUSS3D"
    }
    rotation_orbits = sorted({_orbit(member_id, maps, ("y180",)) for member_id in blue_ids})
    for orbit in rotation_orbits:
        records.append(
            SymmetryGroup(
                f"BLUE_Y180_{orbit[0]:03d}", orbit, "y_axis_180_rotation",
                "TRUSS3D", False, False, True,
            )
        )
    return tuple(records)


def _adjacency(model: Mapping[str, Any], removed: frozenset[int] = frozenset()) -> dict[int, set[int]]:
    graph = {int(node["id"]): set() for node in model["nodes"]}
    for element in model["elements"]:
        if int(element["id"]) in removed:
            continue
        a, b = int(element["n1"]), int(element["n2"])
        graph[a].add(b)
        graph[b].add(a)
    return graph


def _reachable(graph: Mapping[int, set[int]], starts: Iterable[int]) -> set[int]:
    visited = set(int(item) for item in starts)
    queue = deque(visited)
    while queue:
        node = queue.popleft()
        for neighbor in graph[node]:
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append(neighbor)
    return visited


def _edge_disjoint_path_count(model: Mapping[str, Any], source: int, sink: int, skip: int) -> int:
    edges = [
        (int(element["n1"]), int(element["n2"]))
        for element in model["elements"]
        if int(element["id"]) != skip
    ]
    capacity: dict[tuple[int, int], int] = defaultdict(int)
    adjacency: dict[int, set[int]] = defaultdict(set)
    for a, b in edges:
        capacity[(a, b)] += 1
        capacity[(b, a)] += 1
        adjacency[a].add(b)
        adjacency[b].add(a)
    flow: dict[tuple[int, int], int] = defaultdict(int)
    value = 0
    while True:
        parent = {source: -1}
        queue = deque([source])
        while queue and sink not in parent:
            a = queue.popleft()
            for b in sorted(adjacency[a]):
                if b not in parent and capacity[(a, b)] - flow[(a, b)] > 0:
                    parent[b] = a
                    queue.append(b)
        if sink not in parent:
            return value
        node = sink
        while node != source:
            previous = parent[node]
            flow[(previous, node)] += 1
            flow[(node, previous)] -= 1
            node = previous
        value += 1


def _support_to_load_edge_connectivity(
    model: Mapping[str, Any], load_node: int, skip: int
) -> int:
    supports = {
        int(node_id)
        for support in model["supports"].values()
        for node_id in support["nodes"]
    }
    sink = -1
    capacity: dict[tuple[int, int], int] = defaultdict(int)
    adjacency: dict[int, set[int]] = defaultdict(set)
    for element in model["elements"]:
        if int(element["id"]) == skip:
            continue
        a, b = int(element["n1"]), int(element["n2"])
        capacity[(a, b)] += 1
        capacity[(b, a)] += 1
        adjacency[a].add(b)
        adjacency[b].add(a)
    for support in supports:
        capacity[(support, sink)] = 100
        adjacency[support].add(sink)
        adjacency[sink].add(support)
    flow: dict[tuple[int, int], int] = defaultdict(int)
    value = 0
    while True:
        parent = {load_node: -2}
        queue = deque([load_node])
        while queue and sink not in parent:
            node = queue.popleft()
            for neighbor in sorted(adjacency[node]):
                if neighbor not in parent and capacity[(node, neighbor)] - flow[(node, neighbor)] > 0:
                    parent[neighbor] = node
                    queue.append(neighbor)
        if sink not in parent:
            return value
        node = sink
        while node != load_node:
            previous = parent[node]
            flow[(previous, node)] += 1
            flow[(node, previous)] -= 1
            node = previous
        value += 1


def _truss_direction_ranks(
    model: Mapping[str, Any], removed: frozenset[int] = frozenset()
) -> dict[int, int]:
    coordinates = {
        int(node["id"]): np.asarray(node["xyz"], dtype=float) for node in model["nodes"]
    }
    incident: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for element in model["elements"]:
        if int(element["id"]) in removed:
            continue
        incident[int(element["n1"])].append(element)
        incident[int(element["n2"])].append(element)
    ranks = {}
    for node_id, members in incident.items():
        if members and all(item["element_family"] == "TRUSS3D" for item in members):
            directions = []
            for item in members:
                other = int(item["n2"]) if int(item["n1"]) == node_id else int(item["n1"])
                vector = coordinates[other] - coordinates[node_id]
                directions.append(vector / np.linalg.norm(vector))
            ranks[node_id] = int(np.linalg.matrix_rank(np.asarray(directions), tol=1.0e-10))
    return ranks


def _quick_gate(
    model: Mapping[str, Any], member_ids: tuple[int, ...], mandatory: set[int]
) -> tuple[str, ...]:
    failures = []
    removed = frozenset(member_ids)
    if removed & mandatory:
        failures.append("contains_mandatory_member")
    graph = _adjacency(model, removed)
    supports = {
        int(node_id)
        for support in model["supports"].values()
        for node_id in support["nodes"]
    }
    reachable = _reachable(graph, supports)
    all_nodes = {int(node["id"]) for node in model["nodes"]}
    if reachable != all_nodes:
        failures.append("support_connectivity_or_hanging_substructure")
    if any(not neighbors for neighbors in graph.values()):
        failures.append("isolated_node")
    load_nodes = {int(value) for value in model["load_nodes"]}
    if not load_nodes <= reachable:
        failures.append("support_to_load_node_connectivity")
    baseline_ranks = _truss_direction_ranks(model)
    candidate_ranks = _truss_direction_ranks(model, removed)
    for node_id, rank in candidate_ranks.items():
        if rank < baseline_ranks.get(node_id, 3):
            failures.append(f"truss_direction_rank_node_{node_id}")
    remaining = [
        element for element in model["elements"] if int(element["id"]) not in removed
    ]
    for node_id in (25, 26, 27):
        incident_frame = [
            element for element in remaining
            if element["element_family"] == "FRAME3D"
            and node_id in {int(element["n1"]), int(element["n2"])}
        ]
        if not incident_frame:
            failures.append(f"control_node_{node_id}_lost_frame_stiffness")
    coordinates = {
        int(node["id"]): np.asarray(node["xyz"], dtype=float) for node in model["nodes"]
    }
    upper_chord_ids = {7, 8, 9, 10, 31, 32, 33, 34}
    upper_nodes = {
        int(node_id)
        for element in model["elements"]
        if int(element["id"]) in upper_chord_ids
        for node_id in (element["n1"], element["n2"])
    }
    for node_id in upper_nodes:
        lateral_supports = []
        for element in remaining:
            if int(element["id"]) in upper_chord_ids:
                continue
            endpoints = {int(element["n1"]), int(element["n2"])}
            if node_id not in endpoints:
                continue
            other = next(item for item in endpoints if item != node_id)
            if abs(float(coordinates[other][2] - coordinates[node_id][2])) > 1.0e-10:
                lateral_supports.append(int(element["id"]))
        if not lateral_supports:
            failures.append(f"upper_chord_node_{node_id}_lost_lateral_support")
    return tuple(sorted(set(failures)))


def _element_stiffness(system: AssembledSystem, member_id: int) -> np.ndarray:
    state = system.elements[member_id]
    if state.element["element_family"] == "FRAME3D":
        assert state.local_k is not None and state.transform is not None
        return state.transform.T @ state.local_k @ state.transform
    assert state.direction is not None
    projection = np.outer(state.direction, state.direction)
    axial = system.material.E * state.section.A / state.length
    return axial * np.block([[projection, -projection], [-projection, projection]])


def _load_cases(system: AssembledSystem, analysis: Mapping[str, Any]) -> tuple[
    dict[str, np.ndarray], Any
]:
    self_weight = structural_self_weight(
        system, gravity_vector_m_s2=(0.0, -float(analysis["material"]["g"]), 0.0)
    )
    dofs = system.dof_map
    load_nodes = tuple(int(value) for value in analysis["static_design"]["load_nodes"])
    coordinates = {int(node["id"]): node["xyz"] for node in system.model["nodes"]}
    official = self_weight.global_vector.copy()
    for node_id in load_nodes:
        official[dofs.node_dofs[node_id]["UY"]] += -60000.0
    transverse = np.zeros(dofs.ndof)
    torsion = np.zeros(dofs.ndof)
    for node_id in load_nodes:
        transverse[dofs.node_dofs[node_id]["UZ"]] = 1.0
        torsion[dofs.node_dofs[node_id]["UY"]] = -1.0 if coordinates[node_id][2] == 0.0 else 1.0
    cases = {"official_vertical": official, "unit_transverse": transverse, "unit_torsion": torsion}
    for node_id in (25, 26, 27):
        for direction in ("UX", "UY", "UZ"):
            load = np.zeros(dofs.ndof)
            load[dofs.node_dofs[node_id][direction]] = 1.0
            cases[f"node_{node_id}_{direction}"] = load
    return cases, self_weight


def _baseline_mechanics(
    system: AssembledSystem, analysis: Mapping[str, Any]
) -> tuple[dict[str, Any], dict[str, Any], Any]:
    cases, self_weight = _load_cases(system, analysis)
    solutions = {name: solve_static(system, load) for name, load in cases.items()}
    constrained = set(next(iter(solutions.values())).constrained_dofs)
    free = np.asarray([index for index in range(system.dof_map.ndof) if index not in constrained])
    kff = system.K[np.ix_(free, free)]
    diagnostics = stiffness_diagnostics(kff)
    if not diagnostics["full_rank"]:
        raise Task2BaselineError("Fixed topology Kff is not full rank")
    flexibilities = {
        name: float(cases[name][free] @ solutions[name].displacements[free])
        for name in cases
        if name != "official_vertical"
    }
    if any(value <= 0.0 or not math.isfinite(value) for value in flexibilities.values()):
        raise Task2BaselineError("Baseline unit-load flexibility must be finite and positive")
    lateral = cases["unit_transverse"][free]
    cross = float(lateral @ solutions["unit_torsion"].displacements[free])
    coupling = abs(cross) / math.sqrt(
        flexibilities["unit_transverse"] * flexibilities["unit_torsion"]
    )
    payload = {
        "stiffness_diagnostics": diagnostics,
        "unit_load_flexibilities": flexibilities,
        "lateral_torsional_cross_flexibility": cross,
        "lateral_torsional_coupling_coefficient": coupling,
    }
    payload_text = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    payload["baseline_response_hash"] = hashlib.sha256(payload_text.encode()).hexdigest()
    return payload, {"cases": cases, "solutions": solutions, "free": free, "kff": kff}, self_weight


def _member_metrics(
    system: AssembledSystem,
    mechanics: Mapping[str, Any],
    self_weight: Any,
    member_checks: Mapping[int, Mapping[str, str]],
) -> tuple[dict[str, Any], ...]:
    cases = mechanics["cases"]
    solutions = mechanics["solutions"]
    free = mechanics["free"]
    kff = mechanics["kff"]
    eigenvalues, eigenvectors = np.linalg.eigh((kff + kff.T) / 2.0)
    minimum_vector = np.zeros(system.dof_map.ndof)
    minimum_vector[free] = eigenvectors[:, 0]
    official_solution = solutions["official_vertical"]
    vertical = {
        node_id: abs(float(official_solution.displacements[dofs["UY"]]))
        for node_id, dofs in system.dof_map.node_dofs.items()
    }
    vertical_node = max(vertical, key=vertical.get)
    control = np.zeros(system.dof_map.ndof)
    control_dof = system.dof_map.node_dofs[vertical_node]["UY"]
    control[control_dof] = 1.0 if official_solution.displacements[control_dof] >= 0.0 else -1.0
    groups = {}
    for record in member_checks.values():
        groups[int(record["member_id"])] = str(record["group_id"])
    coordinates = {
        int(node["id"]): np.asarray(node["xyz"], dtype=float)
        for node in system.model["nodes"]
    }
    upper_chord_ids = {7, 8, 9, 10, 31, 32, 33, 34}
    upper_nodes = {
        int(node_id)
        for element in system.model["elements"]
        if int(element["id"]) in upper_chord_ids
        for node_id in (element["n1"], element["n2"])
    }
    rows = []
    for member_id, state in sorted(system.elements.items()):
        ke = _element_stiffness(system, member_id)
        dofs = np.asarray(state.dofs)
        energies = {}
        response_sensitivity = {}
        for name, solution in solutions.items():
            ue = solution.displacements[dofs]
            energies[name] = element_strain_energy(ke, ue)
            element_residual = ke @ ue
            if name == "official_vertical":
                element_residual -= self_weight.element_global_vectors[member_id]
            residual = np.zeros(system.dof_map.ndof)
            residual[dofs] = element_residual
            delta = np.zeros(system.dof_map.ndof)
            delta[free] = deletion_displacement_sensitivity(kff, residual[free])
            response_sensitivity[name] = float(cases[name][free] @ delta[free])
            if name == "official_vertical":
                response_sensitivity["max_abs_UY"] = float(control @ delta)
        phi = minimum_vector[dofs]
        singular_loss = minimum_stiffness_loss(ke, phi)
        element = state.element
        paths = _edge_disjoint_path_count(
            system.model, int(element["n1"]), int(element["n2"]), member_id
        )
        endpoints = {int(element["n1"]), int(element["n2"])}
        supports_upper_chord = False
        if member_id not in upper_chord_ids and endpoints & upper_nodes:
            a, b = (int(element["n1"]), int(element["n2"]))
            supports_upper_chord = abs(float(coordinates[a][2] - coordinates[b][2])) > 1.0e-10
        support_load_connectivity = min(
            _support_to_load_edge_connectivity(system.model, int(load_node), member_id)
            for load_node in system.model["load_nodes"]
        )
        check = member_checks[member_id]
        mass = float(check["mass_kg"])
        rows.append(
            {
                "member_id": member_id,
                "group_id": groups[member_id],
                "element_family": element["element_family"],
                "section_id": check["section_id"],
                "length_m": float(check["length_m"]),
                "mass_kg": mass,
                "N_max_N": check.get("N_max_N") or None,
                "N_min_N": check.get("N_min_N") or None,
                "Vy_abs_max_N": check.get("Vy_abs_max_N") or None,
                "Vz_abs_max_N": check.get("Vz_abs_max_N") or None,
                "T_abs_max_Nm": check.get("T_abs_max_Nm") or None,
                "My_abs_max_Nm": check.get("My_abs_max_Nm") or None,
                "Mz_abs_max_Nm": check.get("Mz_abs_max_Nm") or None,
                "governing_utilization": float(check["governing_utilization"]),
                "strain_energy_by_case_J": energies,
                "maximum_normalized_strain_energy_per_kg": max(energies.values()) / mass,
                "response_sensitivity_by_case": response_sensitivity,
                "minimum_singular_value_loss_sensitivity": singular_loss,
                "minimum_singular_value_loss_ratio": singular_loss / float(eigenvalues[0]),
                "compression_chord_lateral_support_role": supports_upper_chord,
                "alternative_endpoint_paths": paths,
                "minimum_support_to_load_edge_connectivity": support_load_connectivity,
            }
        )
    return tuple(rows)


def _candidate_groups(
    model: Mapping[str, Any],
    config: Mapping[str, Any],
    maps: Mapping[str, Mapping[int, int]],
    member_mass: Mapping[int, float],
    mandatory: set[int],
) -> tuple[TopologyCandidateGroup, ...]:
    red_pool = set(int(value) for value in config["candidate_member_ids"]["red_frame_diagonals"])
    blue_pool = set(int(value) for value in config["candidate_member_ids"]["blue_nonend_x_braces"])
    records: list[TopologyCandidateGroup] = []
    red_orbits = sorted({_orbit(member_id, maps, ("x", "z")) for member_id in red_pool})
    red_orbit_by_member = {
        member_id: orbit for orbit in red_orbits for member_id in orbit
    }
    crossing_pairs = [
        tuple(int(value) for value in pair)
        for pair in model["variant"]["intentional_unconnected_crossings"]
        if int(pair[0]) in red_pool and int(pair[1]) in red_pool
    ]
    red_alternative_pairs = sorted(
        {
            tuple(sorted((red_orbit_by_member[first], red_orbit_by_member[second])))
            for first, second in crossing_pairs
        }
    )
    alternative_by_orbit = {
        orbit: (f"RED_X_ALT_{index:02d}", pair[1] if orbit == pair[0] else pair[0])
        for index, pair in enumerate(red_alternative_pairs, 1)
        for orbit in pair
    }
    red_ids = {orbit: f"RED_XZ_{number:02d}" for number, orbit in enumerate(red_orbits, 1)}
    for number, orbit in enumerate(red_orbits, 1):
        failures = _quick_gate(model, orbit, mandatory)
        alternative_set, mate = alternative_by_orbit[orbit]
        records.append(
            TopologyCandidateGroup(
                f"RED_XZ_{number:02d}", orbit, "full_x_z_mirror",
                "red_frame_web_diagonal", "FRAME3D",
                sum(member_mass[item] for item in orbit),
                "candidate" if not failures else "mandatory", "delete_full_mirror_orbit",
                alternative_set, red_ids[mate], "", True, "", True, True,
                "not_evaluated_in_T0", not failures, failures,
                "Full X/Z mirror orbit; low metrics only rank this option.",
            )
        )
    blue_orbits = sorted({_orbit(member_id, maps, ("y180",)) for member_id in blue_pool})
    full_by_member = {member_id: _orbit(member_id, maps, ("x", "z")) for member_id in blue_pool}
    equivalence_sets: dict[tuple[int, ...], list[tuple[int, ...]]] = defaultdict(list)
    for orbit in blue_orbits:
        equivalence_sets[full_by_member[orbit[0]]].append(orbit)
    counter = 0
    for class_number, full_orbit in enumerate(sorted(equivalence_sets), 1):
        alternatives = sorted(equivalence_sets[full_orbit])
        if len(alternatives) != 2:
            raise Task2BaselineError("Blue X-brace class must have exactly two Y-180 alternatives")
        ids = []
        for suffix, orbit in zip(("A", "B"), alternatives, strict=True):
            counter += 1
            ids.append(f"BLUE_Y180_{class_number:02d}{suffix}")
        for index, (suffix, orbit) in enumerate(zip(("A", "B"), alternatives, strict=True)):
            failures = _quick_gate(model, orbit, mandatory)
            records.append(
                TopologyCandidateGroup(
                    ids[index], orbit, "y_axis_180_rotation",
                    "blue_x_brace_alternating_single_diagonal", "TRUSS3D",
                    sum(member_mass[item] for item in orbit),
                    "candidate" if not failures else "mandatory",
                    "delete_one_y180_branch_keep_mirror_equivalent_branch",
                    f"BLUE_X_ALT_{class_number:02d}", ids[1 - index],
                    f"BLUE_EQ_{class_number:02d}", suffix == "A", ids[1 - index], True, True,
                    "not_evaluated_in_T0", not failures, failures,
                    "Y-axis 180-degree alternating single-diagonal option; not X-only or Z-only.",
                )
            )
    return tuple(records)


def run_topology_candidate_audit(project_root: str | Path) -> TopologyAuditResult:
    root = Path(project_root).resolve()
    config = load_topology_audit_config(root / "data/task2_topology_audit.yaml")
    protected_before = _protected_hashes(root)
    baseline = load_task2_baseline(root, root / config["baseline_config"])
    vector, fixed_summary = _load_fixed_vector(
        baseline, root / config["fixed_topology_summary"]
    )
    inputs = load_project_inputs(root / "data/model.json", root / "data/analysis_config.yaml")
    model = load_effective_model(root / "data/model.json", root / "data/model_variants/m1.json")
    model_snapshot = copy.deepcopy(model)
    system = _assemble_fixed_system(baseline, model, inputs.analysis, vector)
    mechanics_summary, mechanics, self_weight = _baseline_mechanics(system, inputs.analysis)
    if abs(self_weight.total_mass_kg - float(fixed_summary["M_section_kg"])) > 1.0e-9:
        raise Task2BaselineError("T0 fixed-topology mass reproduction failed")
    if mechanics_summary["stiffness_diagnostics"]["minimum_singular_value"] != fixed_summary[
        "final_evaluation"
    ]["minimum_singular_value"]:
        raise Task2BaselineError("T0 minimum singular value differs from Batch C")
    member_rows = _read_csv(root / config["fixed_topology_member_checks"])
    member_checks = {int(record["member_id"]): record for record in member_rows}
    metrics = _member_metrics(system, mechanics, self_weight, member_checks)
    mass_by_member = {int(record["member_id"]): float(record["mass_kg"]) for record in member_rows}
    mandatory_reasons: dict[int, set[str]] = defaultdict(set)
    for role, values in config["mandatory_role_member_ids"].items():
        for member_id in values:
            mandatory_reasons[int(member_id)].add(f"mandatory_role:{role}")
    support_nodes = {
        int(node_id) for support in model["supports"].values() for node_id in support["nodes"]
    }
    for element in model["elements"]:
        member_id = int(element["id"])
        if support_nodes & {int(element["n1"]), int(element["n2"])}:
            mandatory_reasons[member_id].add("direct_support_connection")
        if _edge_disjoint_path_count(
            model, int(element["n1"]), int(element["n2"]), member_id
        ) == 0:
            mandatory_reasons[member_id].add("graph_bridge")
    mandatory = set(mandatory_reasons)
    maps = build_member_symmetry_maps(model)
    candidates = _candidate_groups(model, config, maps, mass_by_member, mandatory)
    for candidate in candidates:
        if not candidate.quick_gate_passed:
            for member_id in candidate.member_ids:
                mandatory_reasons[member_id].update(candidate.quick_gate_failures)
                mandatory.add(member_id)
    candidate_members = {
        member_id
        for candidate in candidates
        if candidate.quick_gate_passed
        for member_id in candidate.member_ids
    }
    active = {int(element["id"]) for element in model["elements"]}
    if mandatory & candidate_members:
        raise Task2BaselineError("Member classified as both mandatory and candidate")
    if mandatory | candidate_members != active:
        missing = sorted(active - mandatory - candidate_members)
        raise Task2BaselineError(f"Active members lack topology classification: {missing}")
    mandatory_rows = tuple(
        {
            "member_id": member_id,
            "element_family": next(
                element["element_family"] for element in model["elements"]
                if int(element["id"]) == member_id
            ),
            "mass_kg": mass_by_member[member_id],
            "mandatory_reasons": tuple(sorted(mandatory_reasons[member_id])),
        }
        for member_id in sorted(mandatory)
    )
    gates = config["fixed_baseline_gates"]
    eps = np.finfo(float).eps
    sigma_min = float(mechanics_summary["stiffness_diagnostics"]["minimum_singular_value"])
    flexibility_limits = {}
    for name, value in mechanics_summary["unit_load_flexibilities"].items():
        load = mechanics["cases"][name][mechanics["free"]]
        absolute = max(1.0e-12 * value, float(gates["numerical_floor_factor"]) * eps * float(load @ load) / sigma_min)
        flexibility_limits[name] = {
            "baseline": value,
            "absolute_tolerance": absolute,
            "maximum_candidate": float(gates["flexibility_ratio_limit"]) * value + absolute,
        }
    screening_rules = {
        "schema_version": 1,
        "scope": "T0 audit only; no members deleted and no deleted-topology FEA",
        "fixed_baseline": {
            "M_section_kg": self_weight.total_mass_kg,
            **mechanics_summary,
        },
        "hard_gates_for_future_candidates": {
            "minimum_singular_value_ratio": gates["minimum_singular_value_ratio_limit"],
            "minimum_singular_value_floor": float(gates["minimum_singular_value_ratio_limit"]) * sigma_min,
            "flexibility_limits": flexibility_limits,
            "lateral_torsional_coupling_limit": max(
                mechanics_summary["lateral_torsional_coupling_coefficient"] + 0.10, 0.10
            ),
            "each_direction_is_independent": True,
            "no_automatic_relaxation_to_20_percent": True,
        },
        "inactive_geometric_dedup": config["inactive_geometric_dedup"],
        "counts": {
            "active_members": len(active),
            "mandatory_members": len(mandatory),
            "candidate_members": len(candidate_members),
            "candidate_groups": sum(item.quick_gate_passed for item in candidates),
        },
        "frozen_file_hashes": protected_before,
        "fixed_section_vector_hash": fixed_summary["final_evaluation"]["section_vector_hash"],
        "fixed_result_hash": fixed_summary["final_evaluation"]["result_hash"],
    }
    if model != model_snapshot:
        raise Task2BaselineError("T0 audit mutated the M1 effective model")
    if _protected_hashes(root) != protected_before:
        raise Task2BaselineError("Frozen files changed during T0 audit")
    return TopologyAuditResult(
        mandatory_rows,
        candidates,
        build_symmetry_groups(model),
        metrics,
        screening_rules,
        protected_before,
    )


def write_topology_audit_results(result: TopologyAuditResult, root: str | Path) -> None:
    project = Path(root).resolve()
    output = project / "results/task2/topology_audit"
    output.mkdir(parents=True, exist_ok=True)
    _write_csv(output / "mandatory_members.csv", list(result.mandatory_members))
    _write_csv(
        output / "topology_candidate_groups.csv",
        [asdict(record) for record in result.candidate_groups],
    )
    _write_csv(
        output / "symmetry_groups.csv",
        [asdict(record) for record in result.symmetry_groups],
    )
    _write_csv(output / "member_topology_metrics.csv", list(result.member_metrics))
    (output / "topology_screening_rules.json").write_text(
        json.dumps(result.screening_rules, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    candidates = [record for record in result.candidate_groups if record.quick_gate_passed]
    lines = [
        "# T0 Topology Candidate Audit",
        "",
        "This is an audit-only candidate register. No member has been deleted.",
        "",
        f"- Active M1 members: {result.screening_rules['counts']['active_members']}",
        f"- Mandatory members: {result.screening_rules['counts']['mandatory_members']}",
        f"- Candidate members: {result.screening_rules['counts']['candidate_members']}",
        f"- Candidate groups pending manual approval: {len(candidates)}",
        "- Geometric deduplication 62/68/93 is excluded from topology weight reduction.",
        "- Red candidates preserve full X/Z mirrors.",
        "- Blue X-to-single-diagonal candidates preserve Y-axis 180-degree rotation only.",
        "- The 10% flexibility and 90% minimum-singular-value gates are course-level filters.",
        "",
        "## Candidate groups",
        "",
        "| group | members | symmetry | mass kg | status | mutually exclusive |",
        "|---|---:|---|---:|---|---|",
    ]
    lines.extend(
        f"| {record.topology_group_id} | {list(record.member_ids)} | "
        f"{record.symmetry_basis} | {record.total_mass_kg:.6f} | "
        f"{'pending manual approval' if record.quick_gate_passed else 'mandatory'} | "
        f"{record.mutually_exclusive_with or '-'} |"
        for record in result.candidate_groups
    )
    lines.extend(
        [
            "",
            "## Boundaries",
            "",
            "No deleted-topology stiffness solve, retained-section redesign, modal analysis, "
            "or topology acceptance is performed in T0.",
        ]
    )
    (project / "docs/TOPOLOGY_CANDIDATE_AUDIT.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )


def run_project_topology_audit(project_root: str | Path) -> TopologyAuditResult:
    result = run_topology_candidate_audit(project_root)
    write_topology_audit_results(result, project_root)
    return result


if __name__ == "__main__":
    run_project_topology_audit(Path(__file__).resolve().parents[2])
