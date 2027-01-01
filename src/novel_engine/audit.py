from __future__ import annotations

import json

from pydantic import ValidationError as PydanticValidationError

from .context import render_context
from .errors import ValidationError
from .models import AuditReport, ChapterContract, ContextBundle, Severity, StoryState
from .project import Project
from .providers import ModelRouter
from .storage import write_json


AUDIT_SYSTEM = """你是严格的中文小说证据链审计员。只依据提供的正文、设定、人物知情与历史片段判断连续性。
输出 JSON，不要 Markdown。每个发现必须包含 severity（blocking/review_required/advisory）、category、message、
chapter_quote、canon_quote、source、suggestion。只有正文与既有事实直接冲突才使用 blocking，并且必须给出双方原句和来源。
不要评价题材偏好，不要代替作者改写正文。"""


def run_audit(
    project: Project,
    router: ModelRouter,
    chapter: int,
    contract: ChapterContract,
    context: ContextBundle,
    draft: str,
) -> AuditReport:
    state = project.state
    payload = {
        "章节号": chapter,
        "章节合同": contract.model_dump(mode="json"),
        "正文": draft,
        "角色": [item.model_dump(mode="json") for item in state.characters.values()],
        "地点": [item.model_dump(mode="json") for item in state.locations.values()],
        "物件": [item.model_dump(mode="json") for item in state.objects.values()],
        "硬事实": [item.model_dump(mode="json") for item in state.facts],
        "人物知情": state.knowledge,
        "伏笔": [item.model_dump(mode="json") for item in state.foreshadows.values()],
        "历史召回": [item.model_dump(mode="json") for item in context.retrieved_snippets],
    }
    response = router.complete(
        "auditor",
        AUDIT_SYSTEM,
        json.dumps(payload, ensure_ascii=False, indent=2),
        stage="audit",
        chapter=chapter,
        json_mode=True,
    )
    try:
        report = AuditReport.model_validate_json(response.content)
    except PydanticValidationError as exc:
        raise ValidationError(f"审计结果不符合契约：{exc}") from exc
    if report.chapter != chapter:
        raise ValidationError("审计结果章节号不匹配")
    for finding in report.findings:
        if finding.severity == Severity.BLOCKING:
            if not finding.chapter_quote or not finding.canon_quote or not finding.source:
                raise ValidationError("blocking 发现缺少本章原句、设定原句或证据来源")
    write_json(project.stage_path(chapter, "audit"), report)
    return report
