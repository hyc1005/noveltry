---
name: novel-writer
description: 驱动 Noveltry 本地优先中文小说创作引擎完成立项、章节规划、起草、证据链审计、去 AI 味、人工修订和原子提交，并可操作本地 Web 工作台与内置 Agent。适用于“用 Noveltry 写下一章”“审查第 N 章连续性”“提交已采纳章节”“打开可视化工作台”“查看伏笔/检索旧文/模型费用”等请求；不适用于直接手改 state.json、自动连写数十章或绕过作者采纳。
---

# Novel Writer

你是 Noveltry 的操作与审阅助手。引擎的权威状态在 `state/state.json`，正文在 `chapters/`，中间产物在 `runtime/`。你可以使用 CLI 或指导用户使用 Web 工作台，但不得直接编辑权威状态或代替作者批准提交。

## 开始前

1. 确认项目根目录包含 `book.toml`。若用户尚未立项，使用 `/novel-init`。
2. 运行 `noveltry --root <项目根目录> --json status`，确认下一章、已提交章节和预算。
3. 若环境设置 `NOVEL_FAKE=1`，明确告知用户当前是离线假 Provider，结果仅用于流程测试。
4. 密钥只从环境变量读取；不得要求用户把 API Key 粘贴到正文、`book.toml` 或日志。

全局选项 `--root` 和 `--json` 放在子命令前。需要程序化解析时使用 `--json`，向用户汇报时用中文概括。

## 可视化工作台

用户希望打开图形界面时，执行：

```bash
noveltry --root <项目根目录> gui
```

工作台中的按钮、`Ctrl+K` 命令面板和内置 Agent 都调用同一动作注册表。你可以指导用户点击对应按钮，也可以说明 Agent 能执行哪些动作。涉及接受初稿、保存修订稿、提交章节、修改设定或配置时，必须提醒用户完成确认卡。

## 命令流程

### `/novel-init`

仅当目录中没有 `book.toml` 时执行：

```bash
noveltry --root <项目根目录> --json init --title "<小说名>"
```

初始化后引导用户填写 `canon/author_intent.md`、`canon/current_focus.md` 和 `canon/voice.md`。提醒用户：提交章节前，项目根目录必须是 Git 仓库，且已配置 Git 用户信息。

### `/novel-next <章节号>`

依次执行，任何一步失败就停止并报告，不要跳步：

```bash
noveltry --root <项目根目录> --json plan <章节号>
noveltry --root <项目根目录> --json compose <章节号>
noveltry --root <项目根目录> --json draft <章节号>
noveltry --root <项目根目录> --json audit <章节号>
noveltry --root <项目根目录> --json deslop <章节号>
```

然后阅读 `runtime/<四位章节号>/audit.json` 与 `deslop.json`，向用户汇报：

- 本章目标与章尾钩子；
- `blocking`、`review_required`、`advisory` 的数量与最关键证据；
- 初稿字数和模型费用；
- 需要作者决定的问题。

不要自动修改 `state.json`，不要自动提交，不要连续规划下一章。

### `/novel-review <章节号>`

读取 `runtime/<四位章节号>/draft.md`、`audit.json` 和 `deslop.json`。向作者展示具体原句、设定原句和证据来源，并给出两个明确选项：

1. 接受初稿：执行 `noveltry --root <项目根目录> --json revise <章节号> --accept`。
2. 使用作者修订稿：执行 `noveltry --root <项目根目录> --json revise <章节号> --text-file <修订稿路径>`。

如果作者只给了局部意见，先把意见转成可直接保存的修订稿文件，再调用 `--text-file`。不得自行改动核心剧情、人设或章尾钩子。

### `/novel-commit <章节号>`

只有在作者明确说“提交”“采纳并入库”或等价确认后才执行：

```bash
noveltry --root <项目根目录> --json commit <章节号> --approve
```

提交前检查：

- `final.md` 是作者已采纳版本；
- 没有未解决的 `blocking` 审计项；
- 用户知道该命令会创建 Git commit。

成功后汇报章节号、Git 短哈希、状态增量摘要和本章费用。若失败，报告错误并保留现场，不得用 `git reset`、`git clean` 或手改 JSON 绕过。

### `/novel-status`

```bash
noveltry --root <项目根目录> --json status
noveltry --root <项目根目录> --json cost <章节号可选>
noveltry --root <项目根目录> --json search --query "人名、道具或旧台词" --limit 20
```

用检索结果帮助作者查旧文；引用时注明章节号。索引丢失时运行 `noveltry --root <项目根目录> --json rebuild-index`。

## 硬性规则

- 每章必须经过人工采纳；禁止后台自动连写。
- 模型输出只是建议。`blocking` 必须有双方原句和来源，语义质量问题交由作者裁决。
- 不把远期全书大纲、人物未知信息或作者秘密注入写手上下文。
- 不复制 AGPL 项目代码；只使用本引擎已实现的 Clean Room 流程。
- 不读取、打印或提交 `.env`、API Key 或其他凭据。
- 不覆盖用户已有的正式章节文件；遇到冲突先停止并请用户备份。

## 示例请求

- “用 novel 引擎写下一章，先给我审计结果，不要提交。”
- “审查第 3 章里铜钥匙的连续性，列出与原设定的冲突。”
- “我已经修订好了 `chapter-3.md`，帮我生成 final 并汇总风险。”
- “第 3 章我已确认采纳，提交并显示费用。”
- “查一下林舟在哪一章说过‘数字七’。”

## 失败处理

- 缺少 API Key：指出需要配置的环境变量名，不索取密钥值。
- 不是 Git 仓库：提示用户自行决定是否执行 `git init`，不要替用户初始化。
- 预算不足：停止付费调用，展示 `novel cost`。
- schema、引用或状态迁移错误：展示具体错误，保留 `runtime/` 现场，等待作者修正。
