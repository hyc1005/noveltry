from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Callable

import typer

from .actions import ActionRequest, ActionService
from .errors import NovelEngineError


app = typer.Typer(help="Noveltry 本地优先中文小说创作引擎", no_args_is_help=True)


def _emit(ctx: typer.Context, payload: dict) -> None:
    if ctx.obj.get("json"):
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        title = payload.get("title") or payload.get("stage") or "结果"
        typer.echo(f"{title}：{json.dumps(payload, ensure_ascii=False)}")


def _run(ctx: typer.Context, action: Callable[[], dict]) -> None:
    try:
        _emit(ctx, action())
    except NovelEngineError as exc:
        if ctx.obj.get("json"):
            typer.echo(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        else:
            typer.echo(f"错误：{exc}", err=True)
        raise typer.Exit(1) from exc


def _execute(ctx: typer.Context, action_id: str, args: dict, explicit_confirmation: bool = False) -> dict:
    service = ActionService(ctx.obj["root"])
    result = service.execute(
        ActionRequest(action_id=action_id, args=args),
        explicit_confirmation=explicit_confirmation,
    )
    if not result.ok:
        raise NovelEngineError(result.message)
    if result.status.value == "needs_confirmation":
        raise NovelEngineError("该动作需要确认")
    return result.data


@app.callback()
def main(
    ctx: typer.Context,
    root: Annotated[Path, typer.Option("--root", help="小说项目根目录")] = Path("."),
    json_output: Annotated[bool, typer.Option("--json", help="输出结构化 JSON")] = False,
) -> None:
    ctx.obj = {"root": root.resolve(), "json": json_output}


@app.command("init")
def init_command(
    ctx: typer.Context,
    title: Annotated[str | None, typer.Option("--title")] = None,
) -> None:
    def action() -> dict:
        return _execute(ctx, "project.init", {"title": title}, True)

    _run(ctx, action)


@app.command("plan")
def plan_command(ctx: typer.Context, chapter: Annotated[int, typer.Argument()]) -> None:
    def action() -> dict:
        return _execute(ctx, "chapter.plan", {"chapter": chapter})["contract"]

    _run(ctx, action)


@app.command("compose")
def compose_command(ctx: typer.Context, chapter: Annotated[int, typer.Argument()]) -> None:
    def action() -> dict:
        return _execute(ctx, "chapter.compose", {"chapter": chapter})["context"]

    _run(ctx, action)


@app.command("draft")
def draft_command(ctx: typer.Context, chapter: Annotated[int, typer.Argument()]) -> None:
    def action() -> dict:
        return _execute(ctx, "chapter.draft", {"chapter": chapter})

    _run(ctx, action)


@app.command("audit")
def audit_command(ctx: typer.Context, chapter: Annotated[int, typer.Argument()]) -> None:
    def action() -> dict:
        return _execute(ctx, "chapter.audit", {"chapter": chapter})["audit"]

    _run(ctx, action)


@app.command("deslop")
def deslop_command(ctx: typer.Context, chapter: Annotated[int, typer.Argument()]) -> None:
    def action() -> dict:
        return _execute(ctx, "chapter.deslop", {"chapter": chapter})["deslop"]

    _run(ctx, action)


@app.command("revise")
def revise_command(
    ctx: typer.Context,
    chapter: Annotated[int, typer.Argument()],
    text_file: Annotated[Path | None, typer.Option("--text-file")] = None,
    accept: Annotated[bool, typer.Option("--accept", help="明确接受初稿作为修订稿")] = False,
) -> None:
    def action() -> dict:
        if accept and text_file:
            raise NovelEngineError("revise 必须且只能选择 --text-file 或 --accept")
        if accept:
            return _execute(ctx, "chapter.revise_accept", {"chapter": chapter}, True)
        if text_file is None:
            raise NovelEngineError("revise 必须且只能选择 --text-file 或 --accept")
        content = text_file.read_text(encoding="utf-8")
        return _execute(ctx, "chapter.revise_save", {"chapter": chapter, "content": content}, True)

    _run(ctx, action)


@app.command("commit")
def commit_command(
    ctx: typer.Context,
    chapter: Annotated[int, typer.Argument()],
    approve: Annotated[bool, typer.Option("--approve", help="确认采纳并提交")] = False,
) -> None:
    def action() -> dict:
        return _execute(ctx, "chapter.commit", {"chapter": chapter}, approve)

    _run(ctx, action)


@app.command("status")
def status_command(ctx: typer.Context) -> None:
    def action() -> dict:
        return _execute(ctx, "project.status", {})

    _run(ctx, action)


@app.command("search")
def search_command(
    ctx: typer.Context,
    query: Annotated[str, typer.Option("--query")],
    limit: Annotated[int, typer.Option("--limit", min=1, max=100)] = 20,
) -> None:
    def action() -> dict:
        return _execute(ctx, "search.query", {"query": query, "limit": limit})

    _run(ctx, action)


@app.command("rebuild-index")
def rebuild_command(ctx: typer.Context) -> None:
    def action() -> dict:
        return _execute(ctx, "project.rebuild_index", {})

    _run(ctx, action)


@app.command("cost")
def cost_command(ctx: typer.Context, chapter: Annotated[int | None, typer.Argument()] = None) -> None:
    def action() -> dict:
        return _execute(ctx, "cost.report", {"chapter": chapter})

    _run(ctx, action)


@app.command("gui")
def gui_command(
    ctx: typer.Context,
    host: Annotated[str, typer.Option("--host")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", min=1, max=65535)] = 8765,
    no_open: Annotated[bool, typer.Option("--no-open")] = False,
) -> None:
    try:
        from .web.app import run_gui
    except ImportError as exc:
        raise NovelEngineError("缺少 GUI 依赖，请安装：pip install -e '.[gui]'") from exc
    run_gui(ctx.obj["root"], host=host, port=port, open_browser=not no_open)
