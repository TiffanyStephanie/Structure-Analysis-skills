from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import pytest

from bridge.task2_final import _final_frozen_hashes
from bridge.task3_mass_audit import load_task3_config

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results/task3/batch_a"


def read_json(name):
    return json.loads((OUT / name).read_text(encoding="utf-8"))


def read_csv(name):
    with (OUT / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def test_source_tag_and_frozen_inputs_are_exact():
    freeze = read_json("input_freeze.json")
    assert freeze["source_tag"] == "task2-final-topology"
    assert freeze["source_commit"] == "8424563ecdca38267ba3a0db3e1d44be0afe8bab"
    assert freeze["active_member_count"] == 86
    assert freeze["removed_member_ids"] == [17, 19, 22, 24, 41, 43, 46, 48]
    assert freeze["dynamic_group_count"] == 26
    assert freeze["section_vector_hash"] == "733e4c909a3325fcf84e8a71e1a42559cd0aaf49892c99273a0b95c54a66309d"


def test_all_task2_frozen_hashes_remain_unchanged():
    hashes = read_json("input_freeze.json")["frozen_file_hashes"]
    assert _final_frozen_hashes(ROOT) == hashes
    assert all(hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == value
               for path, value in hashes.items())


def test_member_mass_table_covers_86_members_once():
    rows = read_csv("member_mass.csv")
    ids = [int(row["member_id"]) for row in rows]
    assert len(ids) == len(set(ids)) == 86
    assert all(row["length_unit"] == "m" and row["area_unit"] == "m2" for row in rows)
    assert {float(row["rho_kg_m3"]) for row in rows} == {7850.0}


def test_family_counts_lengths_and_masses():
    rows = {row["element_family"]: row for row in read_csv("family_mass_summary.csv")}
    assert int(rows["FRAME3D"]["count"]) == 66
    assert int(rows["TRUSS3D"]["count"]) == 20
    assert float(rows["FRAME3D"]["length_m"]) == pytest.approx(299.8451153243025)
    assert float(rows["TRUSS3D"]["length_m"]) == pytest.approx(144.22205101855957)
    assert float(rows["FRAME3D"]["mass_kg"]) == pytest.approx(2426.1055093800096)
    assert float(rows["TRUSS3D"]["mass_kg"]) == pytest.approx(887.7604188534779)


def test_physical_member_mass_is_independently_reproduced():
    audit = read_json("batch_a_audit.json")
    assert audit["physical_member_mass_kg"] == pytest.approx(3313.8659282334884, abs=1e-9)
    assert abs(audit["mass_error_kg"]) < 1e-9


def test_existing_frame_interface_meets_consistent_mass_requirements():
    rows = [row for row in read_csv("element_mass_matrix_audit.csv")
            if row["element_family"] == "FRAME3D"]
    assert len(rows) == 66
    assert {row["matrix_dimension"] for row in rows} == {"12x12"}
    assert {row["meets_approved_batch_b_formula"] for row in rows} == {"True"}
    assert all("torsional_rotation" in row["components"] for row in rows)


def test_existing_truss_interface_is_correctly_flagged_as_lumped():
    rows = [row for row in read_csv("element_mass_matrix_audit.csv")
            if row["element_family"] == "TRUSS3D"]
    assert len(rows) == 20
    assert {row["matrix_dimension"] for row in rows} == {"6x6"}
    assert {row["matrix_type"] for row in rows} == {"lumped_translational_current_interface"}
    assert {row["meets_approved_batch_b_formula"] for row in rows} == {"False"}


def test_every_element_recovers_physical_mass_in_xyz_rigid_translation():
    for row in read_csv("element_mass_matrix_audit.csv"):
        expected = float(row["physical_mass_kg"])
        for direction in ("X", "Y", "Z"):
            assert float(row[f"rigid_{direction}_mass_kg"]) == pytest.approx(expected, abs=1e-10)
        assert float(row["rigid_mass_max_abs_error_kg"]) < 1e-10


def test_global_and_free_mass_matrices_are_audited_without_modal_solution():
    audit = read_json("global_mass_matrix_audit.json")
    assert audit["full_shape"] == [174, 174]
    assert audit["free_shape"] == audit["Kff_shape"] == [164, 164]
    assert audit["full_symmetry_relative"] <= 1e-12
    assert audit["free_symmetry_relative"] <= 1e-12
    assert audit["minimum_mass_eigenvalue"] > 0.0
    assert audit["negative_mass_direction_count"] == audit["zero_mass_dof_count"] == 0
    assert read_json("batch_a_audit.json")["modal_solution_performed"] is False


def test_full_and_free_directional_mass_are_distinguished():
    audit = read_json("global_mass_matrix_audit.json")
    physical = audit["physical_member_mass_kg"]
    assert all(value == pytest.approx(physical, abs=1e-9)
               for value in audit["full_directional_mass_kg"].values())
    assert all(0.0 < value < physical for value in audit["free_directional_mass_kg"].values())
    assert "need not equal" in audit["directional_mass_explanation"]


def test_dof_audit_and_zero_mass_list():
    rows = read_csv("dof_audit.csv")
    assert len(rows) == 174
    assert sum(row["constrained"] == "True" for row in rows) == 10
    assert read_csv("zero_mass_dofs.csv") == []


def test_batch_a_configuration_excludes_load_vectors_and_future_batches():
    config = load_task3_config(ROOT / "data/task3_modal.yaml")
    assert config["mass_assumption"] == {
        "structural_members_only": True,
        "include_deck_or_equipment": False,
        "static_load_vectors_are_mass": False,
    }
    assert config["effective_modal_mass_formula"] == "(phi^T M r)^2 / (phi^T M phi)"
    assert not (ROOT / "results/task3/frequencies.csv").exists()
