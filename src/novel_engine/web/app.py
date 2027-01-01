from __future__ import annotations

import asyncio
import json
import secrets
import threading
import webbrowser
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from ..agent import AgentService
from ..actions import ActionRequest, ActionService, OpenProjectArgs
from ..errors import NovelEngineError, ProjectError
from ..project import Project


class AgentMessage(BaseModel):
    message: str


class AgentConfirm(BaseModel):
    confirmation_token: str
    approved: bool = True


def create_app(root: Path) -> FastAPI:
    app = FastAPI(title="Noveltry", docs_url=None, redoc_url=None, openapi_url=None)
    service = ActionService(root)
    token = secrets.token_urlsafe(32)
    app.state.service = service
    app.state.token = token
    app.state.agent = None
    static_dir = Path(__file__).parent / "static"
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        host = request.headers.get("host", "").split(":")[0]
        if host not in {"127.0.0.1", "localhost", "::1"}:
            return JSONResponse(status_code=403, content={"ok": False, "error": "Noveltry 仅允许本机访问"})
        origin = request.headers.get("origin")
        if origin and urlparse(origin).netloc != request.headers.get("host"):
            return JSONResponse(status_code=403, content={"ok": False, "error": "非法来源"})
        if request.method == "POST" and request.headers.get("X-Noveltry-Token") != token:
            return JSONResponse(status_code=403, content={"ok": False, "error": "缺少或无效的本地令牌"})
        return await call_next(request)

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(static_dir / "index.html")

    @app.get("/health")
    async def health() -> dict:
        return {"ok": True, "name": "Noveltry"}

    @app.get("/api/bootstrap")
    async def bootstrap() -> dict:
        try:
            project = Project(service.root)
            status = service._engine().status()
            project_data = {"root": str(project.root), "title": project.config.title, "status": status}
        except NovelEngineError:
            project_data = None
        return {
            "ok": True,
            "name": "Noveltry",
            "csrf_token": token,
            "project": project_data,
            "offline": __import__("os").environ.get("NOVEL_FAKE") == "1",
            "actions": [spec.public_dict() for spec in service.registry.list()],
        }

    @app.get("/api/actions")
    async def actions() -> dict:
        return {"actions": [spec.public_dict() for spec in service.registry.list()]}

    @app.post("/api/actions/{action_id}")
    async def execute_action(action_id: str, request: ActionRequest) -> dict:
        request.action_id = action_id
        result = service.execute(request)
        return result.model_dump(mode="json")

    @app.post("/api/project/open")
    async def open_project(args: OpenProjectArgs) -> dict:
        result = service.execute(ActionRequest(action_id="project.open", args=args.model_dump(mode="json")))
        app.state.agent = None
        return result.model_dump(mode="json")

    def get_agent() -> AgentService:
        try:
            project = Project(service.root)
        except NovelEngineError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if app.state.agent is None or app.state.agent.project.root != project.root:
            app.state.agent = AgentService(service)
        return app.state.agent

    @app.post("/api/agent/sessions")
    async def create_agent_session() -> dict:
        return get_agent().create_session()

    @app.get("/api/agent/sessions/latest")
    async def latest_agent_session() -> dict:
        session = get_agent().latest_session()
        return {"session": session}

    @app.get("/api/agent/sessions/{session_id}")
    async def get_agent_session(session_id: str) -> dict:
        return get_agent().public_session(get_agent().get_session(session_id))

    @app.post("/api/agent/sessions/{session_id}/messages")
    async def send_agent_message(session_id: str, body: AgentMessage) -> dict:
        return get_agent().send_message(session_id, body.message)

    @app.post("/api/agent/sessions/{session_id}/confirm")
    async def confirm_agent_action(session_id: str, body: AgentConfirm) -> dict:
        return get_agent().confirm(session_id, body.confirmation_token, body.approved)

    @app.get("/api/agent/sessions/{session_id}/events")
    async def agent_events(session_id: str, after: int = 0) -> StreamingResponse:
        agent = get_agent()

        async def generate():
            last = after
            while True:
                events = agent.events_since(session_id, last)
                for event in events:
                    last = event["seq"]
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                status = agent.get_session(session_id)["status"]
                if status in {"done", "error", "awaiting_confirmation"} and not events:
                    break
                await asyncio.sleep(0.1)

        return StreamingResponse(generate(), media_type="text/event-stream")

    @app.exception_handler(NovelEngineError)
    async def engine_error(request: Request, exc: NovelEngineError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"ok": False, "error": str(exc)})

    return app


def run_gui(root: Path, host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> None:
    import uvicorn

    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(f"http://{host}:{port}")).start()
    uvicorn.run(create_app(root), host=host, port=port, log_level="info")
