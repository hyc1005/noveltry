from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError as PydanticValidationError

from .audit import run_audit
from .context import build_context, render_context, save_context, validate_contract
from .deslop import run_deslop
from .errors import GitError, ProjectError, ValidationError
from .gitops import GitOps
from .index import SearchIndex
from .models import (
    AuditReport,
    ChapterContract,
    ContextBundle,
    DeslopReport,
    Draft,
    StateDelta,
    StoryState,
)
from .project import Project
from .projections import render_views
from .providers import ModelRouter
from .state import apply_delta
from .storage import (
    atomic_write_bytes,
    atomic_write_text,
    content_hash,
    read_json,
    write_json,
)
from .usage import UsageLedger


PLAN_SYSTEM = """你是中文小说规划师。根据作者意图、当前焦点和既有状态生成下一章合同。
只输出 JSON，不要 Markdown。字段必须包含 chapter、title、goals、conflict、beats、character_ids、location_ids、
object_ids、foreshadow_ids、knowledge_scope、target_chars、forbidden、ending_hook。
不得安排角色获得其知情范围之外的信息，不得提前揭示远期悬念。ID 只能使用提供的既有 ID；首章可提出新 ID。"""

DRAFT_SYSTEM = """你是中文小说写手。严格按章节合同创作，只使用给定上下文中的信息。
人物不能知道知识范围之外的线索；不要改写设定；不要输出大纲、解释或写作说明。
输出完整章节 Markdown，长度接近目标字数，保留章尾钩子。"""

EXTRACT_SYSTEM = """你是确定性状态记账员。从已采纳正文中抽取事实增量，不得改写正文或 invent 未出现的信息。
只输出 JSON，字段必须包含 characters、locations、objects、facts_add、knowledge_add、foreshadows、chapter。
characters/locations/objects 是以 ID 为键的完整实体；facts_add 是新事实列表；knowledge_add 是人物新增知情；
foreshadows 是以 ID 为键的完整伏笔实体，必须遵守既有生命周期；chapter 必须使用给定的章节号、标题、正文哈希和合同哈希。
summary 概括本章，tail_excerpt 复制正文最后一段。"""


