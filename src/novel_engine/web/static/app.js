const state = {
  bootstrap: null,
  view: "dashboard",
  chapter: 1,
  artifact: "draft",
  timeline: [],
  agentSession: null,
  agentLastSeq: 0,
  agentSource: null,
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[char]));
}

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (options.method && options.method !== "GET") {
    headers["X-Noveltry-Token"] = state.bootstrap?.csrf_token || "";
  }
  const response = await fetch(path, { ...options, headers });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || `HTTP ${response.status}`);
  return payload;
}

function toast(message, type = "ok") {
  const node = document.createElement("div");
  node.className = `toast ${type}`;
  node.textContent = message;
  $("#toast-root").append(node);
  setTimeout(() => node.remove(), 3200);
}

function addTimeline(action, status = "wait") {
  state.timeline.unshift({ action, status, time: new Date().toLocaleTimeString() });
  state.timeline = state.timeline.slice(0, 30);
  renderTimeline();
}

function renderTimeline() {
  $("#timeline-items").innerHTML = state.timeline.length
    ? state.timeline.map((item) => `<span class="timeline-item ${item.status}">${escapeHtml(item.action)} · ${escapeHtml(item.time)}</span>`).join("")
    : '<span class="muted">尚无动作</span>';
}

function showModal(title, content, actions = []) {
  $("#modal-root").innerHTML = `
    <div class="modal-backdrop">
      <div class="modal">
        <h2>${escapeHtml(title)}</h2>
        <div>${content}</div>
        <div class="modal-actions">${actions.map((action, index) => `<button class="btn ${action.primary ? "primary" : "ghost"}" data-modal-action="${index}">${escapeHtml(action.label)}</button>`).join("")}</div>
      </div>
    </div>`;
  $$("[data-modal-action]").forEach((button) => button.addEventListener("click", () => actions[Number(button.dataset.modalAction)].run()));
  $(".modal-backdrop").addEventListener("click", (event) => {
    if (event.target.classList.contains("modal-backdrop")) closeModal();
  });
}

function closeModal() { $("#modal-root").innerHTML = ""; }

async function runAction(actionId, args = {}, options = {}) {
  if (!options.silent) addTimeline(actionId, "wait");
  try {
    let result = await api(`/api/actions/${encodeURIComponent(actionId)}`, {
      method: "POST",
      body: JSON.stringify({ action_id: actionId, args }),
    });
    if (result.status === "needs_confirmation") {
      const confirmed = await new Promise((resolve) => {
        showModal("请确认操作", `<p>${escapeHtml(result.message)}</p><pre class="code-view">${escapeHtml(JSON.stringify(result.preview, null, 2))}</pre>`, [
          { label: "取消", run: () => { closeModal(); resolve(false); } },
          { label: "确认执行", primary: true, run: () => { closeModal(); resolve(true); } },
        ]);
      });
      if (!confirmed) { if (!options.silent) addTimeline(actionId, "wait"); return null; }
      result = await api(`/api/actions/${encodeURIComponent(actionId)}`, {
        method: "POST",
        body: JSON.stringify({ action_id: actionId, args, confirmation_token: result.confirmation_token }),
      });
    }
    if (!result.ok) throw new Error(result.message || "动作失败");
    if (!options.silent) {
      addTimeline(actionId, "ok");
      toast(result.message || "操作完成");
      await refreshBootstrap();
      if (state.bootstrap?.project) await renderCurrentView();
    }
    return result.data;
  } catch (error) {
    if (!options.silent) {
      addTimeline(actionId, "fail");
      toast(error.message, "error");
    }
    return null;
  }
}

async function refreshBootstrap() {
  state.bootstrap = await api("/api/bootstrap");
  const project = state.bootstrap.project;
  $("#project-title").textContent = project?.title || "未打开项目";
  $("#mode-pill").textContent = state.bootstrap.offline ? "离线演示" : "真实模型";
  $("#progress-pill").textContent = `${project?.status.committed_chapters || 0} 章`;
  $("#budget-pill").textContent = `¥${(project?.status.cost.cost_cny || 0).toFixed(2)} / ¥${project?.status.cost.project_budget_cny || 100}`;
}

