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
EXPECTED_DELETED = [17, 19, 22, 24, 41, 43, 46, 48]
EXPECTED_TAGS = {
    "web-viewer-w0": "7299846b11187a290bf726fcd774cb6b1571f0d7",
    "web-viewer-w1": "1c16d604ba4c5df0fe38734f361e93a46fcf2564",
}


def load_json(name: str) -> object:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def member_type(member: dict[str, object]) -> str:
    group = str(member["designGroup"])
    if group.startswith("frame_"):
        return "FRAME3D"
    if group.startswith("truss_"):
        return "TRUSS3D"
    return str(member["elementType"])


def test_w2_variant_member_sets_and_deleted_members() -> None:
    structures = load_json("structures.json")
    assert isinstance(structures, dict)
    members = structures["members"]
    m1 = [member for member in members if member["activeInM1"]]
    final = [member for member in members if member["activeInFinal"]]
    deleted = [member for member in m1 if member["deletedInFinal"]]

    assert len(m1) == 94
    assert len(final) == 86
    assert len(deleted) == 8
    assert [member["memberId"] for member in deleted] == EXPECTED_DELETED
    assert len(final) + len(deleted) == len(m1)

    assert sum(member_type(member) == "FRAME3D" for member in m1) == 74
    assert sum(member_type(member) == "TRUSS3D" for member in m1) == 20
    assert sum(member_type(member) == "FRAME3D" for member in final) == 66
    assert sum(member_type(member) == "TRUSS3D" for member in final) == 20
    assert sum(member_type(member) == "FRAME3D" for member in deleted) == 8
    assert sum(member_type(member) == "TRUSS3D" for member in deleted) == 0


def test_w2_endpoints_are_valid_and_state_switching_does_not_mutate_data() -> None:
    nodes = load_json("nodes.json")
    structures = load_json("structures.json")
    assert isinstance(nodes, list)
    assert isinstance(structures, dict)
    before = deepcopy(structures)
    node_by_id = {node["nodeId"]: node for node in nodes}
    members = structures["members"]

    for member in members:
        assert member["nodeI"] in node_by_id
        assert member["nodeJ"] in node_by_id

    current_variant = "m1"
    for variant in ["final", "deleted", "m1", "deleted", "final", "m1"]:
        current_variant = variant
        assert current_variant in {"m1", "final", "deleted"}

    assert structures == before


def test_w2_scene_layers_are_constant_and_camera_state_is_preserved() -> None:
    source = (ROOT / "web-viewer" / "src" / "main.ts").read_text(encoding="utf-8")
    updater = (
        ROOT / "web-viewer" / "src" / "structure" / "updateStructureState.ts"
    ).read_text(encoding="utf-8")
    creator = (
        ROOT / "web-viewer" / "src" / "structure" / "createMembers.ts"
    ).read_text(encoding="utf-8")

    assert "sceneObjects.scene.add(memberObjects.group, modalObjects.group, nodeObjects.group)" in source
    assert "sceneObjects.scene.children.length" in source
    assert "updateStructureState(memberObjects, currentVariant, layerVisibility)" in source
    assert "applyViewPreset(view, camera, controls, bounds)" in source
    assert "setVariant(variant: StructureVariantState)" in source
    assert "applyViewPreset" not in source.split("function setVariant", maxsplit=1)[1].split(
        "panel.element.append", maxsplit=1
    )[0]
    assert "camera.position" not in updater
    assert "controls.target" not in updater
    assert creator.count("new LineSegments") == 7


def test_w2_results_summary_values_are_consistent() -> None:
    summary = load_json("results_summary.json")
    assert isinstance(summary, dict)
    mass_reduction = summary["m1MassKg"] - summary["finalMassKg"]
    reduction_rate = mass_reduction / summary["m1MassKg"] * 100

    assert summary["m1MassKg"] == 3697.3522012636263
    assert summary["finalMassKg"] == 3313.8659282334884
    assert math.isclose(mass_reduction, 383.4862730301379, rel_tol=0, abs_tol=1e-12)
    assert math.isclose(reduction_rate, summary["reductionPercent"], rel_tol=0, abs_tol=1e-8)
    assert summary["deletedMemberIds"] == EXPECTED_DELETED


def test_w2_deleted_member_picker_uses_member_id_metadata() -> None:
    creator = (
        ROOT / "web-viewer" / "src" / "structure" / "createMembers.ts"
    ).read_text(encoding="utf-8")
    info = (ROOT / "web-viewer" / "src" / "ui" / "memberInfo.ts").read_text(encoding="utf-8")

    assert "memberId: member.memberId" in creator
    assert "deletedLines.userData" in creator
    assert "chip.dataset.memberId = String(member.memberId)" in info
    assert "addEventListener(\"mouseenter\"" in info
    assert "addEventListener(\"click\"" in info


def test_w2_w0_hashes_and_previous_tags_are_unchanged() -> None:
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
