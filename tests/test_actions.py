from __future__ import annotations

import pytest

from novel_engine.actions import ActionRequest, ActionService
from novel_engine.errors import ValidationError
from novel_engine.project import Project


def test_registry_covers_all_cli_commands(project: Project) -> None:
    service = ActionService(project.root)
    ids = {spec.id for spec in service.registry.list()}
    expected = {
        "project.init",
        "project.status",
        "project.rebuild_index",
        "chapter.plan",
        "chapter.compose",
        "chapter.draft",
        "chapter.audit",
        "chapter.deslop",
        "chapter.revise_accept",
        "chapter.revise_save",
        "chapter.commit",
        "search.query",
        "cost.report",
    }
    assert expected <= ids
    assert all(spec.input_schema for spec in service.registry.list())


def test_sensitive_action_requires_confirmation(project: Project) -> None:
    service = ActionService(project.root)
    request = ActionRequest(
        action_id="canon.update",
        args={"name": "author_intent", "content": "新的作者意图"},
    )
    first = service.execute(request)
    assert first.status.value == "needs_confirmation"
    assert first.confirmation_token
    assert (project.root / "canon" / "author_intent.md").read_text(encoding="utf-8") != "新的作者意图\n"

    request.confirmation_token = first.confirmation_token
    second = service.execute(request)
    assert second.ok
    assert second.status.value == "completed"
    assert (project.root / "canon" / "author_intent.md").read_text(encoding="utf-8") == "新的作者意图\n"


def test_confirmation_token_is_single_use(project: Project) -> None:
    service = ActionService(project.root)
    request = ActionRequest(action_id="canon.update", args={"name": "voice", "content": "新的文风"})
    first = service.execute(request)
    request.confirmation_token = first.confirmation_token
    assert service.execute(request).ok
    with pytest.raises(ValidationError):
        service.execute(request)


def test_confirmation_token_rejects_changed_args(project: Project) -> None:
    service = ActionService(project.root)
    request = ActionRequest(action_id="canon.update", args={"name": "voice", "content": "原内容"})
    first = service.execute(request)
    request.confirmation_token = first.confirmation_token
    request.args["content"] = "篡改内容"
    with pytest.raises(ValidationError):
        service.execute(request)


def test_invalid_chapter_has_chinese_error(project: Project) -> None:
    service = ActionService(project.root)
    with pytest.raises(ValidationError, match="章节号"):
        service.execute(ActionRequest(action_id="chapter.plan", args={"chapter": 0}))
