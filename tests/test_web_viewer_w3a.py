from __future__ import annotations

import hashlib
import json
import math
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "web-viewer" / "public" / "data"

EXPECTED_W0_HASHES = {
    "project_manifest.json": "32b6427dd8b56360c77c892d72a7013f3e88b90dbbbbd6b3d7be880a75566dce",
    "nodes.json": "80f055ce05f60953c9a57640f17a11994a90c5b0e125aeed2b8e6c3b5bdd4f02",
    "structures.json": "9810b9dae049e2a386cd8aa7a94057a0a54a57777f5f962f96023ef73294f44c",
    "modal_shapes.json": "e4dfd88695073cec7d9ef8c458ccba9af6b411004bce3b5bdd4f02",
    "results_summary.json": "c524bbd47d47c3c85146bba0a2fc435bae89bea71d46eb5b8e2b1035c07a72c6",
}
EXPECTED_W0_HASHES["modal_shapes.json"] = "e4dfd88695073cec7d9ef8c458ccba9af6b411004bce3b461afca7fb29bc3b4c"

EXPECTED_TAGS = {
    "web-viewer-w0": "7299846b11187a290bf726fcd774cb6b1571f0d7",
    "web-viewer-w1": "1c16d604ba4c5df0fe38734f361e93a46fcf2564",
    "web-viewer-w2": "3c0c5f963be22e6e093163a7c116605407234e9e",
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


def bbox_diagonal(nodes: list[dict[str, float]]) -> float:
    xs = [node["x"] for node in nodes]
    ys = [node["y"] for node in nodes]
    zs = [node["z"] for node in nodes]
    return math.dist((min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))


def test_w3a_modal_shapes_cover_first_five_modes_with_translations_only() -> None:
    nodes = load_json("nodes.json")
    modes = load_json("modal_shapes.json")
    assert isinstance(nodes, list)
    assert isinstance(modes, list)
    node_ids = {node["nodeId"] for node in nodes}

    assert [mode["mode"] for mode in modes] == [1, 2, 3, 4, 5]
    for mode in modes:
        translations = mode["nodeTranslations"]
        assert len(translations) == 29
        assert {item["nodeId"] for item in translations} == node_ids
        for item in translations:
            assert set(item) == {"nodeId", "ux", "uy", "uz"}


def test_w3a_modal_state_uses_final_structure_only() -> None:
    structures = load_json("structures.json")
    assert isinstance(structures, dict)
    final_members = [member for member in structures["members"] if member["activeInFinal"]]

    assert len(final_members) == 86
    assert sum(member_type(member) == "FRAME3D" for member in final_members) == 66
    assert sum(member_type(member) == "TRUSS3D" for member in final_members) == 20


def test_w3a_static_modal_formula_phase_and_scale() -> None:
    nodes = load_json("nodes.json")
    modes = load_json("modal_shapes.json")
    assert isinstance(nodes, list)
    assert isinstance(modes, list)
    node_by_id = {node["nodeId"]: node for node in nodes}
    diagonal = bbox_diagonal(nodes)

    for mode in modes:
        vectors = {
            item["nodeId"]: (item["ux"], item["uy"], item["uz"])
            for item in mode["nodeTranslations"]
        }
        norms = {
            node_id: math.sqrt(ux * ux + uy * uy + uz * uz)
            for node_id, (ux, uy, uz) in vectors.items()
        }
        phi_max = max(norms.values())
        max_node_id = max(norms, key=norms.get)
        assert phi_max > 1e-14

        ratio_displacements: list[float] = []
        for ratio in [0.01, 0.02, 0.03, 0.05]:
            scale = ratio * diagonal / phi_max
            node = node_by_id[max_node_id]
            ux, uy, uz = vectors[max_node_id]
            positive = (
                node["x"] + scale * ux,
                node["y"] + scale * uy,
                node["z"] + scale * uz,
            )
            negative = (
                node["x"] - scale * ux,
                node["y"] - scale * uy,
                node["z"] - scale * uz,
            )
            undeformed = (node["x"], node["y"], node["z"])
            assert undeformed == (node["x"], node["y"], node["z"])
            assert all(
                math.isclose(positive[index] - node[axis], -(negative[index] - node[axis]))
                for index, axis in enumerate(["x", "y", "z"])
            )
            ratio_displacements.append(math.dist(undeformed, positive))
            assert math.isclose(ratio_displacements[-1], ratio * diagonal, rel_tol=0, abs_tol=1e-12)

        assert math.isclose(ratio_displacements[1] / ratio_displacements[0], 2.0)
        assert math.isclose(ratio_displacements[2] / ratio_displacements[0], 3.0)
        assert math.isclose(ratio_displacements[3] / ratio_displacements[0], 5.0)


def test_w3a_modal_implementation_does_not_accumulate_or_reset_camera() -> None:
    main = (ROOT / "web-viewer" / "src" / "main.ts").read_text(encoding="utf-8")
    apply_modal = (ROOT / "web-viewer" / "src" / "modal" / "applyModalShape.ts").read_text(
        encoding="utf-8"
    )
    updater = (ROOT / "web-viewer" / "src" / "modal" / "updateModalGeometry.ts").read_text(
        encoding="utf-8"
    )

    assert "currentVariant === \"modal\"" in main
    assert "variantSets.finalMembers" in main
    assert "restoreOriginalNodePositions()" in main
    assert "writeDeformedNodePositionsAtPhase(" in main
    assert "sceneObjects.scene.children.length" in main
    modal_switch_body = main.split("function setVariant", maxsplit=1)[1].split(
        "panel.element.append", maxsplit=1
    )[0]
    assert "applyViewPreset" not in modal_switch_body
    assert "camera.position" not in modal_switch_body
    assert "controls.target" not in modal_switch_body
    assert "node.x + phaseFactor * metrics.scale * vector.ux" in apply_modal
    assert "node.y + phaseFactor * metrics.scale * vector.uy" in apply_modal
    assert "node.z + phaseFactor * metrics.scale * vector.uz" in apply_modal
    assert "writeDeformedNodePositionsAtPhase" in apply_modal
    assert "Math.sin(animationPhaseRadians)" in apply_modal
    assert "rx" not in apply_modal.lower()
    assert "ry" not in apply_modal.lower()
    assert "rz" not in apply_modal.lower()
    assert updater.count("new LineSegments") == 3
    assert "attribute.array.set(values)" not in updater
    assert "values[offset]" in updater


def test_w3a_modal_info_contains_required_warnings() -> None:
    info = (ROOT / "web-viewer" / "src" / "ui" / "modalInfoPanel.ts").read_text(encoding="utf-8")
    assert "振型已经归一化，当前幅值仅为显示缩放，不代表实际动力位移。" in info
    assert "该阶存在较明显局部化特征，显示结果应结合模态审计解释。" in info
    assert "metrics.shape.mode === 3 || metrics.shape.mode === 5" in info


def test_w3a_w0_hashes_and_previous_tags_are_unchanged() -> None:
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
