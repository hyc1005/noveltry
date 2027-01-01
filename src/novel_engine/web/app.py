from __future__ import annotations

import secrets
import threading
import webbrowser
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from ..actions import ActionRequest, ActionService, OpenProjectArgs
from ..errors import NovelEngineError, ProjectError
from ..project import Project


def create_app(root: Path) -> FastAPI:
    app = FastAPI(title="Noveltry", docs_url=None, redoc_url=None, openapi_url=None)
    service = ActionService(root)
    token = secrets.token_urlsafe(32)
    app.state.service = service
    app.state.token = token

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

    @app.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        return HTMLResponse(
            "<!doctype html><html lang='zh-CN'><meta charset='utf-8'>"
            "<title>Noveltry</title><body style='background:#0b1020;color:#f8fafc;font-family:sans-serif'>"
            "<h1>Noveltry</h1><p>本地 API 已启动。可视化工作台正在后续阶段接入。</p>"
            "</body></html>",
            status_code=200,
        )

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
        return result.model_dump(mode="json")

    @app.exception_handler(NovelEngineError)
    async def engine_error(request: Request, exc: NovelEngineError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"ok": False, "error": str(exc)})

    return app


def run_gui(root: Path, host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> None:
    import uvicorn

    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(f"http://{host}:{port}")).start()
    uvicorn.run(create_app(root), host=host, port=port, log_level="info")
