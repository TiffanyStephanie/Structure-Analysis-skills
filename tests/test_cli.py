from __future__ import annotations

from pathlib import Path

from bridge.cli import main


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def assert_model_summary(output: str) -> None:
    assert "nodes: 29" in output
    assert "elements: 97" in output
    assert "units: SI (m, N, kg, Pa)" in output


def test_cli_uses_project_data_from_project_root(monkeypatch, capsys) -> None:
    monkeypatch.chdir(PROJECT_ROOT)
    exit_code = main([])
    assert exit_code == 0
    assert_model_summary(capsys.readouterr().out)


def test_cli_defaults_do_not_depend_on_current_directory(monkeypatch, tmp_path, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    exit_code = main([])
    assert exit_code == 0
    assert_model_summary(capsys.readouterr().out)


def test_cli_accepts_explicit_paths_outside_project(monkeypatch, tmp_path, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    exit_code = main(
        [
            "--model",
            str(PROJECT_ROOT / "data" / "model.json"),
            "--config",
            str(PROJECT_ROOT / "data" / "analysis_config.yaml"),
        ]
    )
    assert exit_code == 0
    assert_model_summary(capsys.readouterr().out)


def test_cli_reports_missing_explicit_path(capsys, tmp_path) -> None:
    missing_model = tmp_path / "missing-model.json"
    exit_code = main(
        [
            "--model",
            str(missing_model),
            "--config",
            str(PROJECT_ROOT / "data" / "analysis_config.yaml"),
        ]
    )
    captured = capsys.readouterr()
    assert exit_code != 0
    assert captured.out == ""
    assert "Configuration check failed" in captured.err
    assert "--model file not found" in captured.err
    assert str(missing_model) in captured.err
