from __future__ import annotations

import sqlite3
from pathlib import Path

from .errors import ProjectError
from .models import RetrievedSnippet, StoryState
from .project import Project
from .storage import atomic_write_bytes


class SearchIndex:
    def __init__(self, project: Project):
        self.project = project
        self.path = project.root / "index" / "story.sqlite"

    def rebuild(self, state: StoryState) -> int:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self.path.with_suffix(".sqlite.tmp")
        temp_path.unlink(missing_ok=True)
        connection = sqlite3.connect(temp_path)
        try:
            connection.execute(
                "CREATE VIRTUAL TABLE documents USING fts5(source, chapter UNINDEXED, title, content)"
            )
            rows: list[tuple[str, int | None, str, str]] = []
            for number, chapter in sorted(state.chapters.items()):
                path = self.project.chapter_path(number)
                if path.exists():
                    rows.append(("chapter", number, chapter.title, path.read_text(encoding="utf-8")))
            for relative in ("state/views/characters.md", "state/views/foreshadows.md", "state/views/timeline.md"):
                path = self.project.root / relative
                if path.exists():
                    rows.append((relative, None, path.stem, path.read_text(encoding="utf-8")))
            connection.executemany("INSERT INTO documents VALUES (?, ?, ?, ?)", rows)
            connection.commit()
        finally:
            connection.close()
        atomic_write_bytes(self.path, temp_path.read_bytes())
        temp_path.unlink(missing_ok=True)
        return len(rows)

    def _connect(self) -> sqlite3.Connection:
        if not self.path.exists():
            raise ProjectError("检索索引不存在，请先运行 novel rebuild-index")
        return sqlite3.connect(self.path)

    def search(self, query: str, limit: int = 20) -> list[RetrievedSnippet]:
        query = query.strip()
        if not query:
            return []
        connection = self._connect()
        try:
            if len(query) >= 3:
                escaped = query.replace('"', '""')
                try:
                    rows = connection.execute(
                        "SELECT source, chapter, title, snippet(documents, 3, '[', ']', '…', 24), "
                        "bm25(documents) FROM documents WHERE documents MATCH ? ORDER BY rank LIMIT ?",
                        (f'"{escaped}"', limit),
                    ).fetchall()
                    if rows:
                        return [
                            RetrievedSnippet(
                                source=row[0],
                                chapter=row[1],
                                text=f"{row[2]}：{row[3]}",
                                score=float(-row[4]),
                            )
                            for row in rows
                        ]
                except sqlite3.OperationalError:
                    pass
            like = f"%{query}%"
            rows = connection.execute(
                "SELECT source, chapter, title, content FROM documents WHERE content LIKE ? LIMIT ?",
                (like, limit),
            ).fetchall()
            results: list[RetrievedSnippet] = []
            for source, chapter, title, content in rows:
                position = content.find(query)
                start = max(0, position - 60)
                end = min(len(content), position + len(query) + 100)
                results.append(
                    RetrievedSnippet(
                        source=source,
                        chapter=chapter,
                        text=f"{title}：{content[start:end]}",
                        score=1.0,
                    )
                )
            return results
        finally:
            connection.close()
