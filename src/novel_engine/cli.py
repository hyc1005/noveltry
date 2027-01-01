from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Callable

import typer

from .errors import NovelEngineError
from .index import SearchIndex
from .pipeline import Engine
from .project import Project
from .storage import project_lock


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
    root = ctx.obj["root"]

    def action() -> dict:
        project = Project.init(root, title)
        return {"ok": True, "stage": "init", "root": str(project.root), "title": project.config.title}

    _run(ctx, action)


@app.command("plan")
def plan_command(ctx: typer.Context, chapter: Annotated[int, typer.Argument()]) -> None:
    def action() -> dict:
        project = Project(ctx.obj["root"])
        with project_lock(project.root):
            contract = Engine(project).plan(chapter)
        return contract.model_dump(mode="json")

    _run(ctx, action)


@app.command("compose")
def compose_command(ctx: typer.Context, chapter: Annotated[int, typer.Argument()]) -> None:
    def action() -> dict:
        project = Project(ctx.obj["root"])
        with project_lock(project.root):
            context = Engine(project).compose(chapter)
        return context.model_dump(mode="json")

    _run(ctx, action)


@app.command("draft")
def draft_command(ctx: typer.Context, chapter: Annotated[int, typer.Argument()]) -> None:
    def action() -> dict:
        project = Project(ctx.obj["root"])
        with project_lock(project.root):
            draft = Engine(project).draft(chapter)
        return {"stage": "draft", "chapter": chapter, "chars": len(draft.content), "model": draft.model}

    _run(ctx, action)


@app.command("audit")
def audit_command(ctx: typer.Context, chapter: Annotated[int, typer.Argument()]) -> None:
    def action() -> dict:
        project = Project(ctx.obj["root"])
        with project_lock(project.root):
            report = Engine(project).audit(chapter)
        return report.model_dump(mode="json")

    _run(ctx, action)


@app.command("deslop")
def deslop_command(ctx: typer.Context, chapter: Annotated[int, typer.Argument()]) -> None:
    def action() -> dict:
        project = Project(ctx.obj["root"])
        with project_lock(project.root):
            report = Engine(project).deslop(chapter)
        return report.model_dump(mode="json")

    _run(ctx, action)


@app.command("revise")
def revise_command(
    ctx: typer.Context,
    chapter: Annotated[int, typer.Argument()],
    text_file: Annotated[Path | None, typer.Option("--text-file")] = None,
    accept: Annotated[bool, typer.Option("--accept", help="明确接受初稿作为修订稿")] = False,
) -> None:
    def action() -> dict:
        project = Project(ctx.obj["root"])
        with project_lock(project.root):
            path = Engine(project).revise(chapter, text_file, accept)
        return {"stage": "revise", "chapter": chapter, "final": str(path)}

    _run(ctx, action)


@app.command("commit")
def commit_command(
    ctx: typer.Context,
    chapter: Annotated[int, typer.Argument()],
    approve: Annotated[bool, typer.Option("--approve", help="确认采纳并提交")] = False,
) -> None:
    def action() -> dict:
        project = Project(ctx.obj["root"])
        with project_lock(project.root):
            return Engine(project).commit(chapter, approve)

    _run(ctx, action)


@app.command("status")
def status_command(ctx: typer.Context) -> None:
    def action() -> dict:
        project = Project(ctx.obj["root"])
        with project_lock(project.root):
            return Engine(project).status()

    _run(ctx, action)


@app.command("search")
def search_command(
    ctx: typer.Context,
    query: Annotated[str, typer.Option("--query")],
    limit: Annotated[int, typer.Option("--limit", min=1, max=100)] = 20,
) -> None:
    def action() -> dict:
        project = Project(ctx.obj["root"])
        with project_lock(project.root):
            results = SearchIndex(project).search(query, limit)
        return {"query": query, "results": [item.model_dump(mode="json") for item in results]}

    _run(ctx, action)


@app.command("rebuild-index")
def rebuild_command(ctx: typer.Context) -> None:
    def action() -> dict:
        project = Project(ctx.obj["root"])
        with project_lock(project.root):
            return Engine(project).rebuild_index()

    _run(ctx, action)


@app.command("cost")
def cost_command(ctx: typer.Context, chapter: Annotated[int | None, typer.Argument()] = None) -> None:
    def action() -> dict:
        project = Project(ctx.obj["root"])
        with project_lock(project.root):
            return Engine(project).ledger.report(chapter)

    _run(ctx, action)
