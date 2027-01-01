from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from .errors import ProjectError
from .models import BookConfig, UsageRecord
from .storage import atomic_write_text


class UsageLedger:
    def __init__(self, path: Path, config: BookConfig):
        self.path = path
        self.config = config

    def records(self) -> list[UsageRecord]:
        if not self.path.exists():
            return []
        records: list[UsageRecord] = []
        for line_number, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                records.append(UsageRecord.model_validate_json(line))
            except ValidationError as exc:
                raise ProjectError(f"费用账本损坏：{self.path}:{line_number}：{exc}") from exc
        return records

    def total_cny(self) -> float:
        return sum(item.cost_cny for item in self.records())

    def chapter_cny(self, chapter: int) -> float:
        return sum(item.cost_cny for item in self.records() if item.chapter == chapter)

    def ensure_budget(self, chapter: int | None = None) -> None:
        from .errors import BudgetExceeded

        if self.total_cny() >= self.config.project_budget_cny:
            raise BudgetExceeded("项目模型预算已用尽，拒绝新的付费调用")
        if chapter and self.chapter_cny(chapter) >= self.config.chapter_budget_cny:
            raise BudgetExceeded(f"第 {chapter} 章模型预算已用尽")

    def append(self, record: UsageRecord) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(record.model_dump_json() + "\n")
            handle.flush()

    def report(self, chapter: int | None = None) -> dict:
        records = self.records()
        if chapter is not None:
            records = [item for item in records if item.chapter == chapter]
        return {
            "calls": len(records),
            "input_tokens": sum(item.usage.input_tokens for item in records),
            "output_tokens": sum(item.usage.output_tokens for item in records),
            "cost_cny": round(sum(item.cost_cny for item in records), 6),
            "project_budget_cny": self.config.project_budget_cny,
            "chapter_budget_cny": self.config.chapter_budget_cny,
            "warning": self.total_cny() >= self.config.project_budget_cny * self.config.warn_ratio,
        }
