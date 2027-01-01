from __future__ import annotations

import secrets
import threading
import time
import tomllib
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .config import load_config
from .errors import NovelEngineError, ProjectError, ValidationError as EngineValidationError
from .index import SearchIndex
from .models import BookConfig
from .pipeline import Engine
from .project import Project
from .storage import atomic_write_text, project_lock
from .usage import UsageLedger


class ActionRisk(str, Enum):
    READ = "read"
    WRITE = "write"
    SENSITIVE = "sensitive"


class ActionStatus(str, Enum):
    COMPLETED = "completed"
    NEEDS_CONFIRMATION = "needs_confirmation"
    FAILED = "failed"


class ActionSpec(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    id: str
    title: str
    description: str
    category: str
    risk: ActionRisk
    requires_confirmation: bool = False
    input_model: type[BaseModel] = Field(exclude=True, repr=False)

    @property
    def input_schema(self) -> dict[str, Any]:
        return self.input_model.model_json_schema()

    def public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "category": self.category,
            "risk": self.risk.value,
            "requires_confirmation": self.requires_confirmation,
            "input_schema": self.input_schema,
        }


class ActionRequest(BaseModel):
    action_id: str
    args: dict[str, Any] = Field(default_factory=dict)
    confirmation_token: str | None = None
    session_id: str | None = None


class ActionResult(BaseModel):
    ok: bool
    status: ActionStatus
    action_id: str
    data: dict[str, Any] = Field(default_factory=dict)
    artifacts: list[dict[str, Any]] = Field(default_factory=list)
    message: str = ""
    cost_cny: float = 0.0
    confirmation_token: str | None = None
    preview: dict[str, Any] = Field(default_factory=dict)


class EmptyArgs(BaseModel):
    pass


class TitleArgs(BaseModel):
    title: str | None = None
    path: str | None = None


class OpenProjectArgs(BaseModel):
    path: str = Field(min_length=1)


class ChapterArgs(BaseModel):
    chapter: int = Field(ge=1)


class CanonName(str, Enum):
    AUTHOR_INTENT = "author_intent"
    CURRENT_FOCUS = "current_focus"
    VOICE = "voice"


class CanonReadArgs(BaseModel):
    name: CanonName


class CanonUpdateArgs(BaseModel):
    name: CanonName
    content: str = Field(min_length=1)


class ConfigUpdateArgs(BaseModel):
    config_text: str = Field(min_length=1)


class ArtifactName(str, Enum):
    CONTRACT = "contract"
    CONTEXT = "context"
    DRAFT = "draft"
    AUDIT = "audit"
    DESLOP = "deslop"
    FINAL = "final"


class ReadArtifactArgs(BaseModel):
    chapter: int = Field(ge=1)
    artifact: ArtifactName


class ReviseSaveArgs(BaseModel):
    chapter: int = Field(ge=1)
    content: str = Field(min_length=1)


class SearchArgs(BaseModel):
    query: str = Field(min_length=1)
    limit: int = Field(default=20, ge=1, le=100)


class CostArgs(BaseModel):
    chapter: int | None = Field(default=None, ge=1)


Handler = Callable[["ActionService", BaseModel], dict[str, Any]]


class ConfirmationStore:
    def __init__(self) -> None:
        self._items: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def issue(self, action_id: str, args: dict[str, Any], session_id: str | None = None) -> str:
        token = secrets.token_urlsafe(24)
        with self._lock:
            self._items[token] = {
                "action_id": action_id,
                "args": args,
                "session_id": session_id,
                "expires_at": time.time() + 120,
            }
        return token

    def consume(self, token: str, action_id: str, args: dict[str, Any], session_id: str | None = None) -> bool:
        with self._lock:
            item = self._items.get(token)
            if not item:
                return False
            if item["expires_at"] < time.time():
                self._items.pop(token, None)
                return False
            if item["action_id"] != action_id or item["args"] != args or item["session_id"] != session_id:
                return False
            self._items.pop(token, None)
            return True


