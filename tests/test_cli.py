from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from novel_engine.cli import app
from novel_engine.project import Project


runner = CliRunner()


def test_cli_init_status_and_help(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NOVEL_FAKE", "1")
    root = tmp_path / "cli-book"
    result = runner.invoke(app, ["--root", str(root), "--json", "init", "--title", "CLI 测试"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["title"] == "CLI 测试"

    result = runner.invoke(app, ["--root", str(root), "--json", "status"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["committed_chapters"] == 0
    assert payload["next_chapter"] == 1


def test_cli_plan_requires_project(tmp_path: Path) -> None:
    result = runner.invoke(app, ["--root", str(tmp_path), "--json", "plan", "1"])
    assert result.exit_code == 1
    assert json.loads(result.stdout)["ok"] is False


def test_cli_rejects_invalid_chapter(project: Project) -> None:
    result = runner.invoke(app, ["--root", str(project.root), "--json", "plan", "0"])
    assert result.exit_code == 1
    assert "章节号" in result.stdout


def test_cli_cost_report(project: Project) -> None:
    result = runner.invoke(app, ["--root", str(project.root), "--json", "cost"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["calls"] == 0


def test_cli_exposes_gui_command() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "gui" in result.stdout


def test_cli_full_chapter_flow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NOVEL_FAKE", "1")
    root = tmp_path / "cli-flow"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=root, check=True)

    commands = [
        ["init", "--title", "CLI 流程"],
        ["plan", "1"],
        ["compose", "1"],
        ["draft", "1"],
        ["audit", "1"],
        ["deslop", "1"],
        ["revise", "1", "--accept"],
        ["commit", "1", "--approve"],
        ["status"],
    ]
    for command in commands:
        result = runner.invoke(app, ["--root", str(root), "--json", *command])
        assert result.exit_code == 0, f"{command}: {result.output}"
    assert (root / "chapters" / "0001.md").exists()
    assert json.loads(result.stdout)["committed_chapters"] == 1