function switchView(view) {
  state.view = view;
  $$(".nav-item").forEach((item) => item.classList.toggle("active", item.dataset.view === view));
  $$(".view").forEach((section) => section.classList.toggle("active", section.id === `view-${view}`));
  renderCurrentView();
}

async function renderCurrentView() {
  if (!state.bootstrap?.project) { renderNoProject(); return; }
  if (state.view === "dashboard") await renderDashboard();
  if (state.view === "chapters") await renderChapters();
  if (state.view === "canon") await renderCanon();
  if (state.view === "search") renderSearch();
  if (state.view === "cost") await renderCost();
  if (state.view === "settings") await renderSettings();
}

function renderNoProject() {
  $$(".view").forEach((section) => { section.classList.remove("active"); });
  $("#view-dashboard").classList.add("active");
  $("#view-dashboard").innerHTML = `
    <div class="empty">
      <h1>欢迎使用 Noveltry</h1>
      <p>打开现有小说项目，或创建一个新的本地项目。</p>
      <div class="row" style="justify-content:center;margin-top:18px">
        <button class="btn primary" onclick="openProjectDialog()">打开项目</button>
        <button class="btn" onclick="newProjectDialog()">新建小说</button>
      </div>
    </div>`;
}

async function renderDashboard() {
  const status = state.bootstrap.project.status;
  $("#view-dashboard").innerHTML = `
    <div class="view-header"><div><h1>工作台</h1><p>${escapeHtml(status.title)} 的本地创作状态</p></div><button class="btn primary" onclick="runAction('chapter.plan',{chapter:${status.next_chapter}})">规划下一章</button></div>
    <div class="grid cols-4">
      <div class="card"><div class="metric">${status.committed_chapters}</div><div class="metric-label">已提交章节</div></div>
      <div class="card"><div class="metric">${status.next_chapter}</div><div class="metric-label">下一章</div></div>
      <div class="card"><div class="metric">${status.characters}</div><div class="metric-label">角色</div></div>
      <div class="card"><div class="metric">${status.foreshadows}</div><div class="metric-label">伏笔</div></div>
    </div>
    <div class="grid cols-2" style="margin-top:14px">
      <div class="card"><h3>下一步建议</h3><p>先检查创作边界，再生成章节合同。初稿、审计和去味结果都只进入运行目录，正式提交需要你确认。</p><div class="row wrap" style="margin-top:14px"><button class="btn" onclick="switchView('canon')">编辑设定</button><button class="btn" onclick="switchView('chapters')">进入章节创作</button></div></div>
      <div class="card"><h3>模型预算</h3><p>当前累计 ¥${status.cost.cost_cny.toFixed(2)}，项目上限 ¥${status.cost.project_budget_cny}。Agent 与按钮共用同一费用账本。</p><div class="row wrap" style="margin-top:14px"><button class="btn" onclick="switchView('cost')">查看费用</button><button class="btn" onclick="switchView('settings')">模型设置</button></div></div>
    </div>`;
}

async function renderChapters() {
  const status = state.bootstrap.project.status;
  const list = await api("/api/actions/project.list_chapters", { method: "POST", body: JSON.stringify({ action_id: "project.list_chapters", args: {} }) });
  state.chapter = state.chapter || status.next_chapter;
  const chapters = list.chapters || [];
  $("#view-chapters").innerHTML = `
    <div class="view-header"><div><h1>章节创作</h1><p>合同 → 上下文 → 初稿 → 审计 → 去味 → 修订 → 提交</p></div><div class="row wrap"><button class="btn" onclick="runAction('chapter.plan',{chapter:${status.next_chapter}})">规划下一章</button><button class="btn primary" onclick="runAction('chapter.draft',{chapter:${state.chapter}})">生成本章初稿</button></div></div>
    <div class="chapter-layout">
      <div class="card chapter-list"><h3>章节</h3>${chapters.length ? chapters.map((chapter) => `<button class="chapter-item ${chapter.number === state.chapter ? "active" : ""}" onclick="selectChapter(${chapter.number})">第${chapter.number}章 · ${escapeHtml(chapter.title)}</button>`).join("") : '<p class="muted">尚未提交章节</p>'}<button class="chapter-item ${state.chapter === status.next_chapter ? "active" : ""}" onclick="selectChapter(${status.next_chapter})">第${status.next_chapter}章 · 创作中</button></div>
      <div class="card">
        <div class="row wrap"><strong>第 ${state.chapter} 章</strong><span class="spacer"></span><button class="btn ghost" onclick="runAction('chapter.compose',{chapter:${state.chapter}})">组装上下文</button><button class="btn ghost" onclick="runAction('chapter.audit',{chapter:${state.chapter}})">审计</button><button class="btn ghost" onclick="runAction('chapter.deslop',{chapter:${state.chapter}})">去味</button></div>
        <div class="tabs" style="margin-top:14px">${["contract", "context", "draft", "audit", "deslop", "final", "diff"].map((name) => `<button class="tab ${state.artifact === name ? "active" : ""}" onclick="selectArtifact('${name}')">${name}</button>`).join("")}</div>
        <div id="artifact-content" class="code-view">加载中…</div>
        <div class="row wrap" style="margin-top:12px"><button class="btn" onclick="acceptDraft()">接受初稿</button><button class="btn" onclick="saveRevision()">保存修订稿</button><button class="btn primary" onclick="runAction('chapter.commit',{chapter:${state.chapter}})">提交本章</button></div>
      </div>
    </div>`;
  await loadArtifact();
}

