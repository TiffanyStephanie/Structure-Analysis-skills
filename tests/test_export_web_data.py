from __future__ import annotations

import hashlib
import json
from pathlib import Path

from bridge.export_web_data import (
    EXPECTED_DELETED_MEMBERS,
    build_web_data,
    export_web_data,
    repo_root,
)


def test_build_web_data_contract() -> None:
    exported = build_web_data(repo_root())

    assert len(exported.nodes) == 29
    assert len({node["nodeId"] for node in exported.nodes}) == 29

    members = exported.structures["members"]
    assert sum(member["activeInM1"] for member in members) == 94
    assert sum(member["activeInFinal"] for member in members) == 86
    assert [member["memberId"] for member in members if member["deletedInFinal"]] == (
        EXPECTED_DELETED_MEMBERS
    )

    node_ids = {node["nodeId"] for node in exported.nodes}
    for member in members:
        assert member["nodeI"] in node_ids
        assert member["nodeJ"] in node_ids
        assert member["elementType"] in {"FRAME3D", "TRUSS3D"}
        assert member["designGroup"]
        assert member["sectionName"]

    assert len(exported.modal_shapes) == 5
    for shape in exported.modal_shapes:
        assert shape["normalization"] == "normalized modal shape, not actual displacement"
        translations = shape["nodeTranslations"]
        assert len(translations) == 29
        assert {item["nodeId"] for item in translations} == node_ids
        assert all(set(item) == {"nodeId", "ux", "uy", "uz"} for item in translations)

    assert exported.results_summary["m1MassKg"] == 3697.3522012636263
    assert exported.results_summary["finalMassKg"] == 3313.8659282334884
    assert exported.results_summary["reductionPercent"] == 10.371916223258163
    assert exported.results_summary["finalActiveMembers"] == 86
    assert exported.results_summary["deletedMemberIds"] == EXPECTED_DELETED_MEMBERS


def test_export_web_data_is_deterministic(tmp_path: Path) -> None:
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"

    first_hashes = export_web_data(repo_root(), first_dir)
    second_hashes = export_web_data(repo_root(), second_dir)

    assert first_hashes == second_hashes

    for filename in [
        "project_manifest.json",
        "nodes.json",
        "structures.json",
        "modal_shapes.json",
        "results_summary.json",
    ]:
        first_bytes = (first_dir / filename).read_bytes()
        second_bytes = (second_dir / filename).read_bytes()
        assert first_bytes == second_bytes
        assert hashlib.sha256(first_bytes).hexdigest() == first_hashes[filename]
        json.loads(first_bytes)


def test_tags_and_frozen_hashes_are_checked() -> None:
    exported = build_web_data(repo_root())

    assert exported.manifest["tagCommits"]["task1-baseline-m1"] == (
        "7cf80541d7877243720f1b6744ce71fc220562d8"
    )
    assert exported.manifest["tagCommits"]["task2-final-topology"] == (
        "8424563ecdca38267ba3a0db3e1d44be0afe8bab"
    )
    assert exported.manifest["tagCommits"]["task3-final-modal"] == (
        "c8e1adc2d29a6c34fe74f6ea443de5ffb954e075"
    )
    assert exported.manifest["tagCommits"]["course-project-final"] == (
        "f2ed482bfbf7cfbed01c338a2a9990979cc216ea"
    )
    assert exported.manifest["checkedFrozenFileHashes"]["data/model.json"] == (
        "3efcd21d7a5d7d81d88e397db6740e2b47cdf42200a072382aa6a6116c439a96"
    )
