from __future__ import annotations

import time

from novel_engine.actions import ActionService
from novel_engine.agent import AgentService
from novel_engine.models import ToolCall, ToolResponse, TokenUsage
from novel_engine.providers import FakeProvider
from novel_engine.project import Project


class ScriptedProvider:
    def __init__(self, responses: list[ToolResponse]):
        self.responses = list(responses)

    def complete_with_tools(self, system: str, user: str, tools: list[dict]) -> ToolResponse:
        if not self.responses:
            return ToolResponse(content="完成", model="scripted", usage=TokenUsage())
        return self.responses.pop(0)


def wait_for_status(service: AgentService, session_id: str, expected: str, timeout: float = 10.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        session = service.get_session(session_id)
        if session["status"] == expected:
            return session
        time.sleep(0.02)
    raise AssertionError(f"session status did not become {expected}: {service.get_session(session_id)['status']}")


def test_agent_status_query(project: Project) -> None:
    provider = ScriptedProvider(
        [
            ToolResponse(
                tool_calls=[ToolCall(id="1", name="project.status", arguments={})],
                model="scripted",
                usage=TokenUsage(input_tokens=10, output_tokens=5),
            ),
            ToolResponse(content="项目当前 0 章。", model="scripted", usage=TokenUsage()),
        ]
    )
    service = AgentService(ActionService(project.root), provider=provider)
    session = service.create_session()
    service.send_message(session["session_id"], "查看项目状态")
    result = wait_for_status(service, session["session_id"], "done")
    assert result["executed_actions"] == ["project.status"]
    assert any(event["type"] == "agent.message.delta" for event in result["events"])


def test_agent_runs_five_step_chapter_chain(project: Project) -> None:
    provider = FakeProvider(project.config.routes["writer"], project.config.max_output_tokens)
    service = AgentService(ActionService(project.root), provider=provider)
    session = service.create_session()
    service.send_message(session["session_id"], "帮我生成第1章并给出审计结果，不要提交")
    result = wait_for_status(service, session["session_id"], "done")
    assert result["executed_actions"] == [
        "chapter.plan",
        "chapter.compose",
        "chapter.draft",
        "chapter.audit",
        "chapter.deslop",
    ]
    assert (project.root / "runtime" / "0001" / "draft.md").exists()
    assert (project.root / "runtime" / "0001" / "draft.md").read_text(encoding="utf-8").startswith("# 第1章")
    assert not (project.root / "chapters" / "0001.md").exists()


def test_agent_sensitive_action_waits_for_confirmation(project: Project) -> None:
    provider = ScriptedProvider(
        [
            ToolResponse(
                tool_calls=[
                    ToolCall(
                        id="1",
                        name="canon.update",
                        arguments={"name": "author_intent", "content": "Agent 作者意图"},
                    )
                ],
                model="scripted",
                usage=TokenUsage(input_tokens=10, output_tokens=5),
            ),
            ToolResponse(content="设定已保存。", model="scripted", usage=TokenUsage()),
        ]
    )
    service = AgentService(ActionService(project.root), provider=provider)
    session = service.create_session()
    service.send_message(session["session_id"], "把作者意图改成 Agent 作者意图")
    pending = wait_for_status(service, session["session_id"], "awaiting_confirmation")
    token = pending["pending_confirmation"]["confirmation_token"]
    assert (project.root / "canon" / "author_intent.md").read_text(encoding="utf-8") != "Agent 作者意图\n"
    service.confirm(session["session_id"], token, True)
    done = wait_for_status(service, session["session_id"], "done")
    assert done["executed_actions"] == ["canon.update"]
    assert (project.root / "canon" / "author_intent.md").read_text(encoding="utf-8") == "Agent 作者意图\n"


def test_agent_max_steps(project: Project) -> None:
    provider = ScriptedProvider(
        [
            ToolResponse(
                tool_calls=[ToolCall(id=str(index), name="project.status", arguments={})],
                model="scripted",
                usage=TokenUsage(),
            )
            for index in range(5)
        ]
    )
    service = AgentService(ActionService(project.root), provider=provider, max_steps=2)
    session = service.create_session()
    service.send_message(session["session_id"], "反复查看状态")
    result = wait_for_status(service, session["session_id"], "done")
    assert len(result["executed_actions"]) == 2


def test_agent_turn_budget_stops_calls(project: Project) -> None:
    provider = ScriptedProvider([])
    service = AgentService(ActionService(project.root), provider=provider, turn_budget_cny=0.000001)
    session = service.create_session()
    service.send_message(session["session_id"], "查看状态")
    result = wait_for_status(service, session["session_id"], "error")
    assert any(event["type"] == "agent.error" for event in result["events"])
