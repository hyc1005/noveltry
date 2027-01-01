from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from novel_engine.project import Project


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Project:
    root = tmp_path / "novel"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=root, check=True)
    monkeypatch.setenv("NOVEL_FAKE", "1")
    return Project.init(root, "测试小说")


@pytest.fixture
def engine(project: Project):
    from novel_engine.pipeline import Engine

    return Engine(project)


def prepare_chapter(engine, chapter: int) -> None:
    engine.plan(chapter)
    engine.compose(chapter)
    engine.draft(chapter)
    engine.audit(chapter)
    engine.deslop(chapter)
    engine.revise(chapter, accept=True)
