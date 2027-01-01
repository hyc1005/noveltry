from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any

from .actions import ActionRequest, ActionService
from .errors import BudgetExceeded, ProjectError
from .models import UsageRecord
from .project import Project
from .providers import FakeProvider, OpenAIProvider
from .storage import atomic_write_text, estimate_tokens
from .usage import UsageLedger


AGENT_SYSTEM = """你是 Noveltry 内置创作 Agent。你只能调用动作目录中注册的动作，不得执行 Shell、读取密钥或直接修改 state.json。
你可以连续执行只读与生成类动作，但 chapter.revise_accept、chapter.revise_save、chapter.commit、canon.update、config.update、project.init 必须等待用户确认。
默认不要自动提交章节，不要连续规划下一章。先理解用户目标，再选择最少必要动作。涉及正文、设定或预算时，用中文解释结果。"""


class AgentService:
    def __init__(self, action_service: ActionService, provider=None, max_steps: int = 8, turn_budget_cny: float = 5.0):
        self.action_service = action_service
        self.project = Project(action_service.root)
        self.max_steps = max_steps
        self.turn_budget_cny = turn_budget_cny
        self.route = self.project.config.routes.get("agent", self.project.config.routes["writer"])
        self.ledger = UsageLedger(self.project.root / "logs" / "usage.jsonl", self.project.config)
        if provider is not None:
            self.provider = provider
        elif os.environ.get("NOVEL_FAKE") == "1":
            self.provider = FakeProvider(self.route, self.project.config.max_output_tokens)
        else:
            self.provider = OpenAIProvider(self.route, self.project.config.max_output_tokens)
        self.sessions: dict[str, dict[str, Any]] = {}
        self.lock = threading.RLock()
        self.session_dir = self.project.root / "runtime" / "agent"
        self.session_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, session_id: str) -> Path:
        return self.session_dir / f"{session_id}.json"

    def _save(self, session: dict[str, Any]) -> None:
        atomic_write_text(self._path(session["id"]), json.dumps(session, ensure_ascii=False, indent=2))

    def _emit(self, session: dict[str, Any], event_type: str, payload: dict[str, Any]) -> None:
        event = {"seq": len(session["events"]) + 1, "type": event_type, "payload": payload}
        session["events"].append(event)
        session["updated_at"] = time.time()
        self._save(session)

    def create_session(self) -> dict[str, Any]:
        session_id = secrets.token_urlsafe(12)
        now = time.time()
        session = {
            "id": session_id,
            "root": str(self.project.root),
            "messages": [],
            "events": [],
            "executed_actions": [],
            "tool_results": [],
            "pending_confirmation": None,
            "current_message": "",
            "status": "idle",
            "cost_cny": 0.0,
            "created_at": now,
            "updated_at": now,
        }
        with self.lock:
            self.sessions[session_id] = session
            self._save(session)
        return self.public_session(session)

    def public_session(self, session: dict[str, Any]) -> dict[str, Any]:
        return {
            "session_id": session["id"],
            "status": session["status"],
            "messages": session["messages"],
            "events": session["events"],
            "pending_confirmation": session["pending_confirmation"],
            "cost_cny": session["cost_cny"],
        }

    def get_session(self, session_id: str) -> dict[str, Any]:
        with self.lock:
            if session_id in self.sessions:
                return self.sessions[session_id]
            path = self._path(session_id)
            if not path.exists():
                raise ProjectError("Agent 会话不存在")
            session = json.loads(path.read_text(encoding="utf-8"))
            self.sessions[session_id] = session
            return session

    def latest_session(self) -> dict[str, Any] | None:
        paths = sorted(self.session_dir.glob("*.json"), key=lambda path: path.stat().st_mtime, reverse=True)
        if not paths:
            return None
        return self.public_session(self.get_session(paths[0].stem))

    def send_message(self, session_id: str, message: str) -> dict[str, Any]:
        session = self.get_session(session_id)
        if not message.strip():
            raise ProjectError("消息不能为空")
        with self.lock:
            session["messages"].append({"role": "user", "content": message})
            session["current_message"] = message
            session["status"] = "running"
            session["pending_confirmation"] = None
            session["executed_actions"] = []
            session["tool_results"] = []
            session["cost_cny"] = 0.0
            self._save(session)
        threading.Thread(target=self._run_turn, args=(session_id,), daemon=True).start()
        return {"session_id": session_id, "status": "running"}

    def _tools(self) -> list[dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": spec.id,
                    "description": f"{spec.title}：{spec.description}",
                    "parameters": spec.input_schema,
                },
            }
            for spec in self.action_service.registry.list()
        ]

    def _record_usage(self, session: dict[str, Any], response, chapter: int | None = None) -> float:
        cost_usd = (
            response.usage.input_tokens * self.route.input_price_per_million
            + response.usage.output_tokens * self.route.output_price_per_million
        ) / 1_000_000
        cost_cny = cost_usd * self.project.config.usd_cny_rate
        record = UsageRecord(
            chapter=chapter,
            stage="agent",
            provider=self.route.name,
            model=response.model,
            usage=response.usage,
            input_price_per_million=self.route.input_price_per_million,
            output_price_per_million=self.route.output_price_per_million,
            cost_usd=cost_usd,
            cost_cny=cost_cny,
        )
        self.ledger.append(record)
        session["cost_cny"] += cost_cny
        return cost_cny

    def _run_turn(self, session_id: str) -> None:
        session = self.get_session(session_id)
        try:
            for _ in range(self.max_steps):
                if session["cost_cny"] >= self.turn_budget_cny:
                    raise BudgetExceeded("Agent 本回合预算已用尽")
                payload = {
                    "message": session["current_message"],
                    "executed_actions": session["executed_actions"],
                    "tool_results": session["tool_results"],
                }
                user = json.dumps(payload, ensure_ascii=False)
                estimated = (
                    estimate_tokens(AGENT_SYSTEM + user) * self.route.input_price_per_million
                    + self.project.config.max_output_tokens * self.route.output_price_per_million
                ) / 1_000_000 * self.project.config.usd_cny_rate
                if session["cost_cny"] + estimated > self.turn_budget_cny:
                    raise BudgetExceeded("Agent 本回合预计费用超过预算")
                response = self.provider.complete_with_tools(AGENT_SYSTEM, user, self._tools())
                chapter = None
                for action_id in session["executed_actions"]:
                    if action_id.startswith("chapter."):
                        match = re.search(r"第?\s*(\d+)\s*章", session["current_message"])
                        chapter = int(match.group(1)) if match else 1
                        break
                self._record_usage(session, response, chapter)
                if response.content:
                    self._emit(session, "agent.message.delta", {"text": response.content})
                if not response.tool_calls:
                    session["status"] = "done"
                    self._emit(session, "agent.done", {"message": "Agent 已完成"})
                    self._save(session)
                    return
                for call in response.tool_calls:
                    self._emit(session, "agent.action.proposed", {"action_id": call.name, "args": call.arguments})
                    self._emit(session, "agent.action.started", {"action_id": call.name})
                    result = self.action_service.execute(
                        ActionRequest(action_id=call.name, args=call.arguments, session_id=session_id)
                    )
                    if result.status.value == "needs_confirmation":
                        session["pending_confirmation"] = {
                            "action_id": call.name,
                            "args": call.arguments,
                            "confirmation_token": result.confirmation_token,
                            "message": result.message,
                        }
                        session["status"] = "awaiting_confirmation"
                        self._emit(
                            session,
                            "agent.confirmation.required",
                            {
                                "action_id": call.name,
                                "args": call.arguments,
                                "confirmation_token": result.confirmation_token,
                                "message": result.message,
                            },
                        )
                        self._save(session)
                        return
                    session["executed_actions"].append(call.name)
                    session["tool_results"].append(
                        {
                            "action_id": call.name,
                            "ok": result.ok,
                            "status": result.status.value,
                            "data": result.data,
                            "message": result.message,
                        }
                    )
                    self._emit(
                        session,
                        "agent.action.completed",
                        {"action_id": call.name, "ok": result.ok, "message": result.message, "data": result.data},
                    )
                    self._save(session)
            session["status"] = "done"
            self._emit(session, "agent.done", {"message": "已达到最大动作步数"})
        except Exception as exc:
            session["status"] = "error"
            self._emit(session, "agent.error", {"message": str(exc)})
            self._save(session)

    def confirm(self, session_id: str, confirmation_token: str, approved: bool = True) -> dict[str, Any]:
        session = self.get_session(session_id)
        pending = session.get("pending_confirmation")
        if not pending:
            raise ProjectError("没有待确认动作")
        if pending["confirmation_token"] != confirmation_token:
            raise ProjectError("确认令牌不匹配")
        if not approved:
            session["pending_confirmation"] = None
            session["status"] = "done"
            self._emit(session, "agent.done", {"message": "用户已取消动作"})
            self._save(session)
            return {"session_id": session_id, "status": "done"}
        result = self.action_service.execute(
            ActionRequest(
                action_id=pending["action_id"],
                args=pending["args"],
                confirmation_token=confirmation_token,
                session_id=session_id,
            )
        )
        session["executed_actions"].append(pending["action_id"])
        session["tool_results"].append(
            {
                "action_id": pending["action_id"],
                "ok": result.ok,
                "status": result.status.value,
                "data": result.data,
                "message": result.message,
            }
        )
        session["pending_confirmation"] = None
        session["status"] = "running"
        self._emit(
            session,
            "agent.action.completed",
            {"action_id": pending["action_id"], "ok": result.ok, "message": result.message, "data": result.data},
        )
        self._save(session)
        threading.Thread(target=self._run_turn, args=(session_id,), daemon=True).start()
        return {"session_id": session_id, "status": "running"}

    def events_since(self, session_id: str, after: int = 0) -> list[dict[str, Any]]:
        session = self.get_session(session_id)
        return [event for event in session["events"] if event["seq"] > after]
