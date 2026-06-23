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
    "web-viewer-w3b": "0430106f6fa14bd8738cd899a0875c61fd8b9e9b",
}


def load_json(name: str) -> object:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_w4a_navigation_and_formal_layout_sections_exist() -> None:
    navigation = (ROOT / "web-viewer" / "src" / "ui" / "navigation.ts").read_text(
        encoding="utf-8"
    )
    layout = (ROOT / "web-viewer" / "src" / "ui" / "appLayout.ts").read_text(
        encoding="utf-8"
    )
    control_panel = (
        ROOT / "web-viewer" / "src" / "ui" / "createControlPanel.ts"
    ).read_text(encoding="utf-8")

    for label in ["Overview", "M1 Structure", "Final Structure", "Deleted Members", "Modal Analysis"]:
        assert label in navigation
    assert "header-slot" in layout
    assert "control-column" in layout
    assert "scene-root" in layout
    assert "details-column" in layout
    assert "footer-slot" in layout
    assert "Hide controls" in layout
    assert "Loading frozen visualization data" in layout
    assert "View controls" in control_panel
    assert "Layer visibility" in control_panel


def test_w4a_page_statistics_are_derived_from_frozen_data() -> None:
    nodes = load_json("nodes.json")
    structures = load_json("structures.json")
    summary = load_json("results_summary.json")
    modes = load_json("modal_shapes.json")
    assert isinstance(nodes, list)
    assert isinstance(structures, dict)
    assert isinstance(summary, dict)
    assert isinstance(modes, list)

    members = structures["members"]
    m1 = [member for member in members if member["activeInM1"]]
    final = [member for member in members if member["activeInFinal"]]
    assert len(nodes) == 29
    assert len(members) == 97
    assert len(m1) == 94
    assert len(final) == 86
    assert summary["m1MassKg"] == 3697.3522012636263
    assert summary["finalMassKg"] == 3313.8659282334884
    assert math.isclose(summary["m1MassKg"] - summary["finalMassKg"], 383.4862730301379)
    assert math.isclose(summary["reductionPercent"], 10.371916223258163)
    assert [mode["frequencyHz"] for mode in modes] == [
        6.663961104104659,
        6.691778332179082,
        8.919306671254873,
        9.769640004398978,
        10.019342247703111,
    ]

    project_summary = (
        ROOT / "web-viewer" / "src" / "ui" / "projectSummary.ts"
    ).read_text(encoding="utf-8")
    assert "sourceElementRecords: data.structures.members.length" in project_summary
    assert "m1MassKg: summary.m1MassKg" in project_summary
    assert "finalMassKg: summary.finalMassKg" in project_summary
    assert "frequencyHz: shape.frequencyHz" in project_summary


def test_w4a_required_explanatory_text_is_present() -> None:
    help_panel = (ROOT / "web-viewer" / "src" / "ui" / "helpPanel.ts").read_text(
        encoding="utf-8"
    )
    footer = (ROOT / "web-viewer" / "src" / "ui" / "footer.ts").read_text(encoding="utf-8")
    animation_controls = (
        ROOT / "web-viewer" / "src" / "ui" / "modalAnimationControls.ts"
    ).read_text(encoding="utf-8")
    modal_info = (
        ROOT / "web-viewer" / "src" / "ui" / "modalInfoPanel.ts"
    ).read_text(encoding="utf-8")

    for text in [
        "X: 纵桥向",
        "Y: 竖向",
        "Z: 横桥向",
        "最终结构保留86根构件",
        "振型向量经过归一化",
        "动画速度不代表真实时间尺度",
        "第3和第5阶存在较明显局部化特征",
        "网页不对计算结果进行平滑或修正",
        "Q235，fy = 235 MPa",
        "设计荷载为60 kN/节点",
        "强度判断不重复除以1.5",
        "理想化杆件理论钢材质量",
    ]:
        assert text in help_panel

    assert "display-only" in footer
    assert "动画速度仅用于可视化" in animation_controls
    assert "metrics.shape.mode === 3 || metrics.shape.mode === 5" in modal_info


def test_w4a_modal_leave_stops_animation_and_w3_static_controls_remain() -> None:
    main = (ROOT / "web-viewer" / "src" / "main.ts").read_text(encoding="utf-8")
    modal_controls = (
        ROOT / "web-viewer" / "src" / "ui" / "modalControls.ts"
    ).read_text(encoding="utf-8")

    assert "function setNavigation(state: NavigationState)" in main
    assert "setVariant(\"m1\")" in main
    assert "wasModal && currentVariant !== \"modal\"" in main
    assert "stopAnimation(modalState)" in main
    assert "pauseAnimation(modalState)" in main
    for label in ["Negative", "Undeformed", "Positive"]:
        assert label in modal_controls


def test_w4a_responsive_loading_and_error_states_are_available() -> None:
    css = (ROOT / "web-viewer" / "src" / "style.css").read_text(encoding="utf-8")
    main = (ROOT / "web-viewer" / "src" / "main.ts").read_text(encoding="utf-8")
    layout = (ROOT / "web-viewer" / "src" / "ui" / "appLayout.ts").read_text(
        encoding="utf-8"
    )

    for breakpoint in ["max-width: 1180px", "max-width: 820px", "max-width: 430px"]:
        assert breakpoint in css
    assert "controls-collapsed" in css
    assert "button:focus-visible" in css
    assert "overflow-wrap: anywhere" in css
    assert "renderLoading()" in main
    assert "renderError" in main
    assert "w4aError" in main
    assert "showError" in layout


def test_w4a_w0_hashes_and_all_sealed_tags_are_unchanged() -> None:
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
