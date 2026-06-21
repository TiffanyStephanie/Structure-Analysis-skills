"""Immutable Task-2 baseline loaded from formal Task-1 audit artifacts."""

from __future__ import annotations

import csv
import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from bridge.sections import CHSSection, load_chs_catalogue
from bridge.task1_iteration import monotonic_candidate_chain, section_vector_hash


class Task2BaselineError(ValueError):
    """Raised when the frozen Task-1 source cannot be trusted for Task 2."""


@dataclass(frozen=True)
class BaselineHashes:
    model_hash: str
    topology_hash: str
    group_hash: str
    section_vector_hash: str
    report_hash: str


@dataclass(frozen=True)
class BaselineLoadCase:
    load_node_ids: tuple[int, ...]
    vertical_load_per_node_N: float
    direction: str
    includes_structural_self_weight: bool


@dataclass(frozen=True)
class BaselineConstraints:
    fy_Pa: float
    strength_limit: float
    stability_limit: float
    vertical_displacement_limit_m: float
    K_factor: float
    force_balance_tolerance: float
    moment_balance_tolerance: float


@dataclass(frozen=True)
class GroupBaseline:
    group_id: str
    element_family: str
    member_ids: tuple[int, ...]


@dataclass(frozen=True)
class GroupSectionAssignment:
    group_id: str
    section_id: str
    section_index: int


@dataclass(frozen=True)
class Task2Baseline:
    baseline_mass_kg: float
    section_assignments: tuple[GroupSectionAssignment, ...]
    active_member_ids: frozenset[int]
    design_groups: tuple[GroupBaseline, ...]
    element_families: tuple[tuple[int, str], ...]
    hashes: BaselineHashes
    load_case: BaselineLoadCase
    constraints: BaselineConstraints
    source_commit: str
    source_tag: str
    candidate_chain: tuple[CHSSection, ...]
    reference_max_abs_UY_m: float
    reference_max_strength_utilization: float
    reference_max_stability_utilization: float
    reference_iterations: int


