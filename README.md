# Noveltry

轻量级、本地优先的中文小说创作引擎 MVP。以 **JSON 权威账本 + Markdown 派生视图 + 可重建 SQLite FTS5** 为核心，提供“章节合同 → 上下文组装 → 隔离起草 → 证据链审计 → 去 AI 味 → 人工修订 → 原子提交”的确定性闭环。

主命令为 `noveltry`，过渡期保留 `novel` 兼容别名；内部 Python 包名仍为 `novel_engine`。

首版面向个人自用：CLI + 本地 Web 可视化工作台 + GUI 内置 Agent + Coding Agent Skill，不包含云同步、多用户或全自动连写。

## 视频教程

打开 [tutorial/index.html](tutorial/index.html) 即可在浏览器中观看约 6 分 44 秒的中文入门视频，包含安装、立项、模型配置、第一章生成、审校、修订、提交和查询。

- 视频文件：[novel-engine-getting-started.mp4](tutorial/novel-engine-getting-started.mp4)
- 中文字幕：[getting-started.zh-CN.srt](tutorial/getting-started.zh-CN.srt)
- 章节时间轴：[chapters.txt](tutorial/chapters.txt)
- 视频制作与重渲染说明：[tutorial/README.md](tutorial/README.md)

## 可视化工作台

安装 GUI 依赖并启动：

```powershell
.venv\Scripts\python -m pip install -e ".[gui]"
.venv\Scripts\noveltry.exe --root . gui
```

命令会自动打开 `http://127.0.0.1:8765`。工作台包含：

- 项目工作台、章节创作、设定与伏笔、旧文检索、模型费用和设置视图。
- 合同、上下文、初稿、审计、去味、最终稿与 Diff 工作区。
- `Ctrl+K` 命令面板，可搜索并执行全部注册动作。
- 右侧内置 Agent，可通过自然语言调用与按钮相同的动作。
- 底部动作时间线，显示动作状态、耗时、费用和产物。

Agent 可以连续执行只读与生成类动作，但接受初稿、保存修订稿、提交章节、修改设定和配置都必须经过用户确认。服务只监听本机地址，API Key 不会返回前端。

## 功能

- 章节合同与写前校验，禁止引用不存在的实体和人物未知信息。
- 上下文隔离：默认只带近三章摘要、上一章章尾和相关原文，不注入远期全书大纲。
- 异构模型路由：写作、审计、去味、状态抽取可配置不同供应商。
- 证据链审计：区分 `blocking`、`review_required`、`advisory`。
- 中文去 AI 味：机械正则初筛 + 语义审校建议，不自动改剧情。
- 伏笔生命周期：`planned → planted → hinted → resolved`，支持作者标记 `abandoned`。
- 人工采纳门禁：只有 `--approve` 才提交；未采纳草稿不污染故事记忆。
- 原子提交：正文、状态、Markdown 视图一致落盘，Git 失败自动回滚。
- SQLite FTS5 中文检索，索引可随时删除重建。
- token 与费用账本、单章/项目预算、有限重试和离线假 Provider。
- 本地 Web 工作台、命令面板、内置 Agent、SSE 动作流与敏感操作确认门禁。

## 环境要求

- Python 3.12+
- Git（章节提交必需；请由用户自行初始化仓库并配置身份）
- 可访问所选模型 API；离线测试不需要 API Key

## 安装

```bash
python -m venv .venv
```

Windows PowerShell：

```powershell
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\noveltry.exe --help
```

macOS/Linux：

```bash
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/noveltry --help
```

也可以使用 `python -m novel_engine` 作为入口。

## 立项

```bash
noveltry --root . init --title "我的小说"
```

如果项目需要 Git 提交，请先自行决定并执行：

```bash
git init
git config user.name "你的名字"
git config user.email "你的邮箱"
```

引擎不会擅自初始化 Git 仓库。提交时只处理本章正文、`state/state.json` 和派生视图；不会提交 `.env`、`runtime/`、索引或费用日志。

初始化后编辑：

- `canon/author_intent.md`：题材、核心卖点、目标读者、长期禁区。
- `canon/current_focus.md`：当前卷目标与下一章焦点。
- `canon/voice.md`：希望保留的正范例与需要避免的反范例。

## 模型配置

`book.toml` 在初始化时生成，包含四个路由：`writer`、`auditor`、`deslop`、`extractor`。默认配置使用 DeepSeek 与 Gemini 的 OpenAI 兼容接口，模型 ID 和价格只是预算假设，实施与使用前应复核官方最新信息。