class Engine:
    def __init__(self, project: Project):
        self.project = project
        self.ledger = UsageLedger(project.root / "logs" / "usage.jsonl", project.config)
        self.router = ModelRouter(project.config, self.ledger)

    def _next_chapter(self) -> int:
        return max(self.project.state.chapters, default=0) + 1

    def plan(self, chapter: int) -> ChapterContract:
        self.project.require_chapter(chapter)
        if chapter != self._next_chapter():
            raise ProjectError(f"只能规划下一章（{self._next_chapter()}）")
        state = self.project.state
        payload = {
            "章节号": chapter,
            "小说标题": state.title,
            "作者意图": (self.project.root / "canon" / "author_intent.md").read_text(encoding="utf-8"),
            "当前焦点": (self.project.root / "canon" / "current_focus.md").read_text(encoding="utf-8"),
            "目标字数": self.project.config.target_chars,
            "既有状态": state.model_dump(mode="json"),
        }
        response = self.router.complete(
            "writer",
            PLAN_SYSTEM,
            json.dumps(payload, ensure_ascii=False, indent=2),
            stage="plan",
            chapter=chapter,
            json_mode=True,
        )
        try:
            contract = ChapterContract.model_validate_json(response.content)
        except PydanticValidationError as exc:
            raise ValidationError(f"章节合同不符合契约：{exc}") from exc
        if contract.chapter != chapter:
            raise ValidationError("章节合同章节号不匹配")
        validate_contract(self.project, contract, state)
        write_json(self.project.stage_path(chapter, "contract"), contract)
        return contract

    def compose(self, chapter: int) -> ContextBundle:
        contract = read_json(self.project.stage_path(chapter, "contract"), ChapterContract)
        if contract.chapter != chapter:
            raise ValidationError("合同章节号不匹配")
        context = build_context(self.project, contract)
        save_context(self.project, context)
        return context

    def draft(self, chapter: int) -> Draft:
        contract = read_json(self.project.stage_path(chapter, "contract"), ChapterContract)
        context = read_json(self.project.stage_path(chapter, "context"), ContextBundle)
        if context.chapter != chapter or contract.chapter != chapter:
            raise ValidationError("阶段文件章节号不匹配")
        prompt = (
            f"章节号：{chapter}\n目标字数：{contract.target_chars}\n"
            f"章节合同：{json.dumps(contract.model_dump(mode='json'), ensure_ascii=False)}\n"
            f"上下文：{render_context(context)}"
        )
        response = self.router.complete(
            "writer",
            DRAFT_SYSTEM,
            prompt,
            stage="draft",
            chapter=chapter,
        )
        draft = Draft(
            chapter=chapter,
            content=response.content.strip() + "\n",
            model=response.model,
            usage=response.usage,
        )
        atomic_write_text(self.project.stage_path(chapter, "draft"), draft.content)
        write_json(self.project.runtime_dir(chapter) / "draft.meta.json", draft)
        return draft

    def audit(self, chapter: int) -> AuditReport:
        contract = read_json(self.project.stage_path(chapter, "contract"), ChapterContract)
        context = read_json(self.project.stage_path(chapter, "context"), ContextBundle)
        draft = self.project.stage_path(chapter, "draft").read_text(encoding="utf-8")
        return run_audit(self.project, self.router, chapter, contract, context, draft)

    def deslop(self, chapter: int) -> DeslopReport:
        contract = read_json(self.project.stage_path(chapter, "contract"), ChapterContract)
        context = read_json(self.project.stage_path(chapter, "context"), ContextBundle)
        draft = self.project.stage_path(chapter, "draft").read_text(encoding="utf-8")
        return run_deslop(self.project, self.router, chapter, contract, context, draft)

    def revise(self, chapter: int, text_file: Path | None = None, accept: bool = False) -> Path:
        if bool(text_file) == accept:
            raise ProjectError("revise 必须且只能选择 --text-file 或 --accept")
        draft_path = self.project.stage_path(chapter, "draft")
        if not draft_path.exists():
            raise ProjectError("初稿不存在，请先运行 novel draft")
        if accept:
            content = draft_path.read_text(encoding="utf-8")
        else:
            content = text_file.read_text(encoding="utf-8")
        return self.revise_content(chapter, content)

    def revise_content(self, chapter: int, content: str) -> Path:
        if not content.strip():
            raise ProjectError("修订稿为空")
        final_path = self.project.final_path(chapter)
        atomic_write_text(final_path, content.rstrip() + "\n")
        return final_path

    def _extract_delta(self, chapter: int, contract: ChapterContract, final: str) -> StateDelta:
        delta_path = self.project.stage_path(chapter, "state_delta")
        if delta_path.exists():
            delta = read_json(delta_path, StateDelta)
        else:
            prompt = (
                f"章节号：{chapter}\n正文哈希：{content_hash(final)}\n"
                f"合同哈希：{content_hash(self.project.stage_path(chapter, 'contract').read_text(encoding='utf-8'))}\n"
                f"章节合同：{json.dumps(contract.model_dump(mode='json'), ensure_ascii=False)}\n"
                f"既有状态：{json.dumps(self.project.state.model_dump(mode='json'), ensure_ascii=False)}\n"
                f"已采纳正文：{final}"
            )
            response = self.router.complete(
                "extractor",
                EXTRACT_SYSTEM,
                prompt,
                stage="extract",
                chapter=chapter,
                json_mode=True,
            )
            try:
                delta = StateDelta.model_validate_json(response.content)
            except PydanticValidationError as exc:
                raise ValidationError(f"状态增量不符合契约：{exc}") from exc
            write_json(delta_path, delta)
        return delta

    def commit(self, chapter: int, approve: bool) -> dict:
        if not approve:
            raise ProjectError("必须显式传入 --approve 才会提交")
        contract_path = self.project.stage_path(chapter, "contract")
        final_path = self.project.final_path(chapter)
        if not contract_path.exists() or not final_path.exists():
            raise ProjectError("合同或修订稿不存在，无法提交")
        for name in ("audit", "deslop"):
            if not self.project.stage_path(chapter, name).exists():
                raise ProjectError(f"缺少 {name} 结果，无法提交")
        contract = read_json(contract_path, ChapterContract)
        audit = read_json(self.project.stage_path(chapter, "audit"), AuditReport)
        deslop = read_json(self.project.stage_path(chapter, "deslop"), DeslopReport)
        if audit.chapter != chapter or deslop.chapter != chapter:
            raise ValidationError("审计或去味结果章节号不匹配")
        if audit.has_blocking:
            raise ValidationError("存在未解决的 blocking 审计项，拒绝提交")
        final = final_path.read_text(encoding="utf-8")
        delta = self._extract_delta(chapter, contract, final)
        if delta.chapter.final_hash != content_hash(final):
            raise ValidationError("状态增量中的正文哈希不匹配")
        if delta.chapter.contract_hash != content_hash(contract_path.read_text(encoding="utf-8")):
            raise ValidationError("状态增量中的合同哈希不匹配")
        state = apply_delta(self.project.state, delta)
        views = render_views(state)
        chapter_path = self.project.chapter_path(chapter)
        if chapter_path.exists():
            raise ProjectError("正式章节文件已存在，拒绝覆盖；如需重写请先人工备份")
        commit_paths = [chapter_path, self.project.state_path]
        commit_paths.extend(self.project.root / relative for relative in views)
        git = GitOps(self.project.root)
        git.preflight(commit_paths)

        replacements: dict[Path, str] = {
            chapter_path: final,
            self.project.state_path: state.model_dump_json(indent=2) + "\n",
            **{self.project.root / relative: content for relative, content in views.items()},
        }
        backups = {path: path.read_bytes() if path.exists() else None for path in replacements}
        try:
            for path, content in replacements.items():
                atomic_write_text(path, content)
            SearchIndex(self.project).rebuild(state)
            commit_hash = git.commit(commit_paths, f"novel: commit chapter {chapter:04d}")
        except Exception:
            for path, content in backups.items():
                if content is None:
                    path.unlink(missing_ok=True)
                else:
                    atomic_write_bytes(path, content)
            raise
        return {
            "chapter": chapter,
            "commit": commit_hash,
            "title": delta.chapter.title,
            "findings": len(audit.findings),
            "chapter_cost_cny": round(self.ledger.chapter_cny(chapter), 6),
        }

    def rebuild_index(self) -> dict:
        count = SearchIndex(self.project).rebuild(self.project.state)
        return {"documents": count}

    def status(self) -> dict:
        state = self.project.state
        return {
            "title": state.title,
            "committed_chapters": len(state.chapters),
            "next_chapter": self._next_chapter(),
            "characters": len(state.characters),
            "foreshadows": len(state.foreshadows),
            "cost": self.ledger.report(),
        }
