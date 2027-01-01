from __future__ import annotations

import json

from .errors import ProjectError, ValidationError
from .index import SearchIndex
from .models import ChapterContract, ContextBundle, StoryState
from .project import Project
from .storage import estimate_tokens, write_json


def validate_contract(project: Project, contract: ChapterContract, state: StoryState) -> None:
    allow_new = not state.chapters
    groups = {
        "character_ids": set(state.characters),
        "location_ids": set(state.locations),
        "object_ids": set(state.objects),
        "foreshadow_ids": set(state.foreshadows),
    }
    for field, known in groups.items():
        unknown = set(getattr(contract, field)) - known
        if unknown and not allow_new:
            raise ValidationError(f"章节合同引用不存在的 ID：{field}={sorted(unknown)}")
    for character_id in contract.knowledge_scope:
        if character_id not in state.characters:
            if allow_new:
                continue
            raise ValidationError(f"知情范围引用未知角色：{character_id}")
            continue
        known_facts = set(state.knowledge.get(character_id, []))
        unknown_facts = set(contract.knowledge_scope[character_id]) - known_facts
        if unknown_facts:
            raise ValidationError(f"角色 {character_id} 的知情范围包含未记录信息")


def build_context(project: Project, contract: ChapterContract) -> ContextBundle:
    state = project.state
    validate_contract(project, contract, state)
    previous = [item for number, item in sorted(state.chapters.items()) if number < contract.chapter]
    recent = previous[-3:]
    previous_tail = previous[-1].tail_excerpt if previous else ""
    entity_ids = set(contract.character_ids + contract.location_ids + contract.object_ids)
    facts = [fact for fact in state.facts if fact.subject_id in entity_ids]
    snippets = []
    if (project.root / "index" / "story.sqlite").exists():
        query = " ".join([contract.conflict, *contract.goals, *contract.foreshadow_ids])
        snippets = SearchIndex(project).search(query, limit=8)
    context = ContextBundle(
        chapter=contract.chapter,
        author_intent=(project.root / "canon" / "author_intent.md").read_text(encoding="utf-8"),
        current_focus=(project.root / "canon" / "current_focus.md").read_text(encoding="utf-8"),
        voice=(project.root / "canon" / "voice.md").read_text(encoding="utf-8"),
        recent_summaries=[f"第{item.number}章：{item.summary}" for item in recent],
        previous_tail=previous_tail,
        characters=[state.characters[item] for item in contract.character_ids if item in state.characters],
        locations=[state.locations[item] for item in contract.location_ids if item in state.locations],
        objects=[state.objects[item] for item in contract.object_ids if item in state.objects],
        facts=facts,
        knowledge_scope=contract.knowledge_scope,
        retrieved_snippets=snippets,
    )
    context.estimated_input_tokens = estimate_tokens(render_context(context))
    if context.estimated_input_tokens > project.config.max_context_tokens:
        context.retrieved_snippets = []
        context.estimated_input_tokens = estimate_tokens(render_context(context))
    if context.estimated_input_tokens > project.config.max_context_tokens:
        raise ValidationError(
            f"上下文估算 {context.estimated_input_tokens} token，超过上限 {project.config.max_context_tokens}"
        )
    return context


def render_context(context: ContextBundle) -> str:
    payload = context.model_dump(mode="json", exclude={"estimated_input_tokens"})
    return json.dumps(payload, ensure_ascii=False, indent=2)


def save_context(project: Project, context: ContextBundle) -> None:
    write_json(project.stage_path(context.chapter, "context"), context)
