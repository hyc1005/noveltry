from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError as PydanticValidationError

from novel_engine.context import build_context, render_context, validate_contract
from novel_engine.deslop import mechanical_findings
from novel_engine.errors import ProjectError, ValidationError
from novel_engine.models import (
    ChapterContract,
    ChapterRecord,
    Character,
    Foreshadow,
    ForeshadowStatus,
    StoryState,
)
from novel_engine.project import Project
from novel_engine.state import apply_delta
from novel_engine.storage import write_json


def contract(chapter: int = 1, **overrides) -> ChapterContract:
    payload = {
        "chapter": chapter,
        "title": "测试章",
        "goals": ["推进"],
        "conflict": "冲突",
        "beats": ["开场"],
        "character_ids": ["c1"],
        "knowledge_scope": {"c1": ["公开事实"]},
    }
    payload.update(overrides)
    return ChapterContract.model_validate(payload)


def test_init_and_title_roundtrip(tmp_path: Path) -> None:
    title = '含"引号"和\\反斜线\n以及换行'
    project = Project.init(tmp_path / "book", title)
    assert project.config.title == title
    assert project.state.title == title
    assert (project.root / "canon" / "voice.md").exists()


def test_invalid_chapter_paths(project: Project) -> None:
    with pytest.raises(ProjectError):
        project.chapter_path(0)
    with pytest.raises(ProjectError):
        project.runtime_dir(-1)


def test_context_masks_character_knowledge(project: Project) -> None:
    state = StoryState(
        title="测试",
        characters={"c1": Character(id="c1", name="林舟", description="旅人")},
        knowledge={"c1": ["公开事实", "只有作者知道的秘密"]},
    )
    project.save_state(state)
    chapter_contract = contract()
    validate_contract(project, chapter_contract, state)
    context = build_context(project, chapter_contract)
    rendered = render_context(context)
    assert "公开事实" in rendered
    assert "只有作者知道的秘密" not in rendered
    assert context.knowledge_scope == {"c1": ["公开事实"]}


def test_contract_rejects_unknown_knowledge(project: Project) -> None:
    state = StoryState(
        title="测试",
        characters={"c1": Character(id="c1", name="林舟")},
        knowledge={"c1": ["公开事实"]},
    )
    project.save_state(state)
    with pytest.raises(ValidationError):
        validate_contract(project, contract(knowledge_scope={"c1": ["未知事实"]}), state)


def test_contract_rejects_new_ids_after_first_chapter(project: Project) -> None:
    state = StoryState(
        title="测试",
        chapters={
            1: ChapterRecord(
                number=1,
                title="已提交",
                final_hash="a",
                contract_hash="b",
            )
        },
    )
    with pytest.raises(ValidationError):
        validate_contract(project, contract(chapter=2, character_ids=["new"]), state)


def test_foreshadow_same_status_merges_evidence() -> None:
    state = StoryState(title="测试")
    first = {
        "chapter": ChapterRecord(number=1, title="一", final_hash="a", contract_hash="b"),
        "foreshadows": {
            "f1": Foreshadow(
                id="f1",
                description="钥匙",
                status=ForeshadowStatus.PLANTED,
                introduced_chapter=1,
                evidence=[{"chapter": 1, "quote": "钥匙出现"}],
            )
        },
    }
    from novel_engine.models import StateDelta

    state = apply_delta(state, StateDelta.model_validate(first))
    second = StateDelta.model_validate(
        {
            "chapter": ChapterRecord(number=2, title="二", final_hash="c", contract_hash="d"),
            "foreshadows": {
                "f1": {
                    "id": "f1",
                    "description": "钥匙",
                    "status": "hinted",
                    "introduced_chapter": 1,
                    "hint_chapters": [2],
                    "evidence": [{"chapter": 2, "quote": "钥匙发光"}],
                }
            },
        }
    )
    state = apply_delta(state, second)
    third = StateDelta.model_validate(
        {
            "chapter": ChapterRecord(number=3, title="三", final_hash="e", contract_hash="f"),
            "foreshadows": {
                "f1": {
                    "id": "f1",
                    "description": "钥匙",
                    "status": "hinted",
                    "introduced_chapter": 1,
                    "hint_chapters": [3],
                    "evidence": [{"chapter": 3, "quote": "钥匙发热"}],
                }
            },
        }
    )
    state = apply_delta(state, third)
    assert state.foreshadows["f1"].hint_chapters == [2, 3]
    assert len(state.foreshadows["f1"].evidence) == 3


def test_foreshadow_rejects_illegal_transition() -> None:
    from novel_engine.models import StateDelta

    state = StoryState(
        title="测试",
        foreshadows={
            "f1": Foreshadow(id="f1", description="伏笔", status=ForeshadowStatus.PLANNED)
        },
    )
    delta = StateDelta.model_validate(
        {
            "chapter": ChapterRecord(number=1, title="一", final_hash="a", contract_hash="b"),
            "foreshadows": {
                "f1": {
                    "id": "f1",
                    "description": "伏笔",
                    "status": "resolved",
                    "introduced_chapter": 1,
                    "resolved_chapter": 1,
                }
            },
        }
    )
    with pytest.raises(ValidationError):
        apply_delta(state, delta)


def test_deslop_rules_and_whitelist(project: Project) -> None:
    text = "与此同时，他想：与其说等待，不如说妥协。眸色一暗。**重点**。"
    findings = mechanical_findings(project, 1, text)
    categories = {item.category for item in findings}
    assert "cliched_transition" in categories
    assert "dialectic" in categories
    assert "romance_cliche" in categories
    assert "markdown_bold" in categories
    (project.root / ".deslop-whitelist").write_text("与此同时\n眸色一暗\n", encoding="utf-8")
    findings = mechanical_findings(project, 1, text)
    categories = {item.category for item in findings}
    assert "cliched_transition" not in categories
    assert "romance_cliche" not in categories


def test_state_json_roundtrip(project: Project) -> None:
    state = StoryState(title="测试")
    project.save_state(state)
    assert project.state == state
