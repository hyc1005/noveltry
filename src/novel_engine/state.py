from __future__ import annotations

from .errors import ValidationError
from .models import Foreshadow, ForeshadowStatus, StateDelta, StoryState


ALLOWED_TRANSITIONS: dict[ForeshadowStatus, set[ForeshadowStatus]] = {
    ForeshadowStatus.PLANNED: {ForeshadowStatus.PLANTED, ForeshadowStatus.ABANDONED},
    ForeshadowStatus.PLANTED: {ForeshadowStatus.HINTED, ForeshadowStatus.RESOLVED, ForeshadowStatus.ABANDONED},
    ForeshadowStatus.HINTED: {ForeshadowStatus.RESOLVED, ForeshadowStatus.ABANDONED},
    ForeshadowStatus.RESOLVED: set(),
    ForeshadowStatus.ABANDONED: set(),
}


def _upsert(target: dict, incoming: dict, label: str) -> None:
    for key, value in incoming.items():
        if key != value.id:
            raise ValidationError(f"{label} 的键与实体 ID 不一致：{key}")
        target[key] = value


def apply_delta(state: StoryState, delta: StateDelta) -> StoryState:
    updated = state.model_copy(deep=True)
    expected_next = max(updated.chapters, default=0) + 1
    if delta.chapter.number != expected_next:
        raise ValidationError(f"章节必须连续提交，下一章应为 {expected_next}")
    if delta.chapter.number in updated.chapters:
        raise ValidationError("章节已提交，拒绝重复写入")
    _upsert(updated.characters, delta.characters, "characters")
    _upsert(updated.locations, delta.locations, "locations")
    _upsert(updated.objects, delta.objects, "objects")
    existing_facts = {item.id for item in updated.facts}
    for fact in delta.facts_add:
        if fact.id in existing_facts:
            raise ValidationError(f"事实 ID 重复：{fact.id}")
        updated.facts.append(fact)
        existing_facts.add(fact.id)
    for character_id, items in delta.knowledge_add.items():
        bucket = updated.knowledge.setdefault(character_id, [])
        for item in items:
            if item not in bucket:
                bucket.append(item)
    for key, incoming in delta.foreshadows.items():
        if key != incoming.id:
            raise ValidationError(f"伏笔键与 ID 不一致：{key}")
        current = updated.foreshadows.get(key)
        if current:
            if incoming.status != current.status and incoming.status not in ALLOWED_TRANSITIONS[current.status]:
                raise ValidationError(f"伏笔 {key} 不允许从 {current.status.value} 变为 {incoming.status.value}")
            if incoming.introduced_chapter != current.introduced_chapter:
                raise ValidationError(f"伏笔 {key} 的引入章节不可修改")
            merged = incoming.model_copy(deep=True)
            merged.hint_chapters = sorted(set(current.hint_chapters) | set(incoming.hint_chapters))
            existing_evidence = {(item.chapter, item.quote) for item in current.evidence}
            merged.evidence = current.evidence + [
                item for item in incoming.evidence if (item.chapter, item.quote) not in existing_evidence
            ]
            merged.resolved_chapter = incoming.resolved_chapter or current.resolved_chapter
            updated.foreshadows[key] = merged
        else:
            updated.foreshadows[key] = incoming
    updated.chapters[delta.chapter.number] = delta.chapter
    return StoryState.model_validate(updated.model_dump(mode="json"))
