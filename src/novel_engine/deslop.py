from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import ValidationError as PydanticValidationError

from .context import render_context
from .errors import ValidationError
from .models import ChapterContract, ContextBundle, DeslopFinding, DeslopReport, Severity
from .project import Project
from .providers import ModelRouter
from .storage import write_json


DESLOP_SYSTEM = """你是中文小说去 AI 味审校员。只提出局部删减与措辞建议，禁止改变剧情、人设、胜负结果和章尾钩子。
重点检查：辩证公文腔、套路过渡与副词、女频油腻套词、正文滥用加粗、排比式否定、对话后被旁白重复翻译、
角色内心重复复盘。输出 JSON，不要 Markdown。findings 中每项包含 severity、category、quote、message、suggestion。
quote 必须逐字引用正文；没有问题时返回空 findings。"""


PATTERNS: list[tuple[str, str, Severity]] = [
    (r"与其说[^\n。！？]{0,40}不如说", "dialectic", Severity.REVIEW_REQUIRED),
    (r"一方面[^\n。！？]{0,60}另一方面", "dialectic", Severity.REVIEW_REQUIRED),
    (r"换言之|某种程度上|不可否认的是", "officialese", Severity.REVIEW_REQUIRED),
    (r"与此同时|话音刚落|空气仿佛凝固", "cliched_transition", Severity.ADVISORY),
    (r"下意识|不由得", "overused_adverb", Severity.ADVISORY),
    (r"眸色一暗|空气发烫|骨节分明大手", "romance_cliche", Severity.REVIEW_REQUIRED),
    (r"\*\*[^*\n]+\*\*", "markdown_bold", Severity.ADVISORY),
    (r"没有[^\n。！？]{0,30}，没有[^\n。！？]{0,30}，只有", "three_part_negation", Severity.REVIEW_REQUIRED),
]


def load_whitelist(project: Project) -> list[str]:
    path = project.root / ".deslop-whitelist"
    if not path.exists():
        return []
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def mechanical_findings(project: Project, chapter: int, draft: str) -> list[DeslopFinding]:
    whitelist = load_whitelist(project)
    findings: list[DeslopFinding] = []
    for pattern, category, severity in PATTERNS:
        for match in re.finditer(pattern, draft):
            quote = match.group(0)
            if any(item in quote for item in whitelist):
                continue
            findings.append(
                DeslopFinding(
                    severity=severity,
                    category=category,
                    quote=quote,
                    message="命中机械规则，请人工确认是否保留",
                    suggestion="优先删除或改成具体动作、对话与后果",
                )
            )
    return findings


def run_deslop(
    project: Project,
    router: ModelRouter,
    chapter: int,
    contract: ChapterContract,
    context: ContextBundle,
    draft: str,
) -> DeslopReport:
    mechanical = mechanical_findings(project, chapter, draft)
    payload = {
        "章节号": chapter,
        "章节合同": contract.model_dump(mode="json"),
        "文风上下文": render_context(context),
        "正文": draft,
        "机械规则初筛": [item.model_dump(mode="json") for item in mechanical],
    }
    response = router.complete(
        "deslop",
        DESLOP_SYSTEM,
        json.dumps(payload, ensure_ascii=False, indent=2),
        stage="deslop",
        chapter=chapter,
        json_mode=True,
    )
    try:
        semantic = DeslopReport.model_validate_json(response.content)
    except PydanticValidationError as exc:
        raise ValidationError(f"去味结果不符合契约：{exc}") from exc
    if semantic.chapter != chapter:
        raise ValidationError("去味结果章节号不匹配")
    merged = mechanical + semantic.findings
    unique: list[DeslopFinding] = []
    seen: set[tuple[str, str]] = set()
    for finding in merged:
        key = (finding.category, finding.quote)
        if key not in seen:
            seen.add(key)
            unique.append(finding)
    report = DeslopReport(chapter=chapter, findings=unique)
    write_json(project.stage_path(chapter, "deslop"), report)
    return report
