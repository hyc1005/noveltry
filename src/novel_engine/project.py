from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError as PydanticValidationError

from .config import DEFAULT_CONFIG, load_config
from .errors import ProjectError
from .models import BookConfig, StoryState
from .storage import atomic_write_text, read_json, write_json


class Project:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.config_path = self.root / "book.toml"
        self.state_path = self.root / "state" / "state.json"
        if not self.config_path.is_file():
            raise ProjectError(f"{self.root} 不是 novel 项目，请先运行 novel init")
        self.config: BookConfig = load_config(self.config_path)

    @classmethod
    def init(cls, root: Path, title: str | None = None) -> "Project":
        root = root.resolve()
        if (root / "book.toml").exists():
            raise ProjectError("项目已初始化：book.toml 已存在")
        for directory in ("canon", "state/views", "chapters", "runtime", "index", "logs"):
            (root / directory).mkdir(parents=True, exist_ok=True)
        config_text = DEFAULT_CONFIG
        if title:
            safe_title = json.dumps(title, ensure_ascii=False)
            config_text = config_text.replace('title = "未命名小说"', f"title = {safe_title}", 1)
        atomic_write_text(root / "book.toml", config_text)
        atomic_write_text(
            root / "canon" / "author_intent.md",
            "# 作者意图\n\n写下题材、核心卖点、目标读者与绝不改变的原则。\n",
        )
        atomic_write_text(
            root / "canon" / "current_focus.md",
            "# 当前焦点\n\n写下当前卷目标与下一章需要推进的问题。\n",
        )
        atomic_write_text(
            root / "canon" / "voice.md",
            "# 文风范例\n\n## 正范例\n\n粘贴一段希望保留的作者范文。\n\n## 反范例\n\n粘贴一段需要避免的 AI 腔范文。\n",
        )
        (root / "chapters" / ".gitkeep").touch()
        project = cls(root)
        write_json(
            project.state_path,
            StoryState(title=project.config.title),
        )
        return project

    @property
    def state(self) -> StoryState:
        return read_json(self.state_path, StoryState)

    def save_state(self, state: StoryState) -> None:
        write_json(self.state_path, state)

    def chapter_path(self, chapter: int) -> Path:
        if chapter < 1:
            raise ProjectError("章节号必须大于 0")
        return self.root / "chapters" / f"{chapter:04d}.md"

    def runtime_dir(self, chapter: int) -> Path:
        if chapter < 1:
            raise ProjectError("章节号必须大于 0")
        return self.root / "runtime" / f"{chapter:04d}"

    def stage_path(self, chapter: int, name: str) -> Path:
        allowed = {"contract", "context", "draft", "audit", "deslop", "state_delta"}
        if name not in allowed:
            raise ProjectError(f"未知阶段文件：{name}")
        suffix = "md" if name == "draft" else "json"
        return self.runtime_dir(chapter) / f"{name}.{suffix}"

    def final_path(self, chapter: int) -> Path:
        return self.runtime_dir(chapter) / "final.md"

    def require_chapter(self, chapter: int) -> None:
        if chapter < 1:
            raise ProjectError("章节号必须大于 0")