async function selectChapter(chapter) { state.chapter = chapter; state.artifact = "draft"; await renderChapters(); }
async function selectArtifact(artifact) { state.artifact = artifact; await renderChapters(); }

async function loadArtifact() {
  const container = $("#artifact-content");
  if (!container) return;
  if (state.artifact === "diff") { await showDiff(container); return; }
  try {
    const result = await runAction("chapter.read_artifact", { chapter: state.chapter, artifact: state.artifact }, { silent: true });
    if (!result) { container.innerHTML = '<span class="muted">产物不存在或读取失败</span>'; return; }
    if (state.artifact === "audit" || state.artifact === "deslop") {
      const report = JSON.parse(result.content);
      container.innerHTML = report.findings?.length
        ? report.findings.map((finding) => `<div class="finding ${escapeHtml(finding.severity)}"><strong>${escapeHtml(finding.severity)} · ${escapeHtml(finding.category)}</strong><div>${escapeHtml(finding.message)}</div>${finding.chapter_quote ? `<small>本章：${escapeHtml(finding.chapter_quote)}</small>` : ""}${finding.canon_quote ? `<small>设定：${escapeHtml(finding.canon_quote)}</small>` : ""}${finding.source ? `<small>来源：${escapeHtml(finding.source)}</small>` : ""}${finding.suggestion ? `<small>建议：${escapeHtml(finding.suggestion)}</small>` : ""}</div>`).join("")
        : '<div class="empty">没有发现问题</div>';
    } else {
      container.innerHTML = `<pre>${escapeHtml(result.content)}</pre>`;
    }
  } catch (error) { container.textContent = error.message; }
}

function lineDiff(before, after) {
  const a = before.split("\n");
  const b = after.split("\n");
  const rows = Array.from({ length: a.length + 1 }, () => new Array(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      rows[i][j] = a[i] === b[j] ? rows[i + 1][j + 1] + 1 : Math.max(rows[i + 1][j], rows[i][j + 1]);
    }
  }
  const result = [];
  let i = 0;
  let j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) { result.push(`  ${a[i]}`); i++; j++; }
    else if (j < b.length && (i === a.length || rows[i][j + 1] >= rows[i + 1][j])) { result.push(`+ ${b[j]}`); j++; }
    else { result.push(`- ${a[i]}`); i++; }
  }
  return result.join("\n");
}

async function showDiff(container) {
  const draft = await runAction("chapter.read_artifact", { chapter: state.chapter, artifact: "draft" }, { silent: true });
  const final = await runAction("chapter.read_artifact", { chapter: state.chapter, artifact: "final" }, { silent: true });
  if (!draft || !final) { container.innerHTML = '<div class="empty">需要初稿和最终稿才能比较</div>'; return; }
  container.innerHTML = `<pre>${escapeHtml(lineDiff(draft.content, final.content))}</pre>`;
}