设置环境变量，不要把密钥写进项目文件：

```powershell
$env:DEEPSEEK_API_KEY = "..."
$env:GEMINI_API_KEY = "..."
```

macOS/Linux：

```bash
export DEEPSEEK_API_KEY="..."
export GEMINI_API_KEY="..."
```

可以用 `.env.example` 作为变量名清单，但引擎不会自动加载 `.env`。

## 章节流程

全局选项 `--root` 和 `--json` 放在子命令前：

```bash
noveltry --root . --json plan 1
noveltry --root . --json compose 1
noveltry --root . --json draft 1
noveltry --root . --json audit 1
noveltry --root . --json deslop 1
```

查看审计与去味结果：

- `runtime/0001/audit.json`
- `runtime/0001/deslop.json`
- `runtime/0001/draft.md`

接受初稿：

```bash
noveltry --root . --json revise 1 --accept
```

或使用作者修订稿：

```bash
noveltry --root . --json revise 1 --text-file chapter-1-revised.md
```

作者明确采纳后提交：

```bash
noveltry --root . --json commit 1 --approve
```

提交成功后会创建本章 Git commit。若目标正式文件已有未提交改动，引擎会拒绝覆盖，保护用户工作。

## 常用命令

```bash
noveltry --root . --json status
noveltry --root . --json cost
noveltry --root . --json cost 1
noveltry --root . --json search --query "铜钥匙" --limit 20
noveltry --root . --json rebuild-index
```

## 离线测试

设置 `NOVEL_FAKE=1` 后，所有模型调用由确定性假 Provider 完成，不访问网络，也不需要 API Key：

```powershell
$env:NOVEL_FAKE = "1"
```

假 Provider 用于自动化测试和流程演示，不证明真实模型的中文长篇质量。

## 目录结构

```text
book.toml                     # 模型路由、预算、重试与上下文上限
canon/author_intent.md        # 长期创作意图
canon/current_focus.md        # 当前焦点
canon/voice.md                # 正反文风范例
state/state.json              # 唯一权威故事状态
state/views/*.md              # 确定性生成的阅读视图
chapters/0001.md              # 已采纳正文
runtime/0001/                 # 合同、上下文、草稿、审计、去味、修订与状态增量
index/story.sqlite            # 可重建 FTS5 索引
logs/usage.jsonl              # token 与费用账本
skills/novel-writer/SKILL.md  # Coding Agent Skill 源文件
src/novel_engine/             # 引擎源码
tests/                        # 自动化测试
```

`state.json` 覆盖角色、地点、物件、硬事实、人物知情、章节摘要和伏笔。模型只能提交经过校验的 `StateDelta`，不能直接改写历史账本。

## Skill 使用

Skill 源文件位于 `skills/novel-writer/SKILL.md`。如需让当前 Coding Agent 发现它，可将该目录复制到项目支持的 Skill 目录，例如 `.agents/skills/novel-writer/`，或由宿主导入。

示例请求：

- “用 novel 引擎写下一章，先给我审计结果，不要提交。”
- “审查第 3 章里铜钥匙的连续性，列出与原设定的冲突。”
- “我已经修订好了 `chapter-3.md`，帮我生成 final 并汇总风险。”
- “第 3 章我已确认采纳，提交并显示费用。”

## 测试

```bash
.venv/Scripts/python -m pytest
```

浏览器端到端冒烟：

```powershell
.venv/Scripts/python -m pip install -e ".[e2e]"
.venv/Scripts/python -m playwright install chromium
.venv/Scripts/python e2e/gui_smoke.py
```

测试覆盖状态机、上下文隔离、去味白名单、FTS5 重建、预算停止、JSON 重试、Git 失败回滚、重复提交保护、CLI 和连续 10 章离线验收。

## 安全与边界

- API Key 只从环境变量读取，日志只记录模型、token、单价版本和费用，不记录密钥。
- 所有模型结构化输出必须通过 Pydantic 校验。
- 语义审计不会自动发布章节；每章都必须人工采纳。
- 首版不支持多用户、云同步、原生桌面壳、向量数据库或数十章自动连写。
- 衍生索引和视图不应手工编辑；需要修正时回到权威账本或作者源文件。

## 模型价格参考

预算测算参考以下官方页面，价格可能变化，应以运行时配置和供应商账单为准：

- https://api-docs.deepseek.com/zh-cn/quick_start/pricing
- https://platform.claude.com/docs/zh-CN/about-claude/pricing
- https://ai.google.dev/gemini-api/docs/pricing?hl=zh-cn