def load_task2_config(path: str | Path) -> dict[str, Any]:
    config_path = Path(path)
    with config_path.open(encoding="utf-8") as stream:
        config = yaml.safe_load(stream)
    if not isinstance(config, dict) or config.get("schema_version") != 1:
        raise Task2BaselineError(f"Unsupported Task-2 configuration: {config_path}")
    return config


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _git(project_root: Path, *arguments: str) -> str:
    command = [
        "git",
        "-c",
        f"safe.directory={project_root.as_posix()}",
        *arguments,
    ]
    completed = subprocess.run(
        command,
        cwd=project_root,
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise Task2BaselineError(
            f"Git command failed ({' '.join(arguments)}): {completed.stderr.strip()}"
        )
    return completed.stdout.strip()


def _assert_tagged_task1_files_clean(project_root: Path, source_tag: str) -> None:
    paths = (
        "data/model.json",
        "data/model_variants/m1.json",
        "data/task1_design.yaml",
        "docs/TASK1_DESIGN_REPORT.md",
        "results/task1",
    )
    _git(project_root, "diff", "--exit-code", source_tag, "--", *paths)


def load_task2_baseline(
    project_root: str | Path,
    config_path: str | Path,
) -> Task2Baseline:
    """Load and independently verify the frozen Task-1 baseline."""

    root = Path(project_root).resolve()
    config = load_task2_config(config_path)
    source_tag = str(config["baseline_tag"])
    source_commit = _git(root, "rev-parse", f"{source_tag}^{{commit}}")
    _assert_tagged_task1_files_clean(root, source_tag)

    audit_path = root / "results/task1/final_audit.json"
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    raw = json.loads(
        (root / "results/task1/task1_design_raw.json").read_text(encoding="utf-8")
    )
    task1_config = load_task2_config(root / "data/task1_design.yaml")
    assignments_csv = _read_csv(root / "results/task1/section_assignments.csv")
    members_csv = _read_csv(root / "results/task1/member_checks.csv")

    hashes = audit["hashes"]
    actual_model_hash = _file_hash(root / "data/model.json")
    actual_topology_hash = _file_hash(root / "data/model_variants/m1.json")
    actual_report_hash = _file_hash(root / "docs/TASK1_DESIGN_REPORT.md")
    if actual_model_hash != hashes["model_sha256"]:
        raise Task2BaselineError("Authoritative model hash differs from Task-1 audit")
    if actual_topology_hash != hashes["m1_sha256"]:
        raise Task2BaselineError("M1 topology hash differs from Task-1 audit")
    if actual_report_hash != hashes["report_sha256"]:
        raise Task2BaselineError("Task-1 report hash differs from final audit")

    groups = tuple(
        sorted(
            (
                GroupBaseline(
                    group_id=record["group_id"],
                    element_family=record["element_family"],
                    member_ids=tuple(json.loads(record["member_ids"])),
                )
                for record in assignments_csv
            ),
            key=lambda group: group.group_id,
        )
    )
    group_payload = json.dumps(
        {group.group_id: list(group.member_ids) for group in groups},
        sort_keys=True,
        separators=(",", ":"),
    )
    actual_group_hash = hashlib.sha256(group_payload.encode()).hexdigest()
    if actual_group_hash != hashes["design_groups_sha256"]:
        raise Task2BaselineError("Design-group hash differs from final audit")

    final_iteration = raw["iteration_history"][-1]
    indices = {key: int(value) for key, value in final_iteration["section_indices"].items()}
    actual_section_hash = section_vector_hash(indices)
    if actual_section_hash != hashes["final_section_vector_sha256"]:
        raise Task2BaselineError("Section-vector hash differs from final audit")
    assignments = tuple(
        sorted(
            (
                GroupSectionAssignment(
                    group_id=record["group_id"],
                    section_id=record["section_id"],
                    section_index=indices[record["group_id"]],
                )
                for record in assignments_csv
            ),
            key=lambda assignment: assignment.group_id,
        )
    )

    active_ids = frozenset(int(record["member_id"]) for record in members_csv)
    families = tuple(
        sorted(
            (int(record["member_id"]), record["element_family"])
            for record in members_csv
        )
    )
    if len(active_ids) != 94 or active_ids != frozenset(set(range(1, 98)) - {62, 68, 93}):
        raise Task2BaselineError("Task-1 active member set is not the frozen 94-member M1 set")
    if len(groups) != 26 or set(indices) != {group.group_id for group in groups}:
        raise Task2BaselineError("Task-1 design-group coverage is not exactly 26 groups")

    analysis = yaml.safe_load((root / "data/analysis_config.yaml").read_text(encoding="utf-8"))
    catalogue = load_chs_catalogue(
        root / analysis["section_family"]["catalog_file"],
        rho_kg_m3=float(analysis["material"]["rho"]),
    )
    chain = monotonic_candidate_chain(catalogue)
    for assignment in assignments:
        if chain[assignment.section_index].section_id != assignment.section_id:
            raise Task2BaselineError(
                f"Section index/ID mismatch for {assignment.group_id}"
            )

    baseline_mass = float(audit["M_Task1_kg"])
    if not abs(float(config["baseline_mass_kg"]) - baseline_mass) <= 1.0e-9:
        raise Task2BaselineError("Task-2 configured mass differs from formal Task-1 audit")
    constraints = config["constraints"]
    tolerances = config["numerical_tolerances"]
    task1_basis = task1_config["design_basis"]
    return Task2Baseline(
        baseline_mass_kg=baseline_mass,
        section_assignments=assignments,
        active_member_ids=active_ids,
        design_groups=groups,
        element_families=families,
        hashes=BaselineHashes(
            model_hash=actual_model_hash,
            topology_hash=actual_topology_hash,
            group_hash=actual_group_hash,
            section_vector_hash=actual_section_hash,
            report_hash=actual_report_hash,
        ),
        load_case=BaselineLoadCase(
            load_node_ids=tuple(task1_basis["load_nodes"]),
            vertical_load_per_node_N=float(task1_basis["baseline_vertical_load_per_node_N"]),
            direction="-Y",
            includes_structural_self_weight=True,
        ),
        constraints=BaselineConstraints(
            fy_Pa=float(task1_basis["fy_Pa"]),
            strength_limit=float(constraints["strength_limit"]),
            stability_limit=float(constraints["stability_limit"]),
            vertical_displacement_limit_m=float(
                constraints["vertical_displacement_limit_m"]
            ),
            K_factor=float(constraints["K_baseline"]),
            force_balance_tolerance=float(tolerances["force_balance_relative"]),
            moment_balance_tolerance=float(tolerances["moment_balance_relative"]),
        ),
        source_commit=source_commit,
        source_tag=source_tag,
        candidate_chain=chain,
        reference_max_abs_UY_m=float(audit["maximum_vertical_displacement_m"]),
        reference_max_strength_utilization=float(audit["maximum_strength_utilization"]),
        reference_max_stability_utilization=float(audit["maximum_stability_utilization"]),
        reference_iterations=int(audit["iterations"]),
    )
