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
    "modal_shapes.json": "e4dfd88695073cec7d9ef8c458ccba9af6b411004bce3b461afca7fb29bc3b4c",
    "results_summary.json": "c524bbd47d47c3c85146bba0a2fc435bae89bea71d46eb5b8e2b1035c07a72c6",
}

EXPECTED_TAGS = {
    "web-viewer-w0": "7299846b11187a290bf726fcd774cb6b1571f0d7",
    "web-viewer-w1": "1c16d604ba4c5df0fe38734f361e93a46fcf2564",
    "web-viewer-w2": "3c0c5f963be22e6e093163a7c116605407234e9e",
    "web-viewer-w3a": "8091586a2c1f1a7e90ea8badb820641a1085f283",
}


def load_json(name: str) -> object:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bbox_diagonal(nodes: list[dict[str, float]]) -> float:
    xs = [node["x"] for node in nodes]
    ys = [node["y"] for node in nodes]
    zs = [node["z"] for node in nodes]
    return math.dist((min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))


def mode_positions(
    nodes: list[dict[str, float]],
    mode: dict[str, object],
    phase_radians: float,
    ratio: float,
) -> dict[int, tuple[float, float, float]]:
    diagonal = bbox_diagonal(nodes)
    vectors = {
        item["nodeId"]: (item["ux"], item["uy"], item["uz"])
        for item in mode["nodeTranslations"]
    }
    phi_max = max(math.hypot(*vector) for vector in vectors.values())
    scale = ratio * diagonal / phi_max
    factor = math.sin(phase_radians)
    return {
        node["nodeId"]: (
            node["x"] + factor * scale * vectors[node["nodeId"]][0],
            node["y"] + factor * scale * vectors[node["nodeId"]][1],
            node["z"] + factor * scale * vectors[node["nodeId"]][2],
        )
        for node in nodes
    }


def max_position_error(
    left: dict[int, tuple[float, float, float]],
    right: dict[int, tuple[float, float, float]],
) -> float:
    return max(math.dist(left[node_id], right[node_id]) for node_id in left)


def test_w3b_animation_formula_matches_static_key_phases() -> None:
    nodes = load_json("nodes.json")
    modes = load_json("modal_shapes.json")
    assert isinstance(nodes, list)
    assert isinstance(modes, list)
    mode1 = modes[0]
    original = {node["nodeId"]: (node["x"], node["y"], node["z"]) for node in nodes}

    phase0 = mode_positions(nodes, mode1, 0, 0.02)
    positive = mode_positions(nodes, mode1, math.pi / 2, 0.02)
    phase_pi = mode_positions(nodes, mode1, math.pi, 0.02)
    negative = mode_positions(nodes, mode1, 3 * math.pi / 2, 0.02)

    assert max_position_error(phase0, original) == 0
    assert max_position_error(phase_pi, original) <= 1e-14
    assert max_position_error(positive, original) > 0
    assert max_position_error(negative, original) > 0

    for node_id, base in original.items():
        for axis in range(3):
            assert math.isclose(
                positive[node_id][axis] - base[axis],
                -(negative[node_id][axis] - base[axis]),
                rel_tol=0,
                abs_tol=1e-12,
            )


def test_w3b_animation_speed_periods_are_visual_only_and_linear() -> None:
    periods = {0.25: 8.0, 0.5: 4.0, 1.0: 2.0, 1.5: 4.0 / 3.0, 2.0: 1.0}
    for speed, period in periods.items():
        assert math.isclose(2.0 / speed, period)

    clock = (ROOT / "web-viewer" / "src" / "modal" / "animationClock.ts").read_text(
        encoding="utf-8"
    )
    controls = (
        ROOT / "web-viewer" / "src" / "ui" / "modalAnimationControls.ts"
    ).read_text(encoding="utf-8")
    assert "BASE_ANIMATION_PERIOD_SECONDS = 2" in clock
    assert "FULL_CYCLE_RADIANS * speed * deltaMs" in clock
    assert "动画速度仅用于可视化，不代表真实时间尺度；显示幅值不代表实际动力位移。" in controls


def test_w3b_animation_state_transitions_and_single_raf_loop() -> None:
    main = (ROOT / "web-viewer" / "src" / "main.ts").read_text(encoding="utf-8")
    state = (ROOT / "web-viewer" / "src" / "modal" / "animationState.ts").read_text(
        encoding="utf-8"
    )
    animator = (ROOT / "web-viewer" / "src" / "modal" / "modalAnimator.ts").read_text(
        encoding="utf-8"
    )

    assert main.count("requestAnimationFrame(") == 2
    assert "const rafLoopCount = 1" in main
    assert "sceneRoot.dataset.rafLoopCount" in main
    assert "new ModalAnimator()" in main
    assert "currentVariant === \"modal\"" in main
    assert "stopAnimation(modalState)" in main
    assert "pauseAnimation(modalState)" in main
    assert "modalAnimator.resetClock()" in main
    assert "updateMode(state: ModalDisplayState, mode: number)" in (
        ROOT / "web-viewer" / "src" / "modal" / "modalState.ts"
    ).read_text(encoding="utf-8")
    assert "mode, phase: 0, animationPhaseRadians: 0, isPlaying: false" in (
        ROOT / "web-viewer" / "src" / "modal" / "modalState.ts"
    ).read_text(encoding="utf-8")
    assert "pauseAnimation" in state
    assert "animationPhaseRadians: 0" in state
    assert "!this.visibilityProvider()" in animator
    assert "advanceAnimationPhase" in animator


def test_w3b_animation_updates_reuse_existing_scene_resources() -> None:
    apply_modal = (ROOT / "web-viewer" / "src" / "modal" / "applyModalShape.ts").read_text(
        encoding="utf-8"
    )
    updater = (
        ROOT / "web-viewer" / "src" / "modal" / "updateModalGeometry.ts"
    ).read_text(encoding="utf-8")
    main = (ROOT / "web-viewer" / "src" / "main.ts").read_text(encoding="utf-8")

    assert "writeDeformedNodePositionsAtPhase" in main
    assert "modalNodePositions" in main
    assert "position.set(" in apply_modal
    write_body = apply_modal.split(
        "export function writeDeformedNodePositionsForFactor", maxsplit=1
    )[1].split("export function writeDeformedNodePositionsAtPhase", maxsplit=1)[0]
    assert "new Vector3(" not in write_body
    assert "const values = attribute.array" in updater
    assert "attribute.array.set(values)" not in updater
    assert updater.count("new LineSegments") == 3
    assert main.count("window.addEventListener(\"resize\"") == 1


def test_w3b_w0_hashes_and_existing_tags_are_unchanged() -> None:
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
