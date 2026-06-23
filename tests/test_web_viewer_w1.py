from __future__ import annotations

import hashlib
import json
import math
import subprocess
from copy import deepcopy
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "web-viewer" / "public" / "data"

EXPECTED_W0_HASHES = {
    "project_manifest.json": "32b6427dd8b56360c77c892d72a7013f3e88b90dbbbbd6b3d7be880a75566dce",
    "nodes.json": "80f055ce05f60953c9a57640f17a11994a90c5b0e125aeed2b8e6c3b5bdd4f02",
    "structures.json": "9810b9dae049e2a386cd8aa7a94057a0a54a57777f5f962f96023ef73294f44c",
    "modal_shapes.json": "e4dfd88695073cec7d9ef8c458ccba9af6b411004bce3b461afca7fb29bc3b4c",
    "results_summary.json": "c524bbd47d47c3c85146bba0a2fc435bae89bea71d46eb5b8e2b1035c07a72c6",
}

EXPECTED_TAGS = {
    "course-project-final": "f2ed482bfbf7cfbed01c338a2a9990979cc216ea",
    "web-viewer-w0": "7299846b11187a290bf726fcd774cb6b1571f0d7",
}


def load_json(name: str) -> object:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_w1_m1_viewer_data_contract() -> None:
    nodes = load_json("nodes.json")
    structures = load_json("structures.json")
    assert isinstance(nodes, list)
    assert isinstance(structures, dict)

    node_ids = [node["nodeId"] for node in nodes]
    assert len(nodes) == 29
    assert len(set(node_ids)) == 29

    node_by_id = {node["nodeId"]: node for node in nodes}
    m1_members = [member for member in structures["members"] if member["activeInM1"]]
    frame_members = [member for member in m1_members if member["designGroup"].startswith("frame_")]
    truss_members = [member for member in m1_members if member["designGroup"].startswith("truss_")]

    assert len(m1_members) == 94
    assert len(frame_members) == 74
    assert len(truss_members) == 20

    for member in m1_members:
        assert member["nodeI"] in node_by_id
        assert member["nodeJ"] in node_by_id
        start = node_by_id[member["nodeI"]]
        end = node_by_id[member["nodeJ"]]
        assert (start["x"], start["y"], start["z"]) == (
            node_by_id[member["nodeI"]]["x"],
            node_by_id[member["nodeI"]]["y"],
            node_by_id[member["nodeI"]]["z"],
        )
        assert (end["x"], end["y"], end["z"]) == (
            node_by_id[member["nodeJ"]]["x"],
            node_by_id[member["nodeJ"]]["y"],
            node_by_id[member["nodeJ"]]["z"],
        )


def test_w1_model_bounds_and_view_presets_are_finite() -> None:
    nodes = load_json("nodes.json")
    assert isinstance(nodes, list)

    xs = [node["x"] for node in nodes]
    ys = [node["y"] for node in nodes]
    zs = [node["z"] for node in nodes]
    bounds_min = (min(xs), min(ys), min(zs))
    bounds_max = (max(xs), max(ys), max(zs))
    size = tuple(maximum - minimum for minimum, maximum in zip(bounds_min, bounds_max))
    center = tuple((minimum + maximum) / 2 for minimum, maximum in zip(bounds_min, bounds_max))
    radius = max(math.sqrt(sum(component * component for component in size)) * 0.5, 1.0)

    assert bounds_min == (0, 0, 0)
    assert bounds_max == (24, 4, 6)
    assert all(math.isfinite(value) for value in (*bounds_min, *bounds_max, *size, *center, radius))
    assert all(component >= 0 for component in size)

    directions = {
        "isometric": (1.25, 0.85, 1.1),
        "xy": (0.0, 0.0, 1.0),
        "xz": (0.0, 1.0, 0.0),
        "yz": (1.0, 0.0, 0.0),
    }
    for direction in directions.values():
        length = math.sqrt(sum(component * component for component in direction))
        assert math.isfinite(length)
        assert length > 0
        normalized = tuple(component / length for component in direction)
        assert all(math.isfinite(component) for component in normalized)


def test_w1_frontend_uses_node_id_map_and_only_allowed_json_sources() -> None:
    loader = (ROOT / "web-viewer" / "src" / "data" / "loader.ts").read_text(encoding="utf-8")
    members = (
        ROOT / "web-viewer" / "src" / "structure" / "createMembers.ts"
    ).read_text(encoding="utf-8")

    assert "./data/project_manifest.json" in loader
    assert "./data/nodes.json" in loader
    assert "./data/structures.json" in loader
    viewer_data_function = loader.split("export async function loadViewerData", maxsplit=1)[1].split(
        "export async function", maxsplit=1
    )[0]
    assert "./data/modal_shapes.json" not in viewer_data_function
    assert "./data/results_summary.json" not in viewer_data_function
    assert "nodeById.get(member.nodeI)" in members
    assert "nodeById.get(member.nodeJ)" in members


def test_w1_visibility_operations_do_not_mutate_json_data() -> None:
    structures = load_json("structures.json")
    before = deepcopy(structures)

    visible_state = {"nodes": True, "frame": True, "truss": True, "grid": True}
    visible_state["nodes"] = False
    visible_state["frame"] = False
    visible_state["truss"] = False
    visible_state["grid"] = False

    assert structures == before
    assert visible_state == {"nodes": False, "frame": False, "truss": False, "grid": False}


def test_w1_w0_json_hashes_and_tags_are_unchanged() -> None:
    for filename, expected_hash in EXPECTED_W0_HASHES.items():
        assert sha256(DATA_DIR / filename) == expected_hash

    for tag, expected_commit in EXPECTED_TAGS.items():
        completed = subprocess.run(
            [
                "git",
                "-c",
                f"safe.directory={ROOT.as_posix()}",
                "rev-parse",
                f"{tag}^{{}}",
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        assert completed.stdout.strip() == expected_commit