function acceptDraft() { runAction("chapter.revise_accept", { chapter: state.chapter }); }
function saveRevision() {
  showModal("保存修订稿", `<div class="field"><label>最终稿内容</label><textarea id="revision-content" class="editor" rows="14">${escapeHtml($("#artifact-content pre")?.textContent || "")}</textarea></div>`, [
    { label: "取消", run: closeModal },
    { label: "保存为最终稿", primary: true, run: async () => { const content = $("#revision-content").value; closeModal(); await runAction("chapter.revise_save", { chapter: state.chapter, content }); } },
  ]);
}

async function renderCanon() {
  const view = $("#view-canon");
  view.innerHTML = `<div class="view-header"><div><h1>设定与伏笔</h1><p>编辑创作边界，查看只读故事账本</p></div></div><div class="grid cols-2"><div class="card"><h3>创作边界</h3><div class="tabs">${["author_intent", "current_focus", "voice"].map((name) => `<button class="tab" onclick="loadCanon('${name}',this)">${name}</button>`).join("")}</div><textarea id="canon-editor" class="editor" rows="12"></textarea><div class="row" style="margin-top:10px"><button class="btn primary" onclick="saveCanon()">保存设定</button></div></div><div class="card"><h3>故事账本</h3><div id="state-view" class="code-view">加载中…</div></div></div>`;
  await loadCanon("author_intent");
  const result = await runAction("project.read_state", {}, { silent: true });
  if (result) $("#state-view").textContent = JSON.stringify(result.state, null, 2);
}

async function loadCanon(name, button) {
  $$("#view-canon .tab").forEach((tab) => tab.classList.remove("active"));
  button?.classList.add("active");
  state.canonName = name;
  const result = await runAction("canon.read", { name }, { silent: true });
  if (result) $("#canon-editor").value = result.content;
}
async function saveCanon() { await runAction("canon.update", { name: state.canonName, content: $("#canon-editor").value }); }

function renderSearch() {
  $("#view-search").innerHTML = `<div class="view-header"><div><h1>旧文检索</h1><p>检索正式章节、角色、伏笔与时间线视图</p></div></div><div class="card"><div class="row"><input id="search-query" placeholder="人名、道具或旧台词"><button class="btn primary" onclick="executeSearch()">检索</button></div><div id="search-results" style="margin-top:14px"></div></div>`;
}
async function executeSearch() {
  const query = $("#search-query").value;
  const result = await runAction("search.query", { query, limit: 20 }, { silent: true });
  if (result) $("#search-results").innerHTML = result.results.length ? result.results.map((item) => `<div class="finding"><small>${escapeHtml(item.source)} · 第${item.chapter || "-"}章</small><div>${escapeHtml(item.text)}</div></div>`).join("") : '<div class="empty">没有匹配结果</div>';
}

async function renderCost() {
  const result = await runAction("cost.report", {}, { silent: true });
  $("#view-cost").innerHTML = `<div class="view-header"><div><h1>模型费用</h1><p>所有 GUI、CLI 与 Agent 调用共用费用账本</p></div></div><div class="grid cols-4"><div class="card"><div class="metric">${result?.calls || 0}</div><div class="metric-label">调用次数</div></div><div class="card"><div class="metric">${result?.input_tokens || 0}</div><div class="metric-label">输入 token</div></div><div class="card"><div class="metric">${result?.output_tokens || 0}</div><div class="metric-label">输出 token</div></div><div class="card"><div class="metric">¥${(result?.cost_cny || 0).toFixed(2)}</div><div class="metric-label">累计费用</div></div></div>`;
}

async function renderSettings() {
  const result = await runAction("config.read", {}, { silent: true });
  $("#view-settings").innerHTML = `<div class="view-header"><div><h1>设置</h1><p>模型路由、预算与本地安全状态</p></div></div><div class="grid cols-2"><div class="card"><h3>环境变量</h3>${Object.entries(result?.routes || {}).map(([name, route]) => `<div class="row" style="justify-content:space-between;padding:7px 0;border-bottom:1px solid var(--border)"><span>${escapeHtml(name)} · ${escapeHtml(route.model)}</span><span class="pill">${route.key_set ? "已设置" : "未设置"}</span></div>`).join("")}<p style="margin-top:12px">API Key 只从环境变量读取，不会显示或写入前端。</p></div><div class="card"><h3>book.toml</h3><textarea id="config-editor" class="editor" rows="14">${escapeHtml(result?.config_text || "")}</textarea><div class="row" style="margin-top:10px"><button class="btn primary" onclick="saveConfig()">保存配置</button></div></div></div>`;
}
async function saveConfig() { await runAction("config.update", { config_text: $("#config-editor").value }); }

