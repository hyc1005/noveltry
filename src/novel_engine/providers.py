from __future__ import annotations

import json
import os
import re
import time
from typing import Protocol

import httpx

from .errors import BudgetExceeded, ProviderError, ProjectError
from .models import (
    BookConfig,
    ProviderConfig,
    ProviderResponse,
    ToolCall,
    ToolResponse,
    TokenUsage,
    UsageRecord,
)
from .usage import UsageLedger
from .storage import estimate_tokens


class Provider(Protocol):
    def complete(self, system: str, user: str, json_mode: bool) -> ProviderResponse: ...


class OpenAIProvider:
    def __init__(self, config: ProviderConfig, max_output_tokens: int):
        self.config = config
        self.max_output_tokens = max_output_tokens

    def complete(self, system: str, user: str, json_mode: bool) -> ProviderResponse:
        api_key = os.environ.get(self.config.api_key_env)
        if not api_key:
            raise ProviderError(f"缺少环境变量 {self.config.api_key_env}")
        payload: dict = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.7,
            "max_tokens": self.max_output_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            response = httpx.post(
                f"{self.config.base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json=payload,
                timeout=120.0,
            )
        except httpx.HTTPError as exc:
            raise ProviderError(f"模型请求失败：{type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise ProviderError(f"模型接口返回 HTTP {response.status_code}")
        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
            usage_data = data.get("usage", {})
            cached = usage_data.get("prompt_tokens_details", {}).get("cached_tokens", 0)
            usage = TokenUsage(
                input_tokens=int(usage_data.get("prompt_tokens", 0)),
                output_tokens=int(usage_data.get("completion_tokens", 0)),
                cached_tokens=int(cached or 0),
            )
            model = str(data.get("model", self.config.model))
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ProviderError("模型接口响应格式无效") from exc
        if not isinstance(content, str) or not content.strip():
            raise ProviderError("模型接口返回空内容")
        return ProviderResponse(content=str(content), model=model, usage=usage)

    def complete_with_tools(self, system: str, user: str, tools: list[dict]) -> ToolResponse:
        api_key = os.environ.get(self.config.api_key_env)
        if not api_key:
            raise ProviderError(f"缺少环境变量 {self.config.api_key_env}")
        payload = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.3,
            "max_tokens": self.max_output_tokens,
            "tools": tools,
            "tool_choice": "auto",
        }
        try:
            response = httpx.post(
                f"{self.config.base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json=payload,
                timeout=120.0,
            )
        except httpx.HTTPError as exc:
            raise ProviderError(f"Agent 模型请求失败：{type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise ProviderError(f"Agent 模型接口返回 HTTP {response.status_code}")
        try:
            data = response.json()
            message = data["choices"][0]["message"]
            usage_data = data.get("usage", {})
            usage = TokenUsage(
                input_tokens=int(usage_data.get("prompt_tokens", 0)),
                output_tokens=int(usage_data.get("completion_tokens", 0)),
                cached_tokens=int(usage_data.get("prompt_tokens_details", {}).get("cached_tokens", 0) or 0),
            )
            calls = []
            for item in message.get("tool_calls", []) or []:
                function = item["function"]
                calls.append(
                    ToolCall(
                        id=str(item["id"]),
                        name=str(function["name"]),
                        arguments=json.loads(function.get("arguments", "{}")),
                    )
                )
            return ToolResponse(
                content=str(message.get("content") or ""),
                tool_calls=calls,
                model=str(data.get("model", self.config.model)),
                usage=usage,
            )
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ProviderError("Agent 模型响应格式无效") from exc


class FakeProvider:
    """Deterministic offline provider used by tests and NOVEL_FAKE=1."""

    def __init__(self, config: ProviderConfig, max_output_tokens: int):
        self.config = config
        self.max_output_tokens = max_output_tokens

    @staticmethod
    def _chapter(user: str) -> int:
        try:
            payload = json.loads(user)
            if isinstance(payload, dict) and "章节号" in payload:
                return int(payload["章节号"])
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
        match = re.search(r"章节号[：:]\s*(\d+)", user)
        if not match:
            raise ProviderError("离线 Provider 无法识别章节号")
        return int(match.group(1))

    def complete(self, system: str, user: str, json_mode: bool) -> ProviderResponse:
        if "小说规划师" in system:
            chapter = self._chapter(user)
            content = json.dumps(
                {
                    "chapter": chapter,
                    "title": f"第{chapter}章 测试",
                    "goals": ["推进主线"],
                    "conflict": "人物面临选择",
                    "beats": ["开场", "冲突", "转折"],
                    "character_ids": ["c1"],
                    "location_ids": ["l1"],
                    "object_ids": ["o1"],
                    "foreshadow_ids": ["f1"],
                    "knowledge_scope": {"c1": ["只有读者知道的线索"]} if chapter == 1 else {},
                    "target_chars": 3000,
                    "forbidden": ["不要提前揭示真相"],
                    "ending_hook": "留下新的疑问",
                },
                ensure_ascii=False,
            )
        elif "证据链审计" in system:
            chapter = self._chapter(user)
            content = json.dumps(
                {
                    "chapter": chapter,
                    "findings": [
                        {
                            "severity": "advisory",
                            "category": "test",
                            "message": "离线测试审计通过",
                            "chapter_quote": "测试",
                            "canon_quote": "",
                            "source": "fake",
                            "suggestion": "",
                        }
                    ],
                },
                ensure_ascii=False,
            )
        elif "去 AI 味" in system:
            chapter = self._chapter(user)
            content = json.dumps(
                {
                    "chapter": chapter,
                    "findings": [
                        {
                            "severity": "advisory",
                            "category": "test",
                            "quote": "测试",
                            "message": "离线测试未发现明显问题",
                            "suggestion": "",
                        }
                    ],
                },
                ensure_ascii=False,
            )
        elif "状态增量" in system or "状态记账员" in system:
            chapter = self._chapter(user)
            final_hash = re.search(r"正文哈希：([0-9a-f]+)", user).group(1)
            contract_hash = re.search(r"合同哈希：([0-9a-f]+)", user).group(1)
            content = json.dumps(
                {
                    "characters": {
                        "c1": {
                            "id": "c1",
                            "name": "林舟",
                            "description": "谨慎的旅人",
                            "appearance": "灰色外套",
                            "speech_style": "简短",
                        }
                    },
                    "locations": {
                        "l1": {"id": "l1", "name": "旧车站", "description": "废弃车站"}
                    },
                    "objects": {
                        "o1": {
                            "id": "o1",
                            "name": "铜钥匙",
                            "description": "刻着数字七",
                            "owner_id": "c1",
                        }
                    },
                    "facts_add": [
                        {
                            "id": f"fact-{chapter}",
                            "subject_id": "o1",
                            "text": "铜钥匙在第%d章仍在林舟手中" % chapter,
                            "source_chapter": chapter,
                        }
                    ],
                    "knowledge_add": {"c1": [f"第{chapter}章知道钥匙刻着数字七"]},
                    "foreshadows": {
                        "f1": {
                            "id": "f1",
                            "description": "铜钥匙上的数字七",
                            "status": "planted" if chapter == 1 else "hinted",
                            "introduced_chapter": 1,
                            "hint_chapters": [chapter] if chapter > 1 else [],
                            "resolved_chapter": None,
                            "evidence": [
                                {"chapter": chapter, "quote": "铜钥匙上的数字七"}
                            ],
                        }
                    },
                    "chapter": {
                        "number": chapter,
                        "title": f"第{chapter}章 测试",
                        "summary": f"第{chapter}章测试摘要",
                        "tail_excerpt": "门后传来脚步声。",
                        "final_hash": final_hash,
                        "contract_hash": contract_hash,
                    },
                },
                ensure_ascii=False,
            )
        else:
            chapter_match = re.search(r"章节号：(\d+)", user)
            chapter = chapter_match.group(1) if chapter_match else "1"
            content = (
                f"# 第{chapter}章 测试\n\n"
                "林舟握着铜钥匙，站在旧车站的阴影里。钥匙上的数字七被磨得发亮。\n\n"
                "“你确定要进去？”他问。\n\n"
                "门后传来脚步声。"
            )
        usage = TokenUsage(input_tokens=max(1, len(user) // 2), output_tokens=max(1, len(content) // 2))
        return ProviderResponse(content=content, model=self.config.model, usage=usage)

    def complete_with_tools(self, system: str, user: str, tools: list[dict]) -> ToolResponse:
        try:
            payload = json.loads(user)
        except json.JSONDecodeError:
            payload = {"message": user}
        message = str(payload.get("message", ""))
        executed = list(payload.get("executed_actions", []))
        chapter_match = re.search(r"第?\s*(\d+)\s*章", message)
        chapter = int(chapter_match.group(1)) if chapter_match else 1
        action_id = None
        args: dict = {}
        if not executed:
            if "状态" in message or "进度" in message:
                action_id = "project.status"
            else:
                action_id = "chapter.plan"
                args = {"chapter": chapter}
        else:
            sequence = ["chapter.plan", "chapter.compose", "chapter.draft", "chapter.audit", "chapter.deslop"]
            if executed[0] == "project.status":
                action_id = None
            else:
                next_action = next((item for item in sequence if item not in executed), None)
                if next_action:
                    action_id = next_action
                    args = {"chapter": chapter}
        if action_id:
            call = ToolCall(id=f"call-{len(executed) + 1}", name=action_id, arguments=args)
            return ToolResponse(
                content="",
                tool_calls=[call],
                model=self.config.model,
                usage=TokenUsage(input_tokens=100, output_tokens=30),
            )
        content = (
            "已完成状态查询。"
            if executed and executed[0] == "project.status"
            else "本章规划、起草、审计和去味已完成。请查看动作结果，确认后再提交。"
        )
        return ToolResponse(
            content=content,
            model=self.config.model,
            usage=TokenUsage(input_tokens=100, output_tokens=40),
        )


class ModelRouter:
    def __init__(self, config: BookConfig, ledger: UsageLedger):
        self.config = config
        self.ledger = ledger

    def complete(
        self,
        route_name: str,
        system: str,
        user: str,
        *,
        stage: str,
        chapter: int | None = None,
        json_mode: bool = False,
    ) -> ProviderResponse:
        if route_name not in self.config.routes:
            raise ProjectError(f"未配置模型路由：{route_name}")
        route = self.config.routes[route_name]
        provider: Provider = (
            FakeProvider(route, self.config.max_output_tokens)
            if os.environ.get("NOVEL_FAKE") == "1"
            else OpenAIProvider(route, self.config.max_output_tokens)
        )
        last_error: Exception | None = None
        for attempt in range(self.config.max_retries + 1):
            self.ledger.ensure_budget(chapter)
            estimated_input = estimate_tokens(system + user)
            estimated_cost_cny = (
                estimated_input * route.input_price_per_million
                + self.config.max_output_tokens * route.output_price_per_million
            ) / 1_000_000 * self.config.usd_cny_rate
            if self.ledger.total_cny() + estimated_cost_cny > self.config.project_budget_cny:
                raise BudgetExceeded("按最大输出估算，本次调用将越过项目预算")
            if chapter and self.ledger.chapter_cny(chapter) + estimated_cost_cny > self.config.chapter_budget_cny:
                raise BudgetExceeded(f"按最大输出估算，本次调用将越过第 {chapter} 章预算")
            started = time.monotonic()
            try:
                response = provider.complete(system, user, json_mode)
                if json_mode:
                    try:
                        json.loads(response.content)
                    except json.JSONDecodeError as exc:
                        raise ProviderError("模型未返回有效 JSON") from exc
                cost_usd = (
                    response.usage.input_tokens * route.input_price_per_million
                    + response.usage.output_tokens * route.output_price_per_million
                ) / 1_000_000
                record = UsageRecord(
                    chapter=chapter,
                    stage=stage,
                    provider=route.name,
                    model=response.model,
                    usage=response.usage,
                    input_price_per_million=route.input_price_per_million,
                    output_price_per_million=route.output_price_per_million,
                    cost_usd=cost_usd,
                    cost_cny=cost_usd * self.config.usd_cny_rate,
                    retries=attempt,
                    latency_ms=int((time.monotonic() - started) * 1000),
                )
                self.ledger.append(record)
                return response
            except BudgetExceeded:
                raise
            except (ProviderError, ProjectError) as exc:
                last_error = exc
                if attempt >= self.config.max_retries:
                    break
        raise ProviderError(f"{stage} 调用失败：{last_error}")
