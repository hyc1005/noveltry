from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from conftest import prepare_chapter
from novel_engine.errors import BudgetExceeded, GitError, ProjectError, ValidationError
from novel_engine.gitops import GitOps
from novel_engine.index import SearchIndex
from novel_engine.models import AuditReport, ForeshadowStatus, Severity, UsageRecord, TokenUsage
from novel_engine.pipeline import Engine
from novel_engine.project import Project
from novel_engine.providers import FakeProvider, ModelRouter, ProviderResponse
from novel_engine.storage import read_json, write_json


def test_single_chapter_commit_and_search(project: Project, engine: Engine) -> None:
    prepare_chapter(engine, 1)
    result = engine.commit(1, True)
    assert result["chapter"] == 1
    assert project.state.chapters[1].title == "第1章 测试"
    assert project.chapter_path(1).exists()
    assert SearchIndex(project).search("铜钥匙")
    assert engine.status()["committed_chapters"] == 1


def test_commit_requires_explicit_approval(project: Project, engine: Engine) -> None:
    prepare_chapter(engine, 1)
    with pytest.raises(ProjectError):
        engine.commit(1, False)
    assert not project.chapter_path(1).exists()
    assert not project.state.chapters


def test_blocking_audit_prevents_commit(project: Project, engine: Engine) -> None:
    prepare_chapter(engine, 1)
    path = project.stage_path(1, "audit")
    report = read_json(path, AuditReport)
    report.findings[0].severity = Severity.BLOCKING
    report.findings[0].chapter_quote = "钥匙在手中"
    report.findings[0].canon_quote = "钥匙已丢失"
    report.findings[0].source = "state/state.json"
    write_json(path, report)
    with pytest.raises(ValidationError):
        engine.commit(1, True)
    assert not project.chapter_path(1).exists()
    assert not project.state.chapters


def test_commit_rolls_back_when_git_fails(project: Project, engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    prepare_chapter(engine, 1)
    before = project.state

    def fail_commit(self, paths, message):
        raise GitError("simulated failure")

    monkeypatch.setattr(GitOps, "commit", fail_commit)
    with pytest.raises(GitError):
        engine.commit(1, True)
    assert project.state == before
    assert not project.chapter_path(1).exists()
    assert not (project.root / "state" / "views" / "timeline.md").exists()


def test_duplicate_commit_is_rejected(project: Project, engine: Engine) -> None:
    prepare_chapter(engine, 1)
    engine.commit(1, True)
    before = project.chapter_path(1).read_bytes()
    with pytest.raises(Exception):
        engine.commit(1, True)
    assert project.chapter_path(1).read_bytes() == before
    assert len(project.state.chapters) == 1


def test_index_rebuild_is_deterministic(project: Project, engine: Engine) -> None:
    prepare_chapter(engine, 1)
    engine.commit(1, True)
    first = SearchIndex(project).search("铜钥匙")
    assert first
    (project.root / "index" / "story.sqlite").unlink()
    rebuilt = engine.rebuild_index()
    assert rebuilt["documents"] >= 4
    second = SearchIndex(project).search("铜钥匙")
    assert [item.text for item in second] == [item.text for item in first]


def test_budget_stops_new_calls(project: Project, engine: Engine) -> None:
    record = UsageRecord(
        chapter=1,
        stage="test",
        provider="fake",
        model="fake",
        usage=TokenUsage(input_tokens=1, output_tokens=1),
        input_price_per_million=0,
        output_price_per_million=0,
        cost_usd=100 / project.config.usd_cny_rate,
        cost_cny=100,
    )
    engine.ledger.append(record)
    with pytest.raises(BudgetExceeded):
        engine.ledger.ensure_budget(1)
    with pytest.raises(BudgetExceeded):
        engine.plan(1)


def test_invalid_json_is_retried(project: Project, engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    original = FakeProvider.complete
    calls = {"count": 0}

    def flaky(self, system: str, user: str, json_mode: bool):
        calls["count"] += 1
        if calls["count"] == 1:
            return ProviderResponse(content="not-json", model="fake", usage=TokenUsage())
        return original(self, system, user, json_mode)

    monkeypatch.setattr(FakeProvider, "complete", flaky)
    response = engine.router.complete(
        "writer",
        "小说规划师",
        json.dumps({"章节号": 1}, ensure_ascii=False),
        stage="plan",
        chapter=1,
        json_mode=True,
    )
    assert json.loads(response.content)["chapter"] == 1
    assert calls["count"] == 2
    assert engine.ledger.records()[-1].retries == 1


def test_ten_chapter_offline_acceptance(project: Project, engine: Engine) -> None:
    for chapter in range(1, 11):
        prepare_chapter(engine, chapter)
        engine.commit(chapter, True)
    state = project.state
    assert len(state.chapters) == 10
    assert len(state.facts) == 10
    assert state.foreshadows["f1"].status == ForeshadowStatus.HINTED
    assert state.foreshadows["f1"].hint_chapters == list(range(2, 11))
    assert engine.ledger.total_cny() < project.config.project_budget_cny
    assert SearchIndex(project).search("铜钥匙", limit=100)


def test_commit_preserves_unrelated_staged_file(project: Project, engine: Engine) -> None:
    unrelated = project.root / "unrelated.txt"
    unrelated.write_text("keep me staged", encoding="utf-8")
    subprocess.run(["git", "add", "--", "unrelated.txt"], cwd=project.root, check=True)
    prepare_chapter(engine, 1)
    engine.commit(1, True)
    staged = subprocess.run(
        ["git", "diff", "--cached", "--name-only"],
        cwd=project.root,
        text=True,
        capture_output=True,
        check=True,
    ).stdout.splitlines()
    assert staged == ["unrelated.txt"]