function openProjectDialog() {
  showModal("打开小说项目", `<div class="field"><label>项目路径</label><input id="project-path" placeholder="例如 D:\\novels\\my-novel"></div>`, [
    { label: "取消", run: closeModal },
    { label: "打开", primary: true, run: async () => { const path = $("#project-path").value; closeModal(); await runAction("project.open", { path }); } },
  ]);
}
function newProjectDialog() {
  showModal("新建小说", `<div class="field"><label>项目路径</label><input id="new-project-path" placeholder="例如 D:\\novels\\my-novel"></div><div class="field"><label>小说名称</label><input id="new-project-title" placeholder="我的小说"></div>`, [
    { label: "取消", run: closeModal },
    { label: "创建", primary: true, run: async () => { const path = $("#new-project-path").value; const title = $("#new-project-title").value; closeModal(); await runAction("project.init", { path, title }); } },
  ]);
}

function openCommandPalette() {
  const actions = state.bootstrap?.actions || [];
  showModal("命令面板", `<input id="command-search" placeholder="搜索动作，例如 起草、审计、提交" autofocus><div class="command-list" style="margin-top:12px">${actions.map((action) => `<button class="command-item" data-command="${escapeHtml(action.id)}"><strong>${escapeHtml(action.title)}</strong><small>${escapeHtml(action.id)} · ${escapeHtml(action.description)}</small></button>`).join("")}</div>`, []);
  $("#command-search").addEventListener("input", (event) => {
    const query = event.target.value.toLowerCase();
    $$("[data-command]").forEach((item) => { item.style.display = item.textContent.toLowerCase().includes(query) ? "block" : "none"; });
  });
  $$("[data-command]").forEach((item) => item.addEventListener("click", () => { closeModal(); openActionDialog(actions.find((action) => action.id === item.dataset.command)); }));
}

function openActionDialog(action) {
  if (!action) return;
  const schema = action.input_schema || {};
  const properties = schema.properties || {};
  const required = new Set(schema.required || []);
  const fields = Object.entries(properties).map(([name, spec]) => {
    const label = `${name}${required.has(name) ? " *" : ""}`;
    if (spec.enum) return `<div class="field"><label>${label}</label><select name="${name}">${spec.enum.map((value) => `<option value="${value}">${value}</option>`).join("")}</select></div>`;
    if (name === "content" || name === "config_text") return `<div class="field"><label>${label}</label><textarea name="${name}" class="editor" rows="10"></textarea></div>`;
    if (spec.type === "boolean") return `<div class="field"><label><input type="checkbox" name="${name}"> ${label}</label></div>`;
    return `<div class="field"><label>${label}</label><input name="${name}" type="${spec.type === "integer" || spec.type === "number" ? "number" : "text"}" ${spec.minimum !== undefined ? `min="${spec.minimum}"` : ""}></div>`;
  }).join("");
  showModal(action.title, `<p class="muted">${escapeHtml(action.description)}</p><form id="action-form">${fields || '<p class="muted">此动作无需参数。</p>'}</form>`, [
    { label: "取消", run: closeModal },
    { label: "执行", primary: true, run: async () => {
      const args = {};
      $$("#action-form [name]").forEach((field) => {
        if (field.type === "checkbox") args[field.name] = field.checked;
        else if (field.type === "number") args[field.name] = field.value === "" ? null : Number(field.value);
        else args[field.name] = field.value;
      });
      closeModal();
      await runAction(action.id, args);
    } },
  ]);
}

function appendAgentMessage(text, className = "agent-msg") {
  const node = document.createElement("div");
  node.className = className;
  node.textContent = text;
  $("#agent-messages").append(node);
  return node;
}

