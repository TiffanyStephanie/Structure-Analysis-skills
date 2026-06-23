"""Export frozen bridge results for the static web viewer.

This module is intentionally read-only with respect to engineering inputs. It
parses sealed result files and writes deterministic JSON for the W0 web viewer.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any


EXPECTED_NODE_COUNT = 29
EXPECTED_M1_ACTIVE_COUNT = 94
EXPECTED_FINAL_ACTIVE_COUNT = 86
EXPECTED_DELETED_MEMBERS = [17, 19, 22, 24, 41, 43, 46, 48]
EXPECTED_MODE_COUNT = 5
EXPECTED_TAGS = {
    "task1-baseline-m1": "7cf80541d7877243720f1b6744ce71fc220562d8",
    "task2-final-topology": "8424563ecdca38267ba3a0db3e1d44be0afe8bab",
    "task3-final-modal": "c8e1adc2d29a6c34fe74f6ea443de5ffb954e075",
}

REQUIRED_SOURCE_PATHS = {
    "model": Path("data/model.json"),
    "m1_variant": Path("data/model_variants/m1.json"),
    "final_active_members": Path("results/task2/final/final_active_members.csv"),
    "final_deleted_members": Path("results/task2/final/final_deleted_members.csv"),
    "task1_final_audit": Path("results/task1/final_audit.json"),
    "task2_final_audit": Path("results/task2/final/final_audit.json"),
    "modal_shapes": Path("results/task3/modal_shapes.json"),
    "modal_frequencies": Path("results/task3/modal_frequencies.csv"),
    "mode_classification": Path("results/task3/final_mode_classification.csv"),
    "frozen_artifacts": Path("results/final/frozen_artifacts.json"),
    "final_member_checks": Path("results/task2/final/final_member_checks.csv"),
    "task1_member_checks": Path("results/task1/member_checks.csv"),
}


@dataclass(frozen=True)
class ExportedWebData:
    manifest: dict[str, Any]
    nodes: list[dict[str, Any]]
    structures: dict[str, Any]
    modal_shapes: list[dict[str, Any]]
    results_summary: dict[str, Any]


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def stable_json_bytes(data: Any) -> bytes:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8") + b"\n"


def write_stable_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(stable_json_bytes(data))


def stable_hash(data: Any) -> str:
    return hashlib.sha256(stable_json_bytes(data)).hexdigest()


def git_commit_for_tag(root: Path, tag: str) -> str:
    completed = subprocess.run(
        ["git", "rev-list", "-n", "1", tag],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def git_current_branch(root: Path) -> str:
    completed = subprocess.run(
        ["git", "branch", "--show-current"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def git_head(root: Path) -> str:
    completed = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def git_is_ancestor(root: Path, ancestor: str, descendant: str) -> bool:
    completed = subprocess.run(
        ["git", "merge-base", "--is-ancestor", ancestor, descendant],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )
    return completed.returncode == 0


def _int_set_from_rows(rows: list[dict[str, str]], column: str) -> set[int]:
    return {int(row[column]) for row in rows}


def _build_member_metadata(root: Path) -> dict[int, dict[str, str]]:
    metadata: dict[int, dict[str, str]] = {}

    for row in load_csv(root / REQUIRED_SOURCE_PATHS["task1_member_checks"]):
        member_id = int(row["member_id"])
        metadata[member_id] = {
            "designGroup": row["group_id"],
            "sectionName": row["section_id"],
        }

    for row in load_csv(root / REQUIRED_SOURCE_PATHS["final_member_checks"]):
        member_id = int(row["member_id"])
        metadata[member_id] = {
            "designGroup": row["group_id"],
            "sectionName": row["section_id"],
        }

    return metadata


def _classification_by_mode(root: Path) -> dict[int, dict[str, Any]]:
    classifications: dict[int, dict[str, Any]] = {}
    for row in load_csv(root / REQUIRED_SOURCE_PATHS["mode_classification"]):
        mode = int(row["mode"])
        classifications[mode] = {
            "primary": row["primary_classification"],
            "secondary": row["secondary_classification"],
            "confidence": row["classification_confidence"],
            "resultHash": row["result_hash"],
            "classificationHash": row["classification_hash"],
        }
    return classifications


def _frequency_by_mode(root: Path) -> dict[int, float]:
    frequencies: dict[int, float] = {}
    for row in load_csv(root / REQUIRED_SOURCE_PATHS["modal_frequencies"]):
        if row["retained_physical_mode"] == "True":
            frequencies[int(row["candidate_mode"])] = float(row["frequency_hz"])
    return frequencies


def _validate_frozen_hashes(root: Path, frozen_artifacts: dict[str, Any]) -> dict[str, str]:
    tracked_hashes: dict[str, str] = dict(frozen_artifacts["files"])
    tracked_hashes.update(frozen_artifacts.get("task2_frozen_file_hashes", {}))
    tracked_hashes.update(frozen_artifacts.get("task3_batch_d_hashes", {}))

    mismatches: list[str] = []
    checked: dict[str, str] = {}
    for relative_path, expected_hash in sorted(tracked_hashes.items()):
        path = root / relative_path
        if not path.exists():
            continue
        actual_hash = sha256_file(path)
        checked[relative_path] = actual_hash
        if actual_hash != expected_hash:
            mismatches.append(f"{relative_path}: {actual_hash} != {expected_hash}")

    if mismatches:
        raise ValueError("Frozen file hash mismatch: " + "; ".join(mismatches))

    return checked


def _validate_tags(root: Path, frozen_artifacts: dict[str, Any]) -> dict[str, str]:
    expected = dict(EXPECTED_TAGS)
    for tag, commit in frozen_artifacts.get("tags", {}).items():
        if tag in expected:
            expected[tag] = commit

    actual: dict[str, str] = {}
    for tag, expected_commit in expected.items():
        actual_commit = git_commit_for_tag(root, tag)
        actual[tag] = actual_commit
        if actual_commit != expected_commit:
            raise ValueError(f"Tag {tag} changed: {actual_commit} != {expected_commit}")

    course_commit = git_commit_for_tag(root, "course-project-final")
    actual["course-project-final"] = course_commit
    if not git_is_ancestor(root, course_commit, git_head(root)):
        raise ValueError("course-project-final is not an ancestor of the current branch")

    return actual


def build_web_data(root: Path | None = None) -> ExportedWebData:
    root = repo_root() if root is None else root

    for relative_path in REQUIRED_SOURCE_PATHS.values():
        if not (root / relative_path).exists():
            raise FileNotFoundError(f"Required frozen source is missing: {relative_path}")

    model = load_json(root / REQUIRED_SOURCE_PATHS["model"])
    m1_variant = load_json(root / REQUIRED_SOURCE_PATHS["m1_variant"])
    task1_audit = load_json(root / REQUIRED_SOURCE_PATHS["task1_final_audit"])
    task2_audit = load_json(root / REQUIRED_SOURCE_PATHS["task2_final_audit"])
    frozen_artifacts = load_json(root / REQUIRED_SOURCE_PATHS["frozen_artifacts"])
    modal_source = load_json(root / REQUIRED_SOURCE_PATHS["modal_shapes"])

    checked_hashes = _validate_frozen_hashes(root, frozen_artifacts)
    tag_commits = _validate_tags(root, frozen_artifacts)

    support_nodes = {
        int(node)
        for support in model["supports"].values()
        for node in support["nodes"]
    }
    load_nodes = {int(node) for node in model.get("load_nodes", [])}

    nodes = [
        {
            "nodeId": int(node["id"]),
            "x": float(node["xyz"][0]),
            "y": float(node["xyz"][1]),
            "z": float(node["xyz"][2]),
            "isSupport": int(node["id"]) in support_nodes,
            "isLoadNode": int(node["id"]) in load_nodes,
        }
        for node in sorted(model["nodes"], key=lambda item: int(item["id"]))
    ]

    inactive_m1 = {int(member_id) for member_id in m1_variant["inactive_element_ids"]}
    m1_active_ids = {int(element["id"]) for element in model["elements"]} - inactive_m1
    final_active_ids = _int_set_from_rows(
        load_csv(root / REQUIRED_SOURCE_PATHS["final_active_members"]), "member_id"
    )
    deleted_ids = sorted(
        _int_set_from_rows(load_csv(root / REQUIRED_SOURCE_PATHS["final_deleted_members"]), "member_id")
    )

    metadata_by_member = _build_member_metadata(root)
    inactive_metadata = {
        int(item["element_id"]): {
            "designGroup": item["topology_status"],
            "sectionName": "not_assigned_in_M1_replaced_by_subdivided_members",
        }
        for item in m1_variant["inactive_elements"]
    }
    members = []
    for element in sorted(model["elements"], key=lambda item: int(item["id"])):
        member_id = int(element["id"])
        if member_id not in metadata_by_member and member_id in inactive_metadata:
            metadata_by_member[member_id] = inactive_metadata[member_id]
        if member_id not in metadata_by_member:
            raise ValueError(f"No section metadata for member {member_id}")
        members.append(
            {
                "memberId": member_id,
                "nodeI": int(element["n1"]),
                "nodeJ": int(element["n2"]),
                "elementType": element["element_family"],
                "designGroup": metadata_by_member[member_id]["designGroup"],
                "sectionName": metadata_by_member[member_id]["sectionName"],
                "activeInM1": member_id in m1_active_ids,
                "activeInFinal": member_id in final_active_ids,
                "deletedInFinal": member_id in deleted_ids,
            }
        )

    frequencies = _frequency_by_mode(root)
    classifications = _classification_by_mode(root)
    retained_modes = [
        mode
        for mode in sorted(modal_source, key=lambda item: int(item["candidate_mode"]))
        if mode["retained_physical_mode"]
    ][:EXPECTED_MODE_COUNT]

    modal_shapes = []
    for mode in retained_modes:
        mode_id = int(mode["candidate_mode"])
        translations = [
            {
                "nodeId": int(node_id),
                "ux": float(components["UX"]),
                "uy": float(components["UY"]),
                "uz": float(components["UZ"]),
            }
            for node_id, components in sorted(
                mode["node_components"].items(), key=lambda item: int(item[0])
            )
        ]
        modal_shapes.append(
            {
                "mode": mode_id,
                "frequencyHz": float(mode["frequency_hz"]),
                "classification": classifications[mode_id]["primary"],
                "classificationDetail": classifications[mode_id],
                "normalization": "normalized modal shape, not actual displacement",
                "nodeTranslations": translations,
            }
        )

    frequency_summary = [
        {
            "mode": shape["mode"],
            "frequencyHz": shape["frequencyHz"],
            "classification": shape["classification"],
        }
        for shape in modal_shapes
    ]

    structures = {
        "coordinateSystem": {
            "x": "longitudinal bridge axis",
            "y": "vertical axis",
            "z": "transverse bridge axis",
        },
        "variants": {
            "m1": {"activeMemberCount": len(m1_active_ids), "activeMemberIds": sorted(m1_active_ids)},
            "final": {
                "activeMemberCount": len(final_active_ids),
                "activeMemberIds": sorted(final_active_ids),
                "deletedMemberIds": deleted_ids,
            },
        },
        "members": members,
    }

    results_summary = {
        "m1MassKg": float(task1_audit["M_Task1_kg"]),
        "finalMassKg": float(task2_audit["M_topology_kg"]),
        "reductionPercent": float(task2_audit["total_reduction_percent"]),
        "finalActiveMembers": int(task2_audit["active_member_count"]),
        "deletedMemberIds": deleted_ids,
        "modes": frequency_summary,
    }

    manifest = {
        "schemaVersion": 1,
        "project": "nianyuwan-bridge",
        "stage": "W0 web viewer data contract",
        "branch": git_current_branch(root),
        "head": git_head(root),
        "tagCommits": tag_commits,
        "sourceFiles": {key: str(value).replace("\\", "/") for key, value in REQUIRED_SOURCE_PATHS.items()},
        "checkedFrozenFileHashes": checked_hashes,
        "outputHashes": {},
    }

    exported = ExportedWebData(
        manifest=manifest,
        nodes=nodes,
        structures=structures,
        modal_shapes=modal_shapes,
        results_summary=results_summary,
    )
    validate_web_data(exported, frequencies)
    manifest["outputHashes"] = {
        "nodes.json": stable_hash(nodes),
        "structures.json": stable_hash(structures),
        "modal_shapes.json": stable_hash(modal_shapes),
        "results_summary.json": stable_hash(results_summary),
    }
    return exported


def validate_web_data(exported: ExportedWebData, frozen_frequencies: dict[int, float]) -> None:
    nodes = exported.nodes
    node_ids = [node["nodeId"] for node in nodes]
    node_id_set = set(node_ids)
    if len(nodes) != EXPECTED_NODE_COUNT:
        raise ValueError(f"Expected {EXPECTED_NODE_COUNT} nodes, got {len(nodes)}")
    if len(node_id_set) != len(node_ids):
        raise ValueError("Node IDs are not unique")

    members = exported.structures["members"]
    m1_active = [member for member in members if member["activeInM1"]]
    final_active = [member for member in members if member["activeInFinal"]]
    deleted = sorted(member["memberId"] for member in members if member["deletedInFinal"])

    if len(m1_active) != EXPECTED_M1_ACTIVE_COUNT:
        raise ValueError(f"Expected 94 M1 active members, got {len(m1_active)}")
    if len(final_active) != EXPECTED_FINAL_ACTIVE_COUNT:
        raise ValueError(f"Expected 86 final active members, got {len(final_active)}")
    if deleted != EXPECTED_DELETED_MEMBERS:
        raise ValueError(f"Unexpected deleted members: {deleted}")

    for member in members:
        if member["nodeI"] not in node_id_set or member["nodeJ"] not in node_id_set:
            raise ValueError(f"Member {member['memberId']} references an invalid node")

    if len(exported.modal_shapes) != EXPECTED_MODE_COUNT:
        raise ValueError(f"Expected five modal shapes, got {len(exported.modal_shapes)}")

    for shape in exported.modal_shapes:
        mode = int(shape["mode"])
        if abs(float(shape["frequencyHz"]) - frozen_frequencies[mode]) > 1e-12:
            raise ValueError(f"Mode {mode} frequency does not match frozen result")
        translations = shape["nodeTranslations"]
        if len(translations) != EXPECTED_NODE_COUNT:
            raise ValueError(f"Mode {mode} does not cover every node")
        if {item["nodeId"] for item in translations} != node_id_set:
            raise ValueError(f"Mode {mode} node coverage mismatch")
        for item in translations:
            if set(item) != {"nodeId", "ux", "uy", "uz"}:
                raise ValueError(f"Mode {mode} contains non-translation components")


def export_web_data(root: Path | None = None, output_dir: Path | None = None) -> dict[str, str]:
    root = repo_root() if root is None else root
    output_dir = root / "web-viewer/public/data" if output_dir is None else output_dir
    exported = build_web_data(root)

    outputs: dict[str, Any] = {
        "project_manifest.json": exported.manifest,
        "nodes.json": exported.nodes,
        "structures.json": exported.structures,
        "modal_shapes.json": exported.modal_shapes,
        "results_summary.json": exported.results_summary,
    }
    for filename, data in outputs.items():
        write_stable_json(output_dir / filename, data)

    return {filename: sha256_file(output_dir / filename) for filename in sorted(outputs)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=repo_root())
    parser.add_argument("--output-dir", type=Path, default=None)
    args = parser.parse_args()
    hashes = export_web_data(args.root, args.output_dir)
    print(json.dumps(hashes, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
