from __future__ import annotations

import hashlib
import json
import subprocess
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VIEWER = ROOT / "web-viewer"
DATA_DIR = VIEWER / "public" / "data"
DIST = VIEWER / "dist"
RELEASE_DIR = ROOT / "release" / "web-viewer-final"
ZIP_PATH = ROOT / "release" / "web-viewer-final.zip"

EXPECTED_W0_HASHES = {
    "project_manifest.json": "32b6427dd8b56360c77c892d72a7013f3e88b90dbbbbd6b3d7be880a75566dce",
    "nodes.json": "80f055ce05f60953c9a57640f17a11994a90c5b0e125aeed2b8e6c3b5bdd4f02",
    "structures.json": "9810b9dae049e2a386cd8aa7a94057a0a54a57777f5f962f96023ef73294f44c",
    "modal_shapes.json": "e4dfd88695073cec7d9ef8c458ccba9af6b411004bce3b461afca7fb29bc3b4c",
    "results_summary.json": "c524bbd47d47c3c85146bba0a2fc435bae89bea71d46eb5b8e2b1035c07a72c6",
}

EXPECTED_TAGS = {
    "task1-baseline-m1": "7cf80541d7877243720f1b6744ce71fc220562d8",
    "task2-final-topology": "8424563ecdca38267ba3a0db3e1d44be0afe8bab",
    "task3-final-modal": "c8e1adc2d29a6c34fe74f6ea443de5ffb954e075",
    "course-project-final": "f2ed482bfbf7cfbed01c338a2a9990979cc216ea",
    "web-viewer-w0": "7299846b11187a290bf726fcd774cb6b1571f0d7",
    "web-viewer-w1": "1c16d604ba4c5df0fe38734f361e93a46fcf2564",
    "web-viewer-w2": "3c0c5f963be22e6e093163a7c116605407234e9e",
    "web-viewer-w3a": "8091586a2c1f1a7e90ea8badb820641a1085f283",
    "web-viewer-w3b": "0430106f6fa14bd8738cd899a0875c61fd8b9e9b",
    "web-viewer-w4a": "ce88bbd395827b1f0db44631d4b237fd09ec2b4b",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def test_w4b_readmes_and_runtime_commands_are_documented() -> None:
    root_readme = (ROOT / "README.md").read_text(encoding="utf-8")
    viewer_readme = (VIEWER / "README.md").read_text(encoding="utf-8")
    package = load_json(VIEWER / "package.json")

    for text in [root_readme, viewer_readme]:
        assert "pnpm install --frozen-lockfile" in text
        assert "pnpm run dev" in text
        assert "pnpm run build" in text
        assert "pnpm run preview" in text
        assert "Do not" in text and "index.html" in text

    assert (VIEWER / "pnpm-lock.yaml").exists()
    assert package["packageManager"] == "pnpm@11.7.0"


def test_w4b_vite_base_and_dist_are_portable() -> None:
    vite_config = (VIEWER / "vite.config.ts").read_text(encoding="utf-8")
    assert 'base: "./"' in vite_config

    assert (DIST / "index.html").exists()
    assert any((DIST / "assets").glob("*.js"))
    assert any((DIST / "assets").glob("*.css"))
    for filename, expected_hash in EXPECTED_W0_HASHES.items():
        assert sha256(DIST / "data" / filename) == expected_hash

    forbidden = ["C:/", "C:\\", "D:/", "D:\\", "Users/Tiffany", ".codex", "node_modules"]
    for path in DIST.rglob("*"):
        if path.is_file() and path.suffix.lower() in {".html", ".js", ".css", ".json"}:
            text = path.read_text(encoding="utf-8", errors="ignore")
            for marker in forbidden:
                assert marker not in text


def test_w4b_release_package_structure_and_manifest() -> None:
    assert RELEASE_DIR.exists()
    assert ZIP_PATH.exists()
    for name in [
        "dist",
        "README.md",
        "VERSION.txt",
        "CHECKSUMS.sha256",
        "frozen_artifacts.json",
        "browser_validation.json",
        "delivery_manifest.json",
    ]:
        assert (RELEASE_DIR / name).exists()

    manifest = load_json(RELEASE_DIR / "delivery_manifest.json")
    for field in [
        "projectName",
        "releaseVersion",
        "sourceBranch",
        "sourceCommit",
        "sourceTag",
        "buildCommand",
        "nodeVersion",
        "pnpmVersion",
        "fileCount",
        "distMainFiles",
        "w0JsonHashes",
        "task1MassKg",
        "task2MassKg",
        "reductionPercent",
        "firstFiveFrequenciesHz",
        "testCount",
        "buildTime",
        "releaseZipSha256",
    ]:
        assert field in manifest
    assert manifest["sourceTag"] == "web-viewer-w4a"
    assert manifest["w0JsonHashes"] == EXPECTED_W0_HASHES
    assert manifest["task1MassKg"] == 3697.3522012636263
    assert manifest["task2MassKg"] == 3313.8659282334884
    assert manifest["reductionPercent"] == 10.371916223258163
    assert manifest["firstFiveFrequenciesHz"] == [
        6.663961104104659,
        6.691778332179082,
        8.919306671254873,
        9.769640004398978,
        10.019342247703111,
    ]
    assert manifest["releaseZipSha256"] == sha256(ZIP_PATH)


def test_w4b_release_excludes_forbidden_content_and_checksums_verify() -> None:
    forbidden_parts = {"node_modules", ".git", "__pycache__", ".pytest_cache", ".ruff_cache", ".idea"}
    for path in RELEASE_DIR.rglob("*"):
        assert forbidden_parts.isdisjoint(path.parts)

    checksum_lines = (RELEASE_DIR / "CHECKSUMS.sha256").read_text(encoding="utf-8").splitlines()
    assert checksum_lines
    for line in checksum_lines:
        digest, relative = line.split("  ", maxsplit=1)
        assert sha256(RELEASE_DIR / relative) == digest

    with zipfile.ZipFile(ZIP_PATH) as archive:
        names = archive.namelist()
    assert "web-viewer-final/dist/index.html" in names
    assert "web-viewer-final/delivery_manifest.json" in names
    assert not any("node_modules" in name or ".git" in name for name in names)


def test_w4b_frozen_artifacts_browser_validation_and_tags() -> None:
    frozen = load_json(RELEASE_DIR / "frozen_artifacts.json")
    validation = load_json(RELEASE_DIR / "browser_validation.json")
    assert frozen == EXPECTED_TAGS
    statuses = {item["name"]: item["status"] for item in validation["browsers"]}
    assert statuses["Chromium"] == "tested"
    assert statuses["Microsoft Edge"] in {"not_available", "not_tested", "tested"}
    assert statuses["Mobile viewport 390x844"] == "tested"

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


def test_w4b_w0_hashes_are_unchanged() -> None:
    for filename, expected_hash in EXPECTED_W0_HASHES.items():
        assert sha256(DATA_DIR / filename) == expected_hash
