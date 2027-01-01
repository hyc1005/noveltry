from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class ForeshadowStatus(str, Enum):
    PLANNED = "planned"
    PLANTED = "planted"
    HINTED = "hinted"
    RESOLVED = "resolved"
    ABANDONED = "abandoned"


class Severity(str, Enum):
    BLOCKING = "blocking"
    REVIEW_REQUIRED = "review_required"
    ADVISORY = "advisory"


class EvidenceRef(StrictModel):
    chapter: int = Field(ge=1)
    quote: str = Field(min_length=1)


class Character(StrictModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = ""
    appearance: str = ""
    speech_style: str = ""


class Location(StrictModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = ""


class StoryObject(StrictModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = ""
    owner_id: str | None = None


class CanonFact(StrictModel):
    id: str = Field(min_length=1)
    subject_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    source_chapter: int = Field(ge=1)


class Foreshadow(StrictModel):
    id: str = Field(min_length=1)
    description: str = Field(min_length=1)
    status: ForeshadowStatus = ForeshadowStatus.PLANNED
    introduced_chapter: int | None = Field(default=None, ge=1)
    hint_chapters: list[int] = Field(default_factory=list)
    resolved_chapter: int | None = Field(default=None, ge=1)
    evidence: list[EvidenceRef] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_lifecycle(self) -> "Foreshadow":
        if self.status in {ForeshadowStatus.PLANTED, ForeshadowStatus.HINTED, ForeshadowStatus.RESOLVED}:
            if self.introduced_chapter is None:
                raise ValueError("active foreshadows require introduced_chapter")
        if self.status == ForeshadowStatus.RESOLVED and self.resolved_chapter is None:
            raise ValueError("resolved foreshadows require resolved_chapter")
        return self


class ChapterRecord(StrictModel):
    number: int = Field(ge=1)
    title: str = Field(min_length=1)
    summary: str = ""
    tail_excerpt: str = ""
    final_hash: str = Field(min_length=1)
    contract_hash: str = Field(min_length=1)


class StoryState(StrictModel):
    schema_version: int = 1
    title: str = Field(min_length=1)
    characters: dict[str, Character] = Field(default_factory=dict)
    locations: dict[str, Location] = Field(default_factory=dict)
    objects: dict[str, StoryObject] = Field(default_factory=dict)
    facts: list[CanonFact] = Field(default_factory=list)
    knowledge: dict[str, list[str]] = Field(default_factory=dict)
    foreshadows: dict[str, Foreshadow] = Field(default_factory=dict)
    chapters: dict[int, ChapterRecord] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_references(self) -> "StoryState":
        entity_ids = set(self.characters) | set(self.locations) | set(self.objects)
        for obj in self.objects.values():
            if obj.owner_id and obj.owner_id not in self.characters:
                raise ValueError(f"unknown object owner: {obj.owner_id}")
        for fact in self.facts:
            if fact.subject_id not in entity_ids:
                raise ValueError(f"unknown fact subject: {fact.subject_id}")
        for character_id in self.knowledge:
            if character_id not in self.characters:
                raise ValueError(f"unknown knowledge owner: {character_id}")
        for foreshadow in self.foreshadows.values():
            for evidence in foreshadow.evidence:
                if evidence.chapter not in self.chapters:
                    raise ValueError("foreshadow evidence references an uncommitted chapter")
        return self


class ChapterContract(StrictModel):
    chapter: int = Field(ge=1)
    title: str = Field(min_length=1)
    goals: list[str] = Field(min_length=1)
    conflict: str = Field(min_length=1)
    beats: list[str] = Field(min_length=1)
    character_ids: list[str] = Field(default_factory=list)
    location_ids: list[str] = Field(default_factory=list)
    object_ids: list[str] = Field(default_factory=list)
    foreshadow_ids: list[str] = Field(default_factory=list)
    knowledge_scope: dict[str, list[str]] = Field(default_factory=dict)
    target_chars: int = Field(default=3000, ge=500, le=12000)
    forbidden: list[str] = Field(default_factory=list)
    ending_hook: str = ""


class RetrievedSnippet(StrictModel):
    source: str
    chapter: int | None = None
    text: str
    score: float = 0.0


class ContextBundle(StrictModel):
    chapter: int
    author_intent: str
    current_focus: str
    voice: str
    recent_summaries: list[str]
    previous_tail: str
    characters: list[Character]
    locations: list[Location]
    objects: list[StoryObject]
    facts: list[CanonFact]
    knowledge_scope: dict[str, list[str]]
    retrieved_snippets: list[RetrievedSnippet]
    estimated_input_tokens: int = Field(default=0, ge=0)


class TokenUsage(StrictModel):
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cached_tokens: int = Field(default=0, ge=0)


class Draft(StrictModel):
    chapter: int = Field(ge=1)
    content: str = Field(min_length=1)
    model: str = Field(min_length=1)
    usage: TokenUsage = Field(default_factory=TokenUsage)


class AuditFinding(StrictModel):
    severity: Severity
    category: str = Field(min_length=1)
    message: str = Field(min_length=1)
    chapter_quote: str = ""
    canon_quote: str = ""
    source: str = ""
    suggestion: str = ""


class AuditReport(StrictModel):
    chapter: int = Field(ge=1)
    findings: list[AuditFinding] = Field(default_factory=list)

    @property
    def has_blocking(self) -> bool:
        return any(item.severity == Severity.BLOCKING for item in self.findings)


class DeslopFinding(StrictModel):
    severity: Severity
    category: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    message: str = Field(min_length=1)
    suggestion: str = ""


class DeslopReport(StrictModel):
    chapter: int = Field(ge=1)
    findings: list[DeslopFinding] = Field(default_factory=list)


class StateDelta(StrictModel):
    characters: dict[str, Character] = Field(default_factory=dict)
    locations: dict[str, Location] = Field(default_factory=dict)
    objects: dict[str, StoryObject] = Field(default_factory=dict)
    facts_add: list[CanonFact] = Field(default_factory=list)
    knowledge_add: dict[str, list[str]] = Field(default_factory=dict)
    foreshadows: dict[str, Foreshadow] = Field(default_factory=dict)
    chapter: ChapterRecord


class UsageRecord(StrictModel):
    chapter: int | None = Field(default=None, ge=1)
    stage: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    usage: TokenUsage = Field(default_factory=TokenUsage)
    input_price_per_million: float = Field(ge=0)
    output_price_per_million: float = Field(ge=0)
    cost_usd: float = Field(ge=0)
    cost_cny: float = Field(ge=0)
    retries: int = Field(default=0, ge=0)
    latency_ms: int = Field(default=0, ge=0)


class ProviderResponse(StrictModel):
    content: str
    model: str
    usage: TokenUsage = Field(default_factory=TokenUsage)


class ToolCall(StrictModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolResponse(StrictModel):
    content: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    model: str = Field(min_length=1)
    usage: TokenUsage = Field(default_factory=TokenUsage)


class ProviderConfig(StrictModel):
    name: str = Field(min_length=1)
    base_url: str = Field(min_length=1)
    api_key_env: str = Field(min_length=1)
    model: str = Field(min_length=1)
    input_price_per_million: float = Field(default=0, ge=0)
    output_price_per_million: float = Field(default=0, ge=0)


class BookConfig(StrictModel):
    title: str = Field(min_length=1)
    target_chars: int = Field(default=3000, ge=500, le=12000)
    max_context_tokens: int = Field(default=40000, ge=1000)
    max_retries: int = Field(default=2, ge=0, le=5)
    max_output_tokens: int = Field(default=8000, ge=256, le=128000)
    project_budget_cny: float = Field(default=100, gt=0)
    chapter_budget_cny: float = Field(default=10, gt=0)
    warn_ratio: float = Field(default=0.8, gt=0, le=1)
    usd_cny_rate: float = Field(default=7.2, gt=0)
    routes: dict[str, ProviderConfig]

    @model_validator(mode="after")
    def validate_routes(self) -> "BookConfig":
        required = {"writer", "auditor", "deslop", "extractor"}
        missing = required - set(self.routes)
        if missing:
            raise ValueError(f"missing model routes: {sorted(missing)}")
        return self
