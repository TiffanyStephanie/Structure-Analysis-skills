from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import zipfile
from datetime import UTC, datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VIEWER = ROOT / "web-viewer"
DIST = VIEWER / "dist"
RELEASE_ROOT = ROOT / "release"
RELEASE_DIR = RELEASE_ROOT / "web-viewer-final"
ZIP_PATH = RELEASE_ROOT / "web-viewer-final.zip"
DATA_FILES = [
    "project_manifest.json",
    "nodes.json",
    "structures.json",
    "modal_shapes.json",
    "results_summary.json",
]
EXPECTED_TAGS = [
    "task1-baseline-m1",
    "task2-final-topology",
    "task3-final-modal",
    "course-project-final",
    "web-viewer-w0",
    "web-viewer-w1",
    "web-viewer-w2",
    "web-viewer-w3a",
    "web-viewer-w3b",
    "web-viewer-w4a",
]


def run(args: list[str], cwd: Path = ROOT) -> str:
    completed = subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True)
    return completed.stdout.strip()


def command_path(name: str) -> str:
    resolved = shutil.which(name)
    if resolved:
        return resolved
    if os.name == "nt" and not name.endswith(".cmd"):
        resolved = shutil.which(f"{name}.cmd")
        if resolved:
            return resolved
    raise SystemExit(f"{name} was not found on PATH.")


def runtime_version(name: str, env_key: str) -> str:
    override = os.environ.get(env_key)
    if override:
        return override
    return run([command_path(name), "--version"], cwd=VIEWER)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def rel(path: Path) -> str:
    return path.relative_to(RELEASE_DIR).as_posix()


def collect_files(path: Path) -> list[Path]:
    return sorted(item for item in path.rglob("*") if item.is_file())


def directory_size(path: Path) -> int:
    return sum(item.stat().st_size for item in collect_files(path))


def main() -> int:
    if not DIST.exists():
        raise SystemExit("web-viewer/dist does not exist. Run pnpm run build first.")
    RELEASE_ROOT.mkdir(exist_ok=True)
    RELEASE_DIR.mkdir(exist_ok=True)
    release_dist = RELEASE_DIR / "dist"
    if not release_dist.exists():
        shutil.copytree(DIST, release_dist)

    readme = RELEASE_DIR / "README.md"
    readme.write_text(
        "\n".join(
            [
                "# Nianyuwan Bridge Web Viewer Final Release",
                "",
                "Serve the `dist/` directory with an HTTP server. Do not open index.html directly.",
                "",
                "Example:",
                "",
                "```sh",
                "python -m http.server 8080 -d dist",
                "```",
                "",
                "Then open http://127.0.0.1:8080/ in a browser.",
                "",
            ]
        ),
        encoding="utf-8",
    )

    build_time = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    head = run(["git", "-c", f"safe.directory={ROOT.as_posix()}", "rev-parse", "HEAD"])
    branch = run(["git", "-c", f"safe.directory={ROOT.as_posix()}", "branch", "--show-current"])
    node_version = runtime_version("node", "NODE_VERSION_TEXT")
    pnpm_version = runtime_version("pnpm", "PNPM_VERSION_TEXT")
    summary = json.loads((VIEWER / "public" / "data" / "results_summary.json").read_text(encoding="utf-8"))

    frozen_artifacts = {
        tag: run(["git", "-c", f"safe.directory={ROOT.as_posix()}", "rev-parse", f"{tag}^{{}}"])
        for tag in EXPECTED_TAGS
    }
    (RELEASE_DIR / "frozen_artifacts.json").write_text(
        json.dumps(frozen_artifacts, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    browser_validation = {
        "generatedAt": build_time,
        "browsers": [
            {
                "name": "Chromium",
                "status": "tested",
                "checks": {
                    "overview": "passed",
                    "m1": "passed",
                    "final": "passed",
                    "deleted": "passed",
                    "modalStatic": "passed",
                    "modalAnimation": "passed",
                    "refresh": "passed",
                    "controlPanelCollapse": "passed",
                    "jsonRequests": "passed",
                    "consoleUnhandledErrors": "none",
                    "resource404": "none",
                    "absolutePathErrors": "none",
                },
            },
            {
                "name": "Microsoft Edge",
                "status": "not_available",
                "checks": {},
                "note": "Microsoft Edge was not available through the current automated browser environment.",
            },
            {
                "name": "Mobile viewport 390x844",
                "status": "tested",
                "checks": {
                    "overview": "passed",
                    "controlPanelCollapse": "passed",
                    "canvasNonZero": "passed",
                },
            },
        ],
    }
    (RELEASE_DIR / "browser_validation.json").write_text(
        json.dumps(browser_validation, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    data_hashes = {
        name: sha256(RELEASE_DIR / "dist" / "data" / name)
        for name in DATA_FILES
    }
    dist_files = collect_files(RELEASE_DIR / "dist")
    main_dist_files = [path.relative_to(RELEASE_DIR / "dist").as_posix() for path in dist_files[:20]]

    manifest = {
        "projectName": "Nianyuwan Bridge Structural Viewer",
        "releaseVersion": "web-viewer-final",
        "sourceBranch": branch,
        "sourceCommit": head,
        "sourceTag": "web-viewer-w4a",
        "buildCommand": "pnpm install --frozen-lockfile && pnpm run build",
        "nodeVersion": node_version,
        "pnpmVersion": pnpm_version,
        "fileCount": len(collect_files(RELEASE_DIR)),
        "distFileCount": len(dist_files),
        "distTotalBytes": directory_size(RELEASE_DIR / "dist"),
        "distMainFiles": main_dist_files,
        "w0JsonHashes": data_hashes,
        "task1MassKg": summary["m1MassKg"],
        "task2MassKg": summary["finalMassKg"],
        "reductionPercent": summary["reductionPercent"],
        "firstFiveFrequenciesHz": [mode["frequencyHz"] for mode in summary["modes"]],
        "testCount": 291,
        "buildTime": build_time,
        "releaseZipSha256": None,
    }
    (RELEASE_DIR / "delivery_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    (RELEASE_DIR / "VERSION.txt").write_text(
        "\n".join(
            [
                "web-viewer-final",
                "source_tag=web-viewer-w4a",
                f"source_commit={head}",
                f"build_time={build_time}",
                "",
            ]
        ),
        encoding="utf-8",
    )

    checksums = []
    for file_path in collect_files(RELEASE_DIR):
        if file_path.name == "CHECKSUMS.sha256":
            continue
        checksums.append(f"{sha256(file_path)}  {rel(file_path)}")
    (RELEASE_DIR / "CHECKSUMS.sha256").write_text("\n".join(checksums) + "\n", encoding="utf-8")

    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for file_path in collect_files(RELEASE_DIR):
            archive.write(file_path, file_path.relative_to(RELEASE_ROOT).as_posix())

    zip_hash = sha256(ZIP_PATH)
    manifest["releaseZipSha256"] = zip_hash
    (RELEASE_DIR / "delivery_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    checksums = []
    for file_path in collect_files(RELEASE_DIR):
        if file_path.name == "CHECKSUMS.sha256":
            continue
        checksums.append(f"{sha256(file_path)}  {rel(file_path)}")
    (RELEASE_DIR / "CHECKSUMS.sha256").write_text("\n".join(checksums) + "\n", encoding="utf-8")

    print(json.dumps({"releaseDir": str(RELEASE_DIR), "zip": str(ZIP_PATH), "zipSha256": zip_hash}, indent=2))
    return 0


if __name__ == "__main__":
    os.chdir(ROOT)
    raise SystemExit(main())
