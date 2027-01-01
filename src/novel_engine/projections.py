from __future__ import annotations

from .models import StoryState


def render_views(state: StoryState) -> dict[str, str]:
    characters = ["# 角色\n"]
    for item in sorted(state.characters.values(), key=lambda value: value.id):
        characters.extend(
            [
                f"\n## {item.name} (`{item.id}`)\n\n",
                item.description + "\n\n",
                f"- 外貌：{item.appearance or '未设定'}\n",
                f"- 口吻：{item.speech_style or '未设定'}\n",
                f"- 知情：{'；'.join(state.knowledge.get(item.id, [])) or '无记录'}\n",
            ]
        )
    if len(characters) == 1:
        characters.append("暂无角色。\n")

    foreshadows = ["# 伏笔\n"]
    for item in sorted(state.foreshadows.values(), key=lambda value: value.id):
        foreshadows.append(
            f"\n- `{item.id}` **{item.status.value}**：{item.description}"
            f"（引入：{item.introduced_chapter or '-'}，兑现：{item.resolved_chapter or '-'}）\n"
        )
    if len(foreshadows) == 1:
        foreshadows.append("暂无伏笔。\n")

    timeline = ["# 章节时间线\n"]
    for number, chapter in sorted(state.chapters.items()):
        timeline.append(
            f"\n## 第{number}章 {chapter.title}\n\n{chapter.summary}\n\n"
            f"章尾：{chapter.tail_excerpt}\n"
        )
    if len(timeline) == 1:
        timeline.append("暂无已提交章节。\n")

    return {
        "state/views/characters.md": "".join(characters),
        "state/views/foreshadows.md": "".join(foreshadows),
        "state/views/timeline.md": "".join(timeline),
    }
