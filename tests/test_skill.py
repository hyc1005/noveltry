from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_skill_has_required_frontmatter() -> None:
    text = (ROOT / "skills" / "novel-writer" / "SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\n")
    frontmatter = text.split("---", 2)[1]
    assert "name: novel-writer" in frontmatter
    assert "description:" in frontmatter
    assert len(frontmatter) < 1024


def test_skill_references_real_commands() -> None:
    text = (ROOT / "skills" / "novel-writer" / "SKILL.md").read_text(encoding="utf-8")
    for command in ("plan", "compose", "draft", "audit", "deslop", "revise", "commit", "status", "search"):
        assert command in text
    assert "--approve" in text
    assert "state.json" in text