function handleAgentEvent(event) {
  state.agentLastSeq = Math.max(state.agentLastSeq, event.seq || 0);
  const payload = event.payload || {};
  if (event.type === "agent.message.delta") {
    let node = $("#agent-messages [data-agent-stream='last']");
    if (!node) {
      node = appendAgentMessage("");
      node.dataset.agentStream = "last";
    }
    node.textContent += payload.text || "";
  } else if (event.type.startsWith("agent.action.")) {
    addTimeline(payload.action_id || "agent.action", event.type === "agent.action.completed" && payload.ok ? "ok" : "wait");
    appendAgentMessage(`${payload.action_id || ""}：${payload.message || event.type}`);
  } else if (event.type === "agent.confirmation.required") {
    const node = document.createElement("div");
    node.className = "agent-msg";
    node.innerHTML = `<strong>需要确认：${escapeHtml(payload.action_id || "")}</strong><p>${escapeHtml(payload.message || "请确认后继续")}</p><div class="row"><button class="btn primary" id="agent-confirm-yes">确认执行</button><button class="btn ghost" id="agent-confirm-no">取消</button></div>`;
    $("#agent-messages").append(node);
    $("#agent-confirm-yes").addEventListener("click", () => confirmAgentAction(payload.confirmation_token, true));
    $("#agent-confirm-no").addEventListener("click", () => confirmAgentAction(payload.confirmation_token, false));
  } else if (event.type === "agent.error") {
    appendAgentMessage(`Agent 错误：${payload.message || "未知错误"}`);
  }
  if (["agent.done", "agent.error", "agent.confirmation.required"].includes(event.type)) {
    state.agentSource?.close();
    state.agentSource = null;
  }
}

function connectAgentEvents(sessionId, after = 0) {
  state.agentSource?.close();
  state.agentSource = new EventSource(`/api/agent/sessions/${sessionId}/events?after=${after}`);
  state.agentSource.onmessage = (message) => handleAgentEvent(JSON.parse(message.data));
}

async function confirmAgentAction(token, approved) {
  if (!state.agentSession) return;
  await api(`/api/agent/sessions/${state.agentSession}/confirm`, {
    method: "POST",
    body: JSON.stringify({ confirmation_token: token, approved }),
  });
  connectAgentEvents(state.agentSession, state.agentLastSeq);
}

async function sendAgentMessage(text) {
  appendAgentMessage(text, "agent-msg user");
  try {
    const result = await api("/api/agent/sessions", { method: "POST", body: JSON.stringify({}) });
    state.agentSession = result.session_id;
    state.agentLastSeq = 0;
    await api(`/api/agent/sessions/${result.session_id}/messages`, { method: "POST", body: JSON.stringify({ message: text }) });
    connectAgentEvents(result.session_id, 0);
  } catch (error) {
    appendAgentMessage(`Agent 暂不可用：${error.message}`);
  }
}

async function restoreAgentSession() {
  try {
    const result = await api("/api/agent/sessions/latest");
    const session = result.session;
    if (!session) return;
    state.agentSession = session.session_id;
    session.messages.forEach((message) => appendAgentMessage(message.content, message.role === "user" ? "agent-msg user" : "agent-msg"));
    session.events.forEach(handleAgentEvent);
    if (session.status === "running") connectAgentEvents(session.session_id, state.agentLastSeq);
  } catch (error) {
    // 未打开项目时忽略 Agent 会话恢复。
  }
}

async function init() {
  await refreshBootstrap();
  $$(".nav-item").forEach((item) => item.addEventListener("click", () => switchView(item.dataset.view)));
  $("#open-project").addEventListener("click", openProjectDialog);
  $("#new-project").addEventListener("click", newProjectDialog);
  $("#command-trigger").addEventListener("click", openCommandPalette);
  $("#agent-form").addEventListener("submit", (event) => { event.preventDefault(); const text = $("#agent-input").value.trim(); if (text) { $("#agent-input").value = ""; sendAgentMessage(text); } });
  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") { event.preventDefault(); openCommandPalette(); }
    if (event.key === "Escape") closeModal();
  });
  await restoreAgentSession();
  await renderCurrentView();
}

window.runAction = runAction;
window.switchView = switchView;
window.selectChapter = selectChapter;
window.selectArtifact = selectArtifact;
window.acceptDraft = acceptDraft;
window.saveRevision = saveRevision;
window.showDiff = showDiff;
window.loadCanon = loadCanon;
window.saveCanon = saveCanon;
window.executeSearch = executeSearch;
window.saveConfig = saveConfig;
window.openProjectDialog = openProjectDialog;
window.newProjectDialog = newProjectDialog;
init();