class ActionRegistry:
    def __init__(self) -> None:
        self._specs: dict[str, ActionSpec] = {}
        self._handlers: dict[str, Handler] = {}

    def register(
        self,
        action_id: str,
        title: str,
        description: str,
        category: str,
        risk: ActionRisk,
        input_model: type[BaseModel],
        handler: Handler,
        requires_confirmation: bool = False,
    ) -> None:
        if action_id in self._specs:
            raise ProjectError(f"动作重复注册：{action_id}")
        self._specs[action_id] = ActionSpec(
            id=action_id,
            title=title,
            description=description,
            category=category,
            risk=risk,
            input_model=input_model,
            requires_confirmation=requires_confirmation,
        )
        self._handlers[action_id] = handler

    def get(self, action_id: str) -> ActionSpec:
        if action_id not in self._specs:
            raise EngineValidationError(f"未知动作：{action_id}")
        return self._specs[action_id]

    def handler(self, action_id: str) -> Handler:
        self.get(action_id)
        return self._handlers[action_id]

    def list(self) -> list[ActionSpec]:
        return [self._specs[key] for key in sorted(self._specs)]


class ActionService:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.confirmations = ConfirmationStore()
        self.registry = ActionRegistry()
        self._register()

    def _register(self) -> None:
        r = self.registry
        r.register("project.init", "初始化小说", "创建 book.toml、canon、state 和运行目录", "项目", ActionRisk.SENSITIVE, TitleArgs, self._init, True)
        r.register("project.open", "打开小说", "打开包含 book.toml 的本地项目", "项目", ActionRisk.READ, OpenProjectArgs, self._open)
        r.register("project.status", "项目状态", "查看章节、角色、伏笔和预算摘要", "项目", ActionRisk.READ, EmptyArgs, self._status)
        r.register("project.list_chapters", "章节列表", "列出已提交章节与摘要", "项目", ActionRisk.READ, EmptyArgs, self._list_chapters)
        r.register("project.read_state", "故事账本", "只读查看权威 state.json", "项目", ActionRisk.READ, EmptyArgs, self._read_state)
        r.register("project.rebuild_index", "重建检索索引", "从正式章节和派生视图重建 SQLite FTS5", "项目", ActionRisk.WRITE, EmptyArgs, self._rebuild_index)
        r.register("canon.read", "读取创作边界", "读取作者意图、当前焦点或文风范例", "设定", ActionRisk.READ, CanonReadArgs, self._canon_read)
        r.register("canon.update", "保存创作边界", "保存作者意图、当前焦点或文风范例", "设定", ActionRisk.WRITE, CanonUpdateArgs, self._canon_update, True)
        r.register("config.read", "读取模型配置", "返回脱敏配置与环境变量状态", "设置", ActionRisk.READ, EmptyArgs, self._config_read)
        r.register("config.update", "保存模型配置", "校验并保存 book.toml", "设置", ActionRisk.SENSITIVE, ConfigUpdateArgs, self._config_update, True)
        r.register("chapter.plan", "规划章节", "生成下一章结构化合同", "章节", ActionRisk.WRITE, ChapterArgs, self._plan)
        r.register("chapter.compose", "组装上下文", "按知情边界组装最小写作上下文", "章节", ActionRisk.READ, ChapterArgs, self._compose)
        r.register("chapter.draft", "起草章节", "调用写作模型生成隔离初稿", "章节", ActionRisk.WRITE, ChapterArgs, self._draft)
        r.register("chapter.audit", "证据链审计", "检查正文与既有设定的冲突", "章节", ActionRisk.WRITE, ChapterArgs, self._audit)
        r.register("chapter.deslop", "去 AI 味", "运行机械规则与语义审校", "章节", ActionRisk.WRITE, ChapterArgs, self._deslop)
        r.register("chapter.read_artifact", "读取章节产物", "读取合同、上下文、初稿、审计、去味或最终稿", "章节", ActionRisk.READ, ReadArtifactArgs, self._read_artifact)
        r.register("chapter.revise_accept", "接受初稿", "明确接受初稿作为最终稿", "章节", ActionRisk.SENSITIVE, ChapterArgs, self._revise_accept, True)
        r.register("chapter.revise_save", "保存修订稿", "保存作者修订内容为最终稿", "章节", ActionRisk.WRITE, ReviseSaveArgs, self._revise_save, True)
        r.register("chapter.commit", "提交章节", "校验并原子提交正文、状态、视图和索引", "章节", ActionRisk.SENSITIVE, ChapterArgs, self._commit, True)
        r.register("search.query", "检索旧文", "按关键词检索正式章节与派生视图", "检索", ActionRisk.READ, SearchArgs, self._search)
        r.register("cost.report", "费用报告", "查看项目或单章 token 与费用", "费用", ActionRisk.READ, CostArgs, self._cost)
        r.register("action.list", "动作目录", "列出 GUI 与 Agent 可用的全部动作", "系统", ActionRisk.READ, EmptyArgs, self._actions)

    def _project(self) -> Project:
        return Project(self.root)

    def _engine(self) -> Engine:
        return Engine(self._project())

    def execute(self, request: ActionRequest, explicit_confirmation: bool = False) -> ActionResult:
        spec = self.registry.get(request.action_id)
        if "chapter" in request.args and isinstance(request.args["chapter"], int) and request.args["chapter"] < 1:
            raise EngineValidationError("章节号必须大于 0")
        try:
            args = spec.input_model.model_validate(request.args)
        except ValidationError as exc:
            raise EngineValidationError(f"动作参数无效：{exc}") from exc
        normalized_args = args.model_dump(mode="json")
        if spec.requires_confirmation and not explicit_confirmation:
            if not request.confirmation_token:
                token = self.confirmations.issue(spec.id, normalized_args, request.session_id)
                return ActionResult(
                    ok=True,
                    status=ActionStatus.NEEDS_CONFIRMATION,
                    action_id=spec.id,
                    message=f"请确认执行：{spec.title}",
                    confirmation_token=token,
                    preview={"action": spec.title, "args": normalized_args},
                )
            if not self.confirmations.consume(request.confirmation_token, spec.id, normalized_args, request.session_id):
                raise EngineValidationError("确认令牌无效、已过期或参数不匹配")
        try:
            data = self.registry.handler(spec.id)(self, args)
        except Exception as exc:
            return ActionResult(
                ok=False,
                status=ActionStatus.FAILED,
                action_id=spec.id,
                message=str(exc) if isinstance(exc, NovelEngineError) else f"动作执行失败：{exc}",
            )
        return ActionResult(
            ok=True,
            status=ActionStatus.COMPLETED,
            action_id=spec.id,
            data=data,
            message=str(data.get("message", "")) if isinstance(data, dict) else "",
            cost_cny=float(data.get("cost_cny", 0.0)) if isinstance(data, dict) else 0.0,
            artifacts=list(data.get("artifacts", [])) if isinstance(data, dict) else [],
        )

    def _init(self, service: "ActionService", args: TitleArgs) -> dict[str, Any]:
        root = Path(args.path).expanduser() if args.path else service.root
        if not root.is_absolute():
            root = service.root / root
        project = Project.init(root, args.title)
        service.root = project.root
        return {"ok": True, "stage": "init", "root": str(project.root), "title": project.config.title}

    def _open(self, service: "ActionService", args: OpenProjectArgs) -> dict[str, Any]:
        path = Path(args.path).expanduser()
        if not path.is_absolute():
            path = service.root / path
        path = path.resolve()
        project = Project(path)
        service.root = project.root
        return {"ok": True, "root": str(project.root), "title": project.config.title}

    def _status(self, service: "ActionService", args: EmptyArgs) -> dict[str, Any]:
        return service._engine().status()

    def _list_chapters(self, service: "ActionService", args: EmptyArgs) -> dict[str, Any]:
        state = service._project().state
        return {"chapters": [chapter.model_dump(mode="json") for _, chapter in sorted(state.chapters.items())]}

    def _read_state(self, service: "ActionService", args: EmptyArgs) -> dict[str, Any]:
        return {"state": service._project().state.model_dump(mode="json")}

    def _rebuild_index(self, service: "ActionService", args: EmptyArgs) -> dict[str, Any]:
        project = service._project()
        with project_lock(project.root):
            return service._engine().rebuild_index()

    def _canon_path(self, project: Project, name: CanonName) -> Path:
        return project.root / "canon" / f"{name.value}.md"

    def _canon_read(self, service: "ActionService", args: CanonReadArgs) -> dict[str, Any]:
        path = self._canon_path(service._project(), args.name)
        return {"name": args.name.value, "content": path.read_text(encoding="utf-8")}

    def _canon_update(self, service: "ActionService", args: CanonUpdateArgs) -> dict[str, Any]:
        project = service._project()
        path = self._canon_path(project, args.name)
        with project_lock(project.root):
            atomic_write_text(path, args.content.rstrip() + "\n")
        return {"name": args.name.value, "path": str(path)}

    def _config_read(self, service: "ActionService", args: EmptyArgs) -> dict[str, Any]:
        import os

        project = service._project()
        routes = {}
        for name, route in project.config.routes.items():
            routes[name] = route.model_dump(mode="json")
            routes[name]["key_set"] = bool(os.environ.get(route.api_key_env))
        return {
            "config_text": project.config_path.read_text(encoding="utf-8"),
            "title": project.config.title,
            "target_chars": project.config.target_chars,
            "max_context_tokens": project.config.max_context_tokens,
            "project_budget_cny": project.config.project_budget_cny,
            "chapter_budget_cny": project.config.chapter_budget_cny,
            "usd_cny_rate": project.config.usd_cny_rate,
            "routes": routes,
        }

    def _config_update(self, service: "ActionService", args: ConfigUpdateArgs) -> dict[str, Any]:
        try:
            raw = tomllib.loads(args.config_text)
            BookConfig.model_validate(raw)
        except Exception as exc:
            raise EngineValidationError(f"配置无效：{exc}") from exc
        project = service._project()
        with project_lock(project.root):
            atomic_write_text(project.config_path, args.config_text.rstrip() + "\n")
        return {"path": str(project.config_path)}

    def _plan(self, service: "ActionService", args: ChapterArgs) -> dict[str, Any]:
        project = service._project()
        with project_lock(project.root):
            result = service._engine().plan(args.chapter)
        return {"contract": result.model_dump(mode="json")}

    def _compose(self, service: "ActionService", args: ChapterArgs) -> dict[str, Any]:
        project = service._project()
        with project_lock(project.root):
            result = service._engine().compose(args.chapter)
        return {"context": result.model_dump(mode="json")}

    def _draft(self, service: "ActionService", args: ChapterArgs) -> dict[str, Any]:
        project = service._project()
        with project_lock(project.root):
            result = service._engine().draft(args.chapter)
        return {"chapter": chapter_number(args), "chars": len(result.content), "model": result.model}

    def _audit(self, service: "ActionService", args: ChapterArgs) -> dict[str, Any]:
        project = service._project()
        with project_lock(project.root):
            result = service._engine().audit(args.chapter)
        return {"audit": result.model_dump(mode="json")}

    def _deslop(self, service: "ActionService", args: ChapterArgs) -> dict[str, Any]:
        project = service._project()
        with project_lock(project.root):
            result = service._engine().deslop(args.chapter)
        return {"deslop": result.model_dump(mode="json")}

    def _read_artifact(self, service: "ActionService", args: ReadArtifactArgs) -> dict[str, Any]:
        project = service._project()
        if args.artifact == ArtifactName.FINAL:
            path = project.final_path(args.chapter)
        else:
            path = project.stage_path(args.chapter, args.artifact.value)
        if not path.exists():
            raise ProjectError(f"产物不存在：{path}")
        content = path.read_text(encoding="utf-8")
        return {"chapter": args.chapter, "artifact": args.artifact.value, "content": content, "path": str(path)}

    def _revise_accept(self, service: "ActionService", args: ChapterArgs) -> dict[str, Any]:
        project = service._project()
        with project_lock(project.root):
            path = service._engine().revise(args.chapter, accept=True)
        return {"chapter": args.chapter, "final": str(path)}

    def _revise_save(self, service: "ActionService", args: ReviseSaveArgs) -> dict[str, Any]:
        project = service._project()
        with project_lock(project.root):
            path = service._engine().revise_content(args.chapter, args.content)
        return {"chapter": args.chapter, "final": str(path)}

    def _commit(self, service: "ActionService", args: ChapterArgs) -> dict[str, Any]:
        project = service._project()
        with project_lock(project.root):
            result = service._engine().commit(args.chapter, True)
        return result

    def _search(self, service: "ActionService", args: SearchArgs) -> dict[str, Any]:
        project = service._project()
        with project_lock(project.root):
            results = SearchIndex(project).search(args.query, args.limit)
        return {"query": args.query, "results": [item.model_dump(mode="json") for item in results]}

    def _cost(self, service: "ActionService", args: CostArgs) -> dict[str, Any]:
        project = service._project()
        with project_lock(project.root):
            return UsageLedger(project.root / "logs" / "usage.jsonl", project.config).report(args.chapter)

    def _actions(self, service: "ActionService", args: EmptyArgs) -> dict[str, Any]:
        return {"actions": [spec.public_dict() for spec in service.registry.list()]}


def chapter_number(args: ChapterArgs) -> int:
    return args.chapter
