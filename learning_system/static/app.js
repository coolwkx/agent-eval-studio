(() => {
  const STATUS_META = {
    todo: { label: "待开始", cls: "status-todo" },
    in_progress: { label: "进行中", cls: "status-in_progress" },
    mvp: { label: "保底打卡", cls: "status-mvp" },
    blocked: { label: "已阻塞", cls: "status-blocked" },
    done: { label: "已完成", cls: "status-done" },
  };

  const DOMAIN_SUBTABS = {
    learn: [
      { id: "today", label: "今日学习" },
      { id: "reader", label: "白皮书精读" },
      { id: "handbook", label: "速查与书签" },
    ],
    quiz: [
      { id: "daily", label: "每日微测" },
      { id: "stage", label: "阶段通关考" },
      { id: "wrong", label: "错题本" },
      { id: "gates", label: "架构师答辩" },
    ],
    lab: [
      { id: "sandbox", label: "单次调试" },
      { id: "traces", label: "调用记录" },
      { id: "datasets", label: "测试数据集" },
      { id: "experiments", label: "批量评测与版本对比" },
      { id: "calibration", label: "盲标校准" },
      { id: "gates", label: "上线把关与巡检" },
    ],
    share: [
      { id: "roadmap", label: "30 天总地图" },
      { id: "metrics", label: "实战指标战报" },
      { id: "submissions", label: "我的作业库" },
      { id: "export", label: "空间与分享导出" },
    ],
  };

  const HEX_COLOR_RE = /^#[0-9a-fA-F]{6}$/;

  let appData = null;
  let currentDomain = "learn";
  let currentSubtab = { learn: "today", quiz: "daily", lab: "sandbox", share: "roadmap" };
  let currentDayId = "D1";
  let currentStep = 1;
  let currentReaderItem = { type: "builtin", id: "wp_01" };
  let readerTocCollapsed = false;
  let immersiveState = null;
  let notePreviewMode = false;
  let handbookCat = "全部";
  let handbookSearch = "";

  let pendingNoteSave = null;
  const dayReqSeq = new Map();
  let toastTimer = null;
  let iframeTimeoutTimer = null;
  let showEnTerms = localStorage.getItem("agent-eval-show-en") === "1";

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function term(zh, en) {
    if (!en) return escapeHtml(zh);
    if (showEnTerms) {
      return `${escapeHtml(zh)}<span class="en-term">（${escapeHtml(en)}）</span>`;
    }
    return `<span title="${escapeHtml(en)}">${escapeHtml(zh)}</span>`;
  }

  function formatDurationZh(ms) {
    const n = Number(ms || 0);
    if (n >= 1000) return `${(n / 1000).toFixed(2)} 秒（${n} 毫秒）`;
    return `${n} 毫秒`;
  }

  function formatTokensZh(toks) {
    const n = Number(toks || 0);
    return `约 ${n} Token（字数用量）`;
  }

  function safeHexColor(color, fallback = "#1d4ed8") {
    return typeof color === "string" && HEX_COLOR_RE.test(color) ? color : fallback;
  }

  function formatBytes(bytes) {
    const n = Number(bytes || 0);
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  }

  function formatInline(str) {
    const escaped = escapeHtml(str);
    const codeTokens = [];
    const withPlaceholders = escaped.replace(/`([^`]+)`/g, (_, inner) => {
      const idx = codeTokens.length;
      codeTokens.push(`<code class="inline-code">${inner}</code>`);
      return `\u0000CODE${idx}\u0000`;
    });
    const withBold = withPlaceholders.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    return withBold.replace(/\u0000CODE(\d+)\u0000/g, (_, idx) => codeTokens[Number(idx)] ?? "");
  }

  function splitMdTableRow(line) {
    const trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
    const cells = [];
    let current = "";
    let inCode = false;
    for (let i = 0; i < trimmed.length; i++) {
      const ch = trimmed[i];
      if (ch === "`") {
        inCode = !inCode;
        current += ch;
      } else if (ch === "\\" && trimmed[i + 1] === "|") {
        current += "|";
        i++;
      } else if (ch === "|" && !inCode) {
        cells.push(current.trim());
        current = "";
      } else {
        current += ch;
      }
    }
    cells.push(current.trim());
    return cells;
  }

  function renderSimpleMarkdown(md) {
    if (!md) return "";
    const lines = md.split("\n");
    let html = "";
    let inTable = false;
    let inOl = false;
    let inUl = false;

    const closeLists = () => {
      if (inOl) { html += "</ol>"; inOl = false; }
      if (inUl) { html += "</ul>"; inUl = false; }
    };
    const closeTable = () => {
      if (inTable) { html += "</tbody></table>"; inTable = false; }
    };

    for (let i = 0; i < lines.length; i++) {
      const line = lines[i].trim();
      if (!line) { closeLists(); closeTable(); continue; }
      if (line.startsWith("### ")) {
        closeLists(); closeTable();
        html += `<h3>${formatInline(line.slice(4))}</h3>`;
        continue;
      }
      if (line.startsWith("> ")) {
        closeLists(); closeTable();
        html += `<blockquote>${formatInline(line.slice(2))}</blockquote>`;
        continue;
      }
      if (line.startsWith("|")) {
        closeLists();
        const cells = splitMdTableRow(line);
        if (cells.every((c) => /^[:\-\s]+$/.test(c))) continue;
        if (!inTable) {
          inTable = true;
          html += `<table class="md-table"><thead><tr>${cells.map((c) => `<th>${formatInline(c)}</th>`).join("")}</tr></thead><tbody>`;
        } else {
          html += `<tr>${cells.map((c) => `<td>${formatInline(c)}</td>`).join("")}</tr>`;
        }
        continue;
      }
      closeTable();
      if (/^\d+\.\s+/.test(line)) {
        if (inUl) { html += "</ul>"; inUl = false; }
        if (!inOl) { inOl = true; html += "<ol>"; }
        html += `<li>${formatInline(line.replace(/^\d+\.\s+/, ""))}</li>`;
        continue;
      }
      if (/^[-*]\s+/.test(line)) {
        if (inOl) { html += "</ol>"; inOl = false; }
        if (!inUl) { inUl = true; html += "<ul>"; }
        html += `<li>${formatInline(line.replace(/^[-*]\s+/, ""))}</li>`;
        continue;
      }
      closeLists();
      html += `<p>${formatInline(line)}</p>`;
    }
    closeLists();
    closeTable();
    return html;
  }

  function showToast(msg) {
    const el = $("#toast");
    if (!el) return;
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("show"), 2600);
  }

  async function copyText(text, successMsg) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }
      showToast(successMsg);
    } catch (err) {
      showToast(`复制失败：${err.message || "剪贴板受限"}`);
    }
  }

  async function api(url, method = "GET", body = null) {
    const opts = { method, headers: {} };
    if (body !== null) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(url, opts);
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const errJson = await res.json();
        if (errJson && errJson.error) detail = errJson.error;
      } catch {
        // ignore
      }
      throw new Error(detail);
    }
    return await res.json();
  }

  function prefersReducedMotion() {
    return Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }

  async function streamPost(url, body, { signal, onEvent } = {}) {
    const res = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
      },
      body: JSON.stringify(body || {}),
      signal,
    });
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const errJson = await res.json();
        if (errJson && errJson.error) detail = errJson.error;
      } catch {
        // ignore
      }
      throw new Error(detail);
    }
    if (!res.body || !res.body.getReader) {
      throw new Error("当前浏览器不支持流式读取 (ReadableStream)");
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";

    const dispatchBlock = (rawBlock) => {
      const lines = rawBlock.split("\n");
      let evName = "message";
      const dataLines = [];
      for (const line of lines) {
        if (!line || line.startsWith(":")) continue;
        if (line.startsWith("event:")) evName = line.slice(6).trim();
        else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
      }
      if (!dataLines.length) return;
      const rawData = dataLines.join("\n");
      let parsed = rawData;
      try {
        parsed = JSON.parse(rawData);
      } catch {
        // keep raw text
      }
      if (typeof onEvent === "function") onEvent(evName, parsed);
    };

    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
        let sepIdx = buffer.indexOf("\n\n");
        while (sepIdx !== -1) {
          const block = buffer.slice(0, sepIdx).trim();
          buffer = buffer.slice(sepIdx + 2);
          if (block) dispatchBlock(block);
          sepIdx = buffer.indexOf("\n\n");
        }
      }
      buffer += decoder.decode().replace(/\r\n/g, "\n");
      const tail = buffer.trim();
      if (tail) dispatchBlock(tail);
    } finally {
      try {
        reader.releaseLock();
      } catch {
        // ignore
      }
    }
  }

  async function uploadBinaryFile(endpoint, file, extraHeaders = {}) {
    const res = await fetch(endpoint, {
      method: "POST",
      headers: {
        "Content-Type": "application/octet-stream",
        "X-Filename": encodeURIComponent(file.name),
        ...extraHeaders,
      },
      body: file,
    });
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const errJson = await res.json();
        if (errJson && errJson.error) detail = errJson.error;
      } catch {
        // ignore
      }
      throw new Error(detail);
    }
    return await res.json();
  }

  function prefersReducedMotion() {
    return Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }

  async function streamPost(url, body, { signal, onEvent } = {}) {
    const res = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
      },
      body: JSON.stringify(body || {}),
      signal,
    });
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const errJson = await res.json();
        if (errJson && errJson.error) detail = errJson.error;
      } catch {
        // ignore
      }
      throw new Error(detail);
    }
    if (!res.body || !res.body.getReader) {
      throw new Error("当前浏览器不支持流式读取 (ReadableStream)");
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";

    const dispatchBlock = (rawBlock) => {
      const lines = rawBlock.split("\n");
      let evName = "message";
      const dataLines = [];
      for (const line of lines) {
        if (!line || line.startsWith(":")) continue;
        if (line.startsWith("event:")) evName = line.slice(6).trim();
        else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
      }
      if (!dataLines.length) return;
      const rawData = dataLines.join("\n");
      let parsed = rawData;
      try {
        parsed = JSON.parse(rawData);
      } catch {
        // keep raw text
      }
      if (typeof onEvent === "function") onEvent(evName, parsed);
    };

    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
        let sepIdx = buffer.indexOf("\n\n");
        while (sepIdx !== -1) {
          const block = buffer.slice(0, sepIdx).trim();
          buffer = buffer.slice(sepIdx + 2);
          if (block) dispatchBlock(block);
          sepIdx = buffer.indexOf("\n\n");
        }
      }
      buffer += decoder.decode().replace(/\r\n/g, "\n");
      const tail = buffer.trim();
      if (tail) dispatchBlock(tail);
    } finally {
      try {
        reader.releaseLock();
      } catch {
        // ignore
      }
    }
  }

  // ==================== Navigation (4 Clean Domains) ====================
  function renderTopbarSubtabs() {
    const wrap = $("#topbar-subtabs");
    const tabs = DOMAIN_SUBTABS[currentDomain] || [];
    const activeId = currentSubtab[currentDomain];
    wrap.innerHTML = tabs
      .map(
        (t) =>
          `<button type="button" class="top-subtab ${t.id === activeId ? "active" : ""}" data-subtab="${t.id}" role="tab">${escapeHtml(t.label)}</button>`
      )
      .join("");
    wrap.querySelectorAll(".top-subtab").forEach((btn) => {
      btn.addEventListener("click", () => navigate(currentDomain, btn.dataset.subtab));
    });
  }

  async function navigate(domain, subtab = null, opts = {}) {
    if (window.AE && window.AE.lab && typeof window.AE.lab.abortAllStreams === "function") {
      window.AE.lab.abortAllStreams();
    }
    await flushPendingNotes();
    if (!DOMAIN_SUBTABS[domain]) domain = "learn";
    currentDomain = domain;
    if (subtab && DOMAIN_SUBTABS[domain].some((t) => t.id === subtab)) {
      currentSubtab[domain] = subtab;
    }
    const activeSub = currentSubtab[domain];

    $$(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.domain === domain));
    $$(".domain-view").forEach((v) => v.classList.toggle("active", v.id === `domain-${domain}`));
    const domainEl = $(`#domain-${domain}`);
    if (domainEl) {
      domainEl.querySelectorAll(".subview").forEach((sv) => {
        sv.classList.toggle("active", sv.id === `sub-${domain}-${activeSub}`);
      });
    }

    renderTopbarSubtabs();

    if (domain === "learn") {
      if (activeSub === "today") renderToday();
      else if (activeSub === "reader") {
        if (opts.readingId) currentReaderItem = { type: "builtin", id: opts.readingId };
        renderReader();
      } else if (activeSub === "handbook") {
        renderHandbook();
        renderBookmarks();
      }
    } else if (domain === "quiz" && window.AE.quiz) {
      window.AE.quiz.renderSubtab(activeSub, opts);
    } else if (domain === "lab" && window.AE.lab) {
      window.AE.lab.renderSubtab(activeSub, opts);
    } else if (domain === "share" && window.AE.share) {
      window.AE.share.renderSubtab(activeSub, opts);
    }
  }

  // ==================== Auto-Save Notes (Zero Race / IME-Safe) ====================
  function scheduleNoteSave(dayId, notes, deliverableLink) {
    if (pendingNoteSave) {
      clearTimeout(pendingNoteSave.timer);
      if (pendingNoteSave.dayId !== dayId) {
        const prev = pendingNoteSave;
        pendingNoteSave = null;
        commitNoteSave(prev.dayId, prev.notes, prev.deliverableLink);
      }
    }
    const ind = $("#note-save-status");
    const immInd = $("#imm-note-status");
    if (ind) ind.textContent = "保存中...";
    if (immInd) immInd.textContent = "保存中...";

    const timer = setTimeout(() => {
      pendingNoteSave = null;
      commitNoteSave(dayId, notes, deliverableLink);
    }, 550);
    pendingNoteSave = { timer, dayId, notes, deliverableLink };
  }

  async function flushPendingNotes() {
    if (!pendingNoteSave) return;
    const { timer, dayId, notes, deliverableLink } = pendingNoteSave;
    clearTimeout(timer);
    pendingNoteSave = null;
    await commitNoteSave(dayId, notes, deliverableLink);
  }

  async function commitNoteSave(dayId, notes, deliverableLink) {
    const seq = (dayReqSeq.get(dayId) || 0) + 1;
    dayReqSeq.set(dayId, seq);
    try {
      const res = await api(`/api/days/${dayId}`, "PATCH", { notes, deliverable_link: deliverableLink });
      if (dayReqSeq.get(dayId) !== seq) return;
      appData.state = res.state;
      appData.streak = res.streak;
      const syncEl = $("#sync-text");
      if (syncEl) syncEl.textContent = `已同步 · ${(res.state.updated_at || "").slice(11, 16) || "刚刚"}`;
      const ind = $("#note-save-status");
      const immInd = $("#imm-note-status");
      if (ind) ind.textContent = "已自动保存";
      if (immInd) immInd.textContent = "已同步";
    } catch (err) {
      showToast(`保存失败：${err.message}`);
    }
  }

  // ==================== Sidebar & Topbar Status ====================
  function renderShellStatus() {
    const daysState = appData.state.days;
    const doneCount = appData.days.filter((d) => daysState[d.id].status === "done").length;
    const total = appData.days.length;
    const pct = Math.round((doneCount / total) * 100);

    $("#overall-fraction").textContent = `${doneCount} / ${total}`;
    $("#overall-bar").style.width = `${pct}%`;
    $("#streak-text").textContent = `连续打卡 ${appData.streak} 天`;

    const activeDay = appData.days.find((d) => d.id === currentDayId) || appData.days[0];
    $("#nav-active-day").textContent = activeDay.week_day;

    const wrongCnt = appData.quiz_summary?.wrong_count || 0;
    $("#nav-quiz-badge").textContent = wrongCnt > 0 ? `${wrongCnt} 错题` : "66 题";

    const trCnt = appData.lab_stats?.traces_count || 0;
    $("#nav-lab-badge").textContent = `${trCnt} 条记录`;

    const totalFiles = appData.days.reduce((acc, d) => acc + ((daysState[d.id].attachments || []).length), 0);
    $("#nav-files-count").textContent = `${totalFiles} 份`;

    const pushCount = appData.days.filter((d) => ["blocked", "in_progress", "mvp"].includes(daysState[d.id].status)).length;
    $("#drawer-badge-count").textContent = pushCount;
    $("#sync-text").textContent = `已同步 · ${(appData.state.updated_at || "").slice(11, 16) || "刚刚"}`;

    // Workspace selector
    const wsSel = $("#sidebar-ws-select");
    const wsItems = appData.workspaces?.items || [];
    wsSel.innerHTML = wsItems
      .map((w) => `<option value="${escapeHtml(w.id)}" ${w.id === appData.active_workspace ? "selected" : ""}>${escapeHtml(w.name)}</option>`)
      .join("");
  }

  // ==================== DOMAIN 1.1: 今日学习 ====================
  function setStep(stepNum) {
    currentStep = stepNum;
    $$(".step-tab").forEach((b) => b.classList.toggle("active", Number(b.dataset.step) === stepNum));
    $$(".step-panel").forEach((p) => p.classList.toggle("active", p.id === `panel-step-${stepNum}`));
  }

  function renderToday() {
    const day = appData.days.find((d) => d.id === currentDayId) || appData.days[0];
    const st = appData.state.days[day.id];
    const stage = appData.stages.find((s) => s.id === day.stage);
    const meta = STATUS_META[st.status] || STATUS_META.todo;
    const prof = appData.state.profile || {};
    const readSet = new Set(appData.state.read_chapters || []);

    $("#setup-strip").style.display = !prof.stack && !prof.scenario ? "flex" : "none";
    $("#day-breadcrumb").textContent = `${day.week_day} · ${stage.name.split("·")[0].trim()} · 约 ${day.minutes} 分钟`;
    $("#day-title").textContent = day.title;
    $("#day-deliverable-line").textContent = `今日目标：${day.deliverable}`;

    const badge = $("#day-status-badge");
    badge.className = `status-badge ${meta.cls}`;
    badge.textContent = meta.label;

    $("#btn-prev-day").disabled = day.day_num <= 1;
    $("#btn-next-day").disabled = day.day_num >= appData.days.length;

    const doneSubs = st.completed_subtasks.length;
    const totalSubs = day.subtasks.length;
    $("#step2-mini").textContent = `${doneSubs}/${totalSubs}`;
    $("#tab-step-2").classList.toggle("step-done", doneSubs === totalSubs && totalSubs > 0);
    $("#tab-step-3").classList.toggle("step-done", st.status === "done");

    // Step 1: readings
    const readings = (day.reading_ids || [])
      .map((rid) => appData.whitepaper_readings.find((r) => r.id === rid))
      .filter(Boolean);
    $("#today-reading-list").innerHTML = readings
      .map((r) => {
        const isRead = readSet.has(r.id);
        return `
          <div class="reading-row">
            <div class="reading-row-left">
              <div class="reading-row-title">${escapeHtml(r.title)} ${isRead ? '<span class="status-badge status-done" style="margin-left:6px;font-size:11px;">已精读</span>' : ""}</div>
              <div class="reading-row-sub">${escapeHtml(r.code)} · ${escapeHtml(r.source_label)} · 约 ${r.reading_minutes} 分钟</div>
            </div>
            <div class="reading-row-actions">
              <button type="button" class="btn btn-primary btn-xs" data-read-struct="${escapeHtml(r.id)}">结构化精读</button>
              <button type="button" class="btn btn-ghost btn-xs" data-full-read="${escapeHtml(r.id)}">全屏沉浸</button>
              ${r.source_url ? `<button type="button" class="btn btn-ghost btn-xs" data-full-web="${escapeHtml(r.id)}">原网页</button>` : ""}
            </div>
          </div>
        `;
      })
      .join("");

    $("#today-reading-list").querySelectorAll("[data-read-struct]").forEach((btn) => {
      btn.addEventListener("click", () => navigate("learn", "reader", { readingId: btn.dataset.readStruct }));
    });
    $("#today-reading-list").querySelectorAll("[data-full-read]").forEach((btn) => {
      btn.addEventListener("click", () => openImmersiveReading(btn.dataset.fullRead, "article"));
    });
    $("#today-reading-list").querySelectorAll("[data-full-web]").forEach((btn) => {
      btn.addEventListener("click", () => openImmersiveReading(btn.dataset.fullWeb, "web"));
    });

    $("#theory-list").innerHTML = day.theory_points.map((pt) => `<li>${formatInline(pt)}</li>`).join("");

    // Step 2: Lab Workbench linkage + subtasks + code
    const labAct = day.lab_action || { tab: "sandbox", label: "去内置实操台跑今日实验", hint: "零 Key 离线跑通全流程" };
    $("#today-lab-label").textContent = labAct.label;
    $("#today-lab-hint").textContent = labAct.hint;
    $("#btn-go-today-lab").onclick = () => navigate("lab", labAct.tab);

    $("#subtask-counter").textContent = `${doneSubs} / ${totalSubs} 已完成`;
    $("#subtask-list").innerHTML = day.subtasks
      .map((sub) => {
        const checked = st.completed_subtasks.includes(sub.id);
        return `
          <label class="subtask-item ${checked ? "checked" : ""}">
            <input type="checkbox" data-sub-id="${escapeHtml(sub.id)}" ${checked ? "checked" : ""} />
            <span class="subtask-text">${formatInline(sub.text)}</span>
          </label>
        `;
      })
      .join("");

    $("#subtask-list").querySelectorAll('input[type="checkbox"]').forEach((cb) => {
      cb.addEventListener("change", async () => {
        const checkedIds = $$('#subtask-list input[type="checkbox"]:checked').map((x) => x.dataset.subId);
        await patchDay(day.id, { completed_subtasks: checkedIds });
      });
    });

    if (day.code_snippet) {
      $("#code-section").style.display = "block";
      $("#code-title").textContent = day.code_title || "参考代码 / 命令";
      $("#code-content").textContent = day.code_snippet;
    } else {
      $("#code-section").style.display = "none";
    }
    $("#day-push-hint").textContent = day.push_hint;
    $("#day-mvp").textContent = day.mvp_15min;

    // Step 3: Closure strip (Quiz + Lab) + Notes + Uploads
    $("#today-done-banner").style.display = st.status === "done" ? "flex" : "none";
    const dailyBest = appData.quiz_summary?.daily_best?.[day.id];
    $("#today-quiz-status").textContent = dailyBest
      ? `${dailyBest.score_pct}%（${dailyBest.correct}/${dailyBest.total} · ${dailyBest.passed ? "已通过 ✅" : "待巩固"}）`
      : "今日尚未作答（3–5 题）";
    const ls = appData.lab_stats || {};
    $("#today-lab-snapshot").textContent = `${ls.traces_count || 0} 条记录 · ${ls.experiments_count || 0} 次评测 · ${ls.gate_runs_count || 0} 次把关`;

    $("#input-notes").value = st.notes || "";
    $("#note-preview-box").innerHTML = st.notes
      ? renderSimpleMarkdown(st.notes)
      : `<span class="muted-text">暂无笔记内容</span>`;
    $("#input-deliverable-link").value = st.deliverable_link || "";
    $("#note-save-status").textContent = "自动保存";

    renderDayAttachments(day.id, st.attachments || []);

    const bBox = $("#blocker-box");
    $("#input-blocker").value = st.blocker_reason || "";
    bBox.style.display = st.status === "blocked" ? "block" : "none";
    renderShellStatus();
  }

  function renderDayAttachments(dayId, attachments) {
    const list = $("#day-attachment-list");
    if (!attachments.length) {
      list.innerHTML = "";
      return;
    }
    list.innerHTML = attachments
      .map(
        (f) => `
        <div class="attachment-item">
          <div class="att-left">
            <div>
              <div class="att-name">${escapeHtml(f.original_name)}</div>
              <div class="att-meta">${formatBytes(f.size)} · ${escapeHtml(f.uploaded_at || "")}</div>
            </div>
          </div>
          <div class="att-actions">
            <button type="button" class="btn btn-subtle btn-xs" data-preview-id="${escapeHtml(f.id)}">查看</button>
            <a class="btn btn-ghost btn-xs" href="${escapeHtml(f.url)}?download=1&name=${encodeURIComponent(f.original_name)}">下载</a>
            <button type="button" class="btn btn-danger-outline btn-xs" data-del-id="${escapeHtml(f.id)}">删除</button>
          </div>
        </div>
      `
      )
      .join("");

    list.querySelectorAll("[data-preview-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const fileObj = attachments.find((a) => a.id === btn.dataset.previewId);
        if (fileObj) openFilePreview(fileObj);
      });
    });
    list.querySelectorAll("[data-del-id]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          const res = await api(`/api/days/${dayId}/files/${btn.dataset.delId}`, "DELETE");
          appData.state = res.state;
          showToast("已删除文件");
          renderToday();
        } catch (err) {
          showToast(`删除失败：${err.message}`);
        }
      });
    });
  }

  async function patchDay(dayId, payload, toastMsg = null) {
    await flushPendingNotes();
    const seq = (dayReqSeq.get(dayId) || 0) + 1;
    dayReqSeq.set(dayId, seq);
    try {
      const res = await api(`/api/days/${dayId}`, "PATCH", payload);
      if (dayReqSeq.get(dayId) !== seq) return;
      appData.state = res.state;
      appData.streak = res.streak;
      renderToday();
      if (toastMsg) showToast(toastMsg);
    } catch (err) {
      showToast(`保存失败：${err.message}`);
    }
  }

  // ==================== DOMAIN 1.2: 结构化白皮书精读 + 交互计算器 ====================
  function comb(n, k) {
    if (k < 0 || k > n) return 0;
    if (k === 0 || k === n) return 1;
    k = Math.min(k, n - k);
    let res = 1;
    for (let i = 1; i <= k; i++) res = (res * (n - k + i)) / i;
    return res;
  }

  function renderPassKWidgetHtml() {
    return `
      <div class="widget-box" id="widget-passk">
        <div class="widget-head">
          <div class="widget-title">交互计算器：pass@k vs pass^k 与小样本 Wilson 95% 置信区间</div>
          <span class="status-badge status-purple">实时计算</span>
        </div>
        <div class="widget-sliders">
          <div class="slider-item">
            <label>单次成功率 p <strong id="pk-p-val">85%</strong></label>
            <input type="range" id="pk-p" min="10" max="99" value="85" />
          </div>
          <div class="slider-item">
            <label>采样次数 n（≥ k） <strong id="pk-n-val">5</strong></label>
            <input type="range" id="pk-n" min="1" max="10" value="5" />
          </div>
          <div class="slider-item">
            <label>连续/尝试窗口 k <strong id="pk-k-val">3</strong></label>
            <input type="range" id="pk-k" min="1" max="5" value="3" />
          </div>
          <div class="slider-item">
            <label>评测集规模 N <strong id="pk-N-val">50 条</strong></label>
            <input type="range" id="pk-N" min="10" max="300" step="10" value="50" />
          </div>
        </div>
        <div class="widget-kpis">
          <div class="kpi-mini"><div class="kpi-mini-label">无偏 pass@k（上限）</div><div class="kpi-mini-val" id="pk-out-at">-</div></div>
          <div class="kpi-mini"><div class="kpi-mini-label">生产 pass^k（稳定底线）</div><div class="kpi-mini-val" id="pk-out-pow">-</div></div>
          <div class="kpi-mini"><div class="kpi-mini-label">Wilson 95% CI</div><div class="kpi-mini-val" id="pk-out-ci" style="font-size:14.5px;">-</div></div>
          <div class="kpi-mini"><div class="kpi-mini-label">单侧误差半宽</div><div class="kpi-mini-val" id="pk-out-hw">-</div></div>
        </div>
        <div class="widget-note" id="pk-note"></div>
      </div>
    `;
  }

  function bindPassKWidget(container) {
    const pEl = container.querySelector("#pk-p");
    const nEl = container.querySelector("#pk-n");
    const kEl = container.querySelector("#pk-k");
    const NEl = container.querySelector("#pk-N");
    if (!pEl) return;

    const recalc = () => {
      const p = Number(pEl.value) / 100;
      let k = Number(kEl.value);
      let n = Math.max(k, Number(nEl.value));
      nEl.value = String(n);
      const N = Number(NEl.value);

      container.querySelector("#pk-p-val").textContent = `${Math.round(p * 100)}%`;
      container.querySelector("#pk-n-val").textContent = String(n);
      container.querySelector("#pk-k-val").textContent = String(k);
      container.querySelector("#pk-N-val").textContent = `${N} 条`;

      const c = Math.round(p * n);
      const passAt = n - c < k ? 1.0 : 1.0 - comb(n - c, k) / comb(n, k);
      const passPow = Math.pow(p, k);

      const z = 1.959964;
      const denom = 1 + (z * z) / N;
      const center = (p + (z * z) / (2 * N)) / denom;
      const margin = (z * Math.sqrt((p * (1 - p) + (z * z) / (4 * N)) / N)) / denom;
      const lo = Math.max(0, center - margin);
      const hi = Math.min(1, center + margin);

      container.querySelector("#pk-out-at").textContent = `${(passAt * 100).toFixed(1)}%`;
      const powEl = container.querySelector("#pk-out-pow");
      powEl.textContent = `${(passPow * 100).toFixed(1)}%`;
      powEl.style.color = passPow >= 0.85 ? "var(--success-text)" : "var(--danger-text)";
      container.querySelector("#pk-out-ci").textContent = `[${(lo * 100).toFixed(1)}%, ${(hi * 100).toFixed(1)}%]`;
      container.querySelector("#pk-out-hw").textContent = `±${(margin * 100).toFixed(1)}%`;

      container.querySelector("#pk-note").textContent =
        `解读：单次 ${Math.round(p * 100)}% 时，连续 ${k} 次稳定的 pass^${k} 为 ${(passPow * 100).toFixed(1)}%` +
        `${passPow >= 0.85 ? "（满足 ≥85% 生产门禁）" : "（低于 85% 生产门禁！需把单次提升至 " + (Math.pow(0.85, 1 / k) * 100).toFixed(1) + "%）"}；` +
        `在 ${N} 条样本下 95% 置信误差半宽 ±${(margin * 100).toFixed(1)}%，微弱涨分必须做配对显著性检验。`;
    };

    [pEl, nEl, kEl, NEl].forEach((el) => el.addEventListener("input", recalc));
    recalc();
  }

  function renderConfusionWidgetHtml() {
    return `
      <div class="widget-box" id="widget-confusion">
        <div class="widget-head">
          <div class="widget-title">交互演练器：Judge 校准 2×2 混淆矩阵与 Cohen's Kappa</div>
          <div style="display:flex;gap:6px;">
            <button type="button" class="btn btn-ghost btn-xs" id="cm-preset-good">达标示例</button>
            <button type="button" class="btn btn-ghost btn-xs" id="cm-preset-paradox">触发不平衡悖论</button>
          </div>
        </div>
        <div class="cm-grid">
          <div class="cm-cell"><label>TP（人过 · 裁判过）</label><input type="number" id="cm-tp" min="0" value="18" /></div>
          <div class="cm-cell"><label>FP（人挂 · 裁判过/误放行）</label><input type="number" id="cm-fp" min="0" value="2" /></div>
          <div class="cm-cell"><label>FN（人过 · 裁判挂/误杀）</label><input type="number" id="cm-fn" min="0" value="2" /></div>
          <div class="cm-cell"><label>TN（人挂 · 裁判挂）</label><input type="number" id="cm-tn" min="0" value="18" /></div>
        </div>
        <div class="widget-kpis">
          <div class="kpi-mini"><div class="kpi-mini-label">一致率 Agreement</div><div class="kpi-mini-val" id="cm-out-acc">-</div></div>
          <div class="kpi-mini"><div class="kpi-mini-label">Cohen's Kappa</div><div class="kpi-mini-val" id="cm-out-kappa">-</div></div>
          <div class="kpi-mini"><div class="kpi-mini-label">Precision / Recall</div><div class="kpi-mini-val" id="cm-out-pr" style="font-size:15px;">-</div></div>
          <div class="kpi-mini"><div class="kpi-mini-label">F1-Score</div><div class="kpi-mini-val" id="cm-out-f1">-</div></div>
        </div>
        <div class="widget-note" id="cm-note"></div>
      </div>
    `;
  }

  function bindConfusionWidget(container) {
    const tpEl = container.querySelector("#cm-tp");
    const fpEl = container.querySelector("#cm-fp");
    const fnEl = container.querySelector("#cm-fn");
    const tnEl = container.querySelector("#cm-tn");
    if (!tpEl) return;

    const recalc = () => {
      const tp = Math.max(0, Number(tpEl.value) || 0);
      const fp = Math.max(0, Number(fpEl.value) || 0);
      const fn = Math.max(0, Number(fnEl.value) || 0);
      const tn = Math.max(0, Number(tnEl.value) || 0);
      const n = tp + fp + fn + tn;
      if (!n) return;

      const po = (tp + tn) / n;
      const pe = ((tp + fp) * (tp + fn) + (tn + fn) * (tn + fp)) / (n * n);
      const kappa = Math.abs(1 - pe) > 1e-12 ? (po - pe) / (1 - pe) : 0;
      const prec = tp + fp ? tp / (tp + fp) : 0;
      const rec = tp + fn ? tp / (tp + fn) : 0;
      const f1 = prec + rec ? (2 * prec * rec) / (prec + rec) : 0;
      const posRatio = (tp + fn) / n;

      container.querySelector("#cm-out-acc").textContent = `${(po * 100).toFixed(1)}%`;
      const kEl = container.querySelector("#cm-out-kappa");
      kEl.textContent = kappa.toFixed(3);
      kEl.style.color = kappa >= 0.8 ? "var(--success-text)" : "var(--danger-text)";
      container.querySelector("#cm-out-pr").textContent = `${(prec * 100).toFixed(0)}% / ${(rec * 100).toFixed(0)}%`;
      container.querySelector("#cm-out-f1").textContent = `${(f1 * 100).toFixed(1)}%`;

      const noteEl = container.querySelector("#cm-note");
      if (posRatio >= 0.85 || posRatio <= 0.15) {
        noteEl.innerHTML = `<strong style="color:var(--warning-text);">⚠️ 检测到类别不平衡悖论：</strong>人工样本正例占比 ${(posRatio * 100).toFixed(1)}%。即使一致率高达 ${(po * 100).toFixed(1)}%，Cohen's Kappa 仍可能骤降至 ${kappa.toFixed(3)}！请务必按高分/边界/低分分层抽样。`;
      } else if (po >= 0.85 && kappa >= 0.8) {
        noteEl.innerHTML = `<strong style="color:var(--success-text);">✅ 校准达标：</strong>Agreement ${(po * 100).toFixed(1)}% ≥ 85% 且 Kappa ${kappa.toFixed(3)} ≥ 0.80，当前裁判量具可投入批量离线实验。`;
      } else {
        noteEl.innerHTML = `<strong style="color:var(--danger-text);">❌ 尚未达标：</strong>优先检查 FP=${fp}（裁判误放行坏答案）与 FN=${fn}（裁判误杀好答案），迭代 Binary Rubric 并补写反例 Few-shot 后重测。`;
      }
    };

    [tpEl, fpEl, fnEl, tnEl].forEach((el) => el.addEventListener("input", recalc));
    container.querySelector("#cm-preset-good").addEventListener("click", () => {
      tpEl.value = 18; fpEl.value = 2; fnEl.value = 2; tnEl.value = 18;
      recalc();
    });
    container.querySelector("#cm-preset-paradox").addEventListener("click", () => {
      tpEl.value = 47; fpEl.value = 2; fnEl.value = 1; tnEl.value = 0;
      recalc();
    });
    recalc();
  }

  function renderStructuredChapterHtml(r) {
    let html = "";
    if (r.core_conclusions && r.core_conclusions.length) {
      html += `<div class="conclusions-grid">${r.core_conclusions
        .map(
          (c) => `
          <div class="conclusion-card">
            <div class="conclusion-tag">${escapeHtml(c.tag)}</div>
            <div class="conclusion-title">${escapeHtml(c.title)}</div>
            <div class="conclusion-body">${escapeHtml(c.body)}</div>
          </div>`
        )
        .join("")}</div>`;
    }
    if (r.flow_diagram && r.flow_diagram.steps) {
      html += `
        <div class="flow-box">
          <div class="flow-title">📐 ${escapeHtml(r.flow_diagram.title)}</div>
          <div class="flow-steps">${r.flow_diagram.steps
            .map(
              (s) => `
              <div class="flow-node">
                <div class="flow-node-title">${escapeHtml(s.node)}</div>
                <div class="flow-node-desc">${escapeHtml(s.desc)}</div>
              </div>`
            )
            .join("")}</div>
        </div>
      `;
    }
    if (r.key_formulas && r.key_formulas.length) {
      html += `<div class="formula-list">${r.key_formulas
        .map(
          (f) => `
          <div class="formula-card">
            <div class="formula-name">${escapeHtml(f.name)}</div>
            <div class="formula-expr">${escapeHtml(f.formula)}</div>
            <div class="formula-meta">${escapeHtml(f.meaning)} · <strong>示例：</strong>${escapeHtml(f.example)}</div>
          </div>`
        )
        .join("")}</div>`;
    }
    html += renderSimpleMarkdown(r.content);
    if (r.pitfall_comparisons && r.pitfall_comparisons.length) {
      html += `<h3>常见误区 vs 企业级正解</h3><div class="pitfall-list">${r.pitfall_comparisons
        .map(
          (p) => `
          <div class="pitfall-row">
            <div class="pitfall-wrong"><strong>常见误区：</strong>${formatInline(p.wrong)}</div>
            <div class="pitfall-right"><strong>工程正解：</strong>${formatInline(p.right)}</div>
            <div class="pitfall-why">原因剖析：${formatInline(p.why)}</div>
          </div>`
        )
        .join("")}</div>`;
    }
    if ((r.widgets || []).includes("pass_k_calc")) html += renderPassKWidgetHtml();
    if ((r.widgets || []).includes("confusion_calc")) html += renderConfusionWidgetHtml();
    return html;
  }

  function renderReader() {
    const readSet = new Set(appData.state.read_chapters || []);
    $("#reader-layout").classList.toggle("toc-collapsed", readerTocCollapsed);
    $("#btn-toggle-toc").textContent = readerTocCollapsed ? "展开目录" : "收起目录";

    $("#toc-builtin-list").innerHTML = appData.whitepaper_readings
      .map(
        (r) => `
        <button type="button" class="toc-item ${currentReaderItem.type === "builtin" && currentReaderItem.id === r.id ? "active" : ""}" data-rid="${escapeHtml(r.id)}">
          <span class="toc-item-code"><span>${escapeHtml(r.code)}</span><span>${readSet.has(r.id) ? "✅" : ""}</span></span>
          <span class="toc-item-title">${escapeHtml(r.title)}</span>
        </button>`
      )
      .join("");

    $("#toc-builtin-list").querySelectorAll(".toc-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        currentReaderItem = { type: "builtin", id: btn.dataset.rid };
        renderReader();
      });
    });

    const uploaded = appData.state.library_files || [];
    $("#toc-uploaded-list").innerHTML = uploaded.length
      ? uploaded
          .map(
            (f) => `
            <button type="button" class="toc-item ${currentReaderItem.type === "upload" && currentReaderItem.id === f.id ? "active" : ""}" data-fid="${escapeHtml(f.id)}">
              <span class="toc-item-code">${escapeHtml(f.ext.toUpperCase())} · ${formatBytes(f.size)}</span>
              <span class="toc-item-title">${escapeHtml(f.original_name)}</span>
            </button>`
          )
          .join("")
      : `<div class="muted-text" style="padding:8px;font-size:12px;">可上传白皮书 PDF 在站内翻页阅读</div>`;

    $("#toc-uploaded-list").querySelectorAll(".toc-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        currentReaderItem = { type: "upload", id: btn.dataset.fid };
        renderReader();
      });
    });

    renderReaderStage();
  }

  function renderReaderStage() {
    clearTimeout(iframeTimeoutTimer);
    const metaEl = $("#reader-meta");
    const titleEl = $("#reader-title");
    const actionsEl = $("#reader-actions");
    const bodyEl = $("#reader-body");
    const readSet = new Set(appData.state.read_chapters || []);

    if (currentReaderItem.type === "builtin") {
      const r = appData.whitepaper_readings.find((x) => x.id === currentReaderItem.id) || appData.whitepaper_readings[0];
      const isRead = readSet.has(r.id);
      metaEl.textContent = `${r.code} · ${r.source_label} · 约 ${r.reading_minutes} 分钟`;
      titleEl.textContent = r.title;
      actionsEl.innerHTML = `
        <button type="button" class="btn ${isRead ? "btn-subtle" : "btn-success"} btn-xs" id="btn-mark-chapter-read">
          ${isRead ? "✅ 已完成本章精读" : "✓ 读完本章（同步今日步骤 1）"}
        </button>
        <button type="button" class="btn btn-primary btn-xs" id="btn-reader-imm-art">全屏精读</button>
        ${r.source_url ? `<button type="button" class="btn btn-ghost btn-xs" id="btn-reader-embed">尝试嵌入官方原网页</button>` : ""}
        ${r.source_url ? `<a class="btn btn-ghost btn-xs" href="${escapeHtml(r.source_url)}" target="_blank" rel="noopener">新标签打开 ↗</a>` : ""}
      `;
      bodyEl.innerHTML = renderStructuredChapterHtml(r);
      bindPassKWidget(bodyEl);
      bindConfusionWidget(bodyEl);

      $("#btn-mark-chapter-read").addEventListener("click", async () => {
        try {
          const res = await api(`/api/readings/${r.id}/complete`, "POST", { day_id: currentDayId });
          appData.state = res.state;
          showToast(`已标记「${r.code}」精读完成并同步进度 ✅`);
          renderReader();
          renderShellStatus();
        } catch (err) {
          showToast(`标记失败：${err.message}`);
        }
      });
      $("#btn-reader-imm-art").addEventListener("click", () => openImmersiveReading(r.id, "article"));
      const embedBtn = $("#btn-reader-embed");
      if (embedBtn) {
        embedBtn.addEventListener("click", () => {
          bodyEl.innerHTML = `
            <div class="iframe-notice" id="iframe-fallback-banner">
              <span>正在尝试加载官方原网页 <code>${escapeHtml(r.source_url)}</code>（若目标站点启用了 X-Frame-Options/CSP 防嵌套导致白屏，请立即切回离线结构化精读）</span>
              <div style="display:flex;gap:6px;">
                <a class="btn btn-primary btn-xs" href="${escapeHtml(r.source_url)}" target="_blank" rel="noopener">新标签打开 ↗</a>
                <button type="button" class="btn btn-ghost btn-xs" id="btn-back-struct">切回离线精读</button>
              </div>
            </div>
            <iframe class="embedded-frame embedded-frame-tall" id="reader-web-iframe" src="${escapeHtml(r.source_url)}" referrerpolicy="no-referrer"></iframe>
          `;
          $("#btn-back-struct").addEventListener("click", renderReaderStage);
          let loaded = false;
          const iframe = $("#reader-web-iframe");
          iframe.addEventListener("load", () => { loaded = true; });
          iframeTimeoutTimer = setTimeout(() => {
            const b = $("#iframe-fallback-banner");
            if (b && !loaded) {
              b.style.background = "var(--warning-soft)";
              b.style.color = "var(--warning-text)";
            }
          }, 4500);
        });
      }
      return;
    }

    if (currentReaderItem.type === "upload") {
      const f = (appData.state.library_files || []).find((x) => x.id === currentReaderItem.id);
      if (!f) {
        currentReaderItem = { type: "builtin", id: "wp_01" };
        renderReaderStage();
        return;
      }
      metaEl.textContent = `本地上传 · ${f.ext.toUpperCase()} · ${formatBytes(f.size)}`;
      titleEl.textContent = f.original_name;
      actionsEl.innerHTML = `
        <button type="button" class="btn btn-primary btn-xs" id="btn-reader-imm-file">全屏阅读</button>
        <a class="btn btn-ghost btn-xs" href="${escapeHtml(f.url)}?download=1&name=${encodeURIComponent(f.original_name)}">下载</a>
        <button type="button" class="btn btn-danger-outline btn-xs" id="btn-reader-del-file">删除</button>
      `;
      $("#btn-reader-imm-file").addEventListener("click", () => openImmersiveUploadedFile(f));
      $("#btn-reader-del-file").addEventListener("click", async () => {
        try {
          const res = await api(`/api/library/files/${f.id}`, "DELETE");
          appData.state = res.state;
          currentReaderItem = { type: "builtin", id: "wp_01" };
          showToast("已删除文档");
          renderReader();
        } catch (err) {
          showToast(`删除失败：${err.message}`);
        }
      });

      if (f.preview_kind === "pdf") {
        bodyEl.innerHTML = `<iframe class="embedded-frame embedded-frame-tall" src="${escapeHtml(f.url)}"></iframe>`;
      } else if (f.preview_kind === "image") {
        bodyEl.innerHTML = `<img class="preview-img" src="${escapeHtml(f.url)}" alt="${escapeHtml(f.original_name)}" />`;
      } else if (f.preview_kind === "text") {
        bodyEl.innerHTML = `<p class="muted-text">加载文本中...</p>`;
        fetch(f.url)
          .then((r) => r.text())
          .then((txt) => {
            bodyEl.innerHTML =
              f.ext === ".md" || f.ext === ".markdown"
                ? renderSimpleMarkdown(txt)
                : `<pre class="code-block"><code>${escapeHtml(txt)}</code></pre>`;
          })
          .catch(() => { bodyEl.innerHTML = `<p class="muted-text">读取失败</p>`; });
      } else {
        bodyEl.innerHTML = `<iframe class="embedded-frame" sandbox src="${escapeHtml(f.url)}"></iframe>`;
      }
    }
  }

  // ==================== Full-Viewport Immersive Reader ====================
  function openImmersiveReading(readingId, mode = "article") {
    const r = appData.whitepaper_readings.find((x) => x.id === readingId);
    if (!r) return;
    immersiveState = { kind: "reading", reading: r, mode };
    renderImmersiveOverlay();
  }

  function openImmersiveUploadedFile(fileObj) {
    immersiveState = { kind: "file", file: fileObj };
    renderImmersiveOverlay();
  }

  function openImmersiveBookmark(title, url) {
    immersiveState = { kind: "bookmark", title, url };
    renderImmersiveOverlay();
  }

  function renderImmersiveOverlay() {
    if (!immersiveState) return;
    const overlay = $("#immersive-overlay");
    const badgeEl = $("#imm-badge");
    const titleEl = $("#imm-title");
    const switchBtn = $("#btn-imm-switch-mode");
    const extBtn = $("#btn-imm-ext");
    const contentEl = $("#imm-content");

    const activeDay = appData.days.find((d) => d.id === currentDayId) || appData.days[0];
    $("#imm-notes-day-label").textContent = `${activeDay.week_day} 笔记`;
    $("#imm-notes-input").value = appData.state.days[activeDay.id].notes || "";
    $("#imm-note-status").textContent = "已同步";

    if (immersiveState.kind === "reading") {
      const r = immersiveState.reading;
      const isWeb = immersiveState.mode === "web" && Boolean(r.source_url);
      badgeEl.textContent = isWeb ? "原网页" : r.code;
      titleEl.textContent = r.title;
      switchBtn.style.display = r.source_url ? "inline-flex" : "none";
      switchBtn.textContent = isWeb ? "切回离线精读" : "切换原网页";
      extBtn.style.display = r.source_url ? "inline-flex" : "none";
      if (r.source_url) extBtn.href = r.source_url;

      if (isWeb) {
        contentEl.innerHTML = `<iframe src="${escapeHtml(r.source_url)}" referrerpolicy="no-referrer"></iframe>`;
      } else {
        contentEl.innerHTML = `<div class="imm-article-wrap md-body"><h1>${escapeHtml(r.title)}</h1><p class="muted-text" style="margin-bottom:18px;">${escapeHtml(r.source_label)} · 约 ${r.reading_minutes} 分钟</p>${renderStructuredChapterHtml(r)}</div>`;
        bindPassKWidget(contentEl);
        bindConfusionWidget(contentEl);
      }
    } else if (immersiveState.kind === "file") {
      const f = immersiveState.file;
      badgeEl.textContent = f.ext.toUpperCase();
      titleEl.textContent = f.original_name;
      switchBtn.style.display = "none";
      extBtn.style.display = "inline-flex";
      extBtn.href = `${f.url}?download=1&name=${encodeURIComponent(f.original_name)}`;
      extBtn.textContent = "下载";
      if (f.preview_kind === "pdf") {
        contentEl.innerHTML = `<iframe src="${escapeHtml(f.url)}"></iframe>`;
      } else if (f.preview_kind === "image") {
        contentEl.innerHTML = `<div class="imm-article-wrap" style="text-align:center;"><img class="preview-img" src="${escapeHtml(f.url)}" alt="${escapeHtml(f.original_name)}" /></div>`;
      } else {
        contentEl.innerHTML = `<div class="imm-article-wrap"><p class="muted-text">加载中...</p></div>`;
        fetch(f.url).then((r) => r.text()).then((t) => {
          contentEl.innerHTML = `<div class="imm-article-wrap md-body"><pre class="code-block"><code>${escapeHtml(t)}</code></pre></div>`;
        });
      }
    } else if (immersiveState.kind === "bookmark") {
      badgeEl.textContent = "网页";
      titleEl.textContent = immersiveState.title;
      switchBtn.style.display = "none";
      extBtn.style.display = "inline-flex";
      extBtn.href = immersiveState.url;
      extBtn.textContent = "新标签 ↗";
      contentEl.innerHTML = `<iframe src="${escapeHtml(immersiveState.url)}" referrerpolicy="no-referrer"></iframe>`;
    }

    overlay.style.display = "flex";
    document.body.style.overflow = "hidden";
  }

  async function closeImmersiveOverlay() {
    await flushPendingNotes();
    $("#immersive-overlay").style.display = "none";
    document.body.style.overflow = "";
    immersiveState = null;
    if (currentDomain === "learn" && currentSubtab.learn === "today") renderToday();
  }

  // ==================== DOMAIN 1.3: Handbook & Bookmarks ====================
  function renderHandbook() {
    const cats = ["全部", ...new Set(appData.handbook.map((h) => h.category))];
    $("#handbook-cats").innerHTML = cats
      .map((c) => `<button type="button" class="filter-pill ${c === handbookCat ? "active" : ""}" data-hcat="${escapeHtml(c)}">${escapeHtml(c)}</button>`)
      .join("");
    $("#handbook-cats").querySelectorAll(".filter-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        handbookCat = btn.dataset.hcat;
        renderHandbook();
      });
    });

    const kw = handbookSearch.trim().toLowerCase();
    const list = appData.handbook.filter((h) => {
      if (handbookCat !== "全部" && h.category !== handbookCat) return false;
      if (kw && !`${h.title} ${h.content} ${h.code_snippet || ""}`.toLowerCase().includes(kw)) return false;
      return true;
    });

    $("#handbook-grid").innerHTML = list.length
      ? list
          .map(
            (h) => `
            <div class="hb-card">
              <div class="hb-cat">${escapeHtml(h.category)}</div>
              <div class="hb-title">${escapeHtml(h.title)}</div>
              <div class="md-body">${renderSimpleMarkdown(h.content)}</div>
              ${
                h.code_snippet
                  ? `<div class="code-section" style="margin-top:12px;">
                       <div class="code-header">
                         <span class="code-title">${escapeHtml((h.code_lang || "code").toUpperCase())} 模板</span>
                         <button type="button" class="btn btn-ghost btn-xs" data-copy-hb="${escapeHtml(h.id)}">复制代码</button>
                       </div>
                       <pre class="code-block"><code>${escapeHtml(h.code_snippet)}</code></pre>
                     </div>`
                  : ""
              }
            </div>`
          )
          .join("")
      : `<div class="card muted-text">没有匹配的速查内容</div>`;

    $("#handbook-grid").querySelectorAll("[data-copy-hb]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sec = appData.handbook.find((h) => h.id === btn.dataset.copyHb);
        if (sec?.code_snippet) copyText(sec.code_snippet, "代码模板已复制");
      });
    });
  }

  function renderBookmarks() {
    const bms = appData.state.web_bookmarks || [];
    $("#bookmarks-grid").innerHTML = bms
      .map(
        (b) => `
        <div class="bm-card">
          <div class="bm-cat">${escapeHtml(b.category)}</div>
          <div class="bm-title">${escapeHtml(b.title)}</div>
          <div class="bm-url">${escapeHtml(b.url)}</div>
          <div class="bm-actions">
            <button type="button" class="btn btn-primary btn-xs" data-bm-full="${escapeHtml(b.id)}">站内全屏打开</button>
            <a class="btn btn-ghost btn-xs" href="${escapeHtml(b.url)}" target="_blank" rel="noopener">新标签 ↗</a>
            <button type="button" class="btn btn-danger-outline btn-xs" data-bm-del="${escapeHtml(b.id)}">删除</button>
          </div>
        </div>`
      )
      .join("");

    $("#bookmarks-grid").querySelectorAll("[data-bm-full]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const bm = bms.find((x) => x.id === btn.dataset.bmFull);
        if (bm) openImmersiveBookmark(bm.title, bm.url);
      });
    });
    $("#bookmarks-grid").querySelectorAll("[data-bm-del]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          const res = await api(`/api/library/bookmarks/${btn.dataset.bmDel}`, "DELETE");
          appData.state = res.state;
          showToast("已删除书签");
          renderBookmarks();
        } catch (err) {
          showToast(`删除失败：${err.message}`);
        }
      });
    });
  }

  // ==================== Drawer & Modals ====================
  function renderDrawer() {
    const daysState = appData.state.days;
    const priority = { blocked: 0, in_progress: 1, mvp: 2 };
    const items = appData.days
      .filter((d) => daysState[d.id].status in priority)
      .sort((a, b) => priority[daysState[a.id].status] - priority[daysState[b.id].status] || a.day_num - b.day_num);

    $("#push-queue").innerHTML = items.length
      ? items
          .map((d) => {
            const st = daysState[d.id];
            const meta = STATUS_META[st.status];
            return `
              <div class="push-item">
                <div class="push-item-head">
                  <span class="push-day">${escapeHtml(d.week_day)}</span>
                  <span class="status-badge ${meta.cls}">${meta.label}</span>
                </div>
                <div class="push-title">${escapeHtml(d.title)}</div>
                <div class="push-reason">${escapeHtml(st.blocker_reason || d.push_hint)}</div>
                <button type="button" class="btn btn-subtle btn-xs" data-jump-day="${escapeHtml(d.id)}">去推进 →</button>
              </div>`;
          })
          .join("")
      : `<div class="muted-text">当前无未完成或阻塞任务。</div>`;

    $("#push-queue").querySelectorAll("[data-jump-day]").forEach((btn) => {
      btn.addEventListener("click", () => {
        currentDayId = btn.dataset.jumpDay;
        setStep(1);
        $("#drawer-backdrop").style.display = "none";
        navigate("learn", "today");
      });
    });

    const logs = (appData.state.logs || []).slice(-18).reverse();
    $("#log-list").innerHTML = logs
      .map((l) => `<div class="log-entry"><span class="log-date">${escapeHtml(l.date)}</span>${escapeHtml(l.text)}</div>`)
      .join("");
  }

  function openPreviewModal(title, htmlContent, downloadUrl = null) {
    $("#preview-modal-title").textContent = title;
    const dl = $("#preview-download-link");
    if (downloadUrl) {
      dl.style.display = "inline-flex";
      dl.href = downloadUrl;
    } else {
      dl.style.display = "none";
    }
    $("#preview-modal-body").innerHTML = htmlContent;
    $("#preview-modal").style.display = "flex";
  }

  async function openFilePreview(fileObj) {
    const dlUrl = `${fileObj.url}?download=1&name=${encodeURIComponent(fileObj.original_name)}`;
    if (fileObj.preview_kind === "pdf") {
      openPreviewModal(fileObj.original_name, `<iframe class="embedded-frame" src="${escapeHtml(fileObj.url)}"></iframe>`, dlUrl);
    } else if (fileObj.preview_kind === "image") {
      openPreviewModal(fileObj.original_name, `<img class="preview-img" src="${escapeHtml(fileObj.url)}" alt="${escapeHtml(fileObj.original_name)}" />`, dlUrl);
    } else if (fileObj.preview_kind === "text") {
      openPreviewModal(fileObj.original_name, `<p class="muted-text">加载中...</p>`, dlUrl);
      try {
        const res = await fetch(fileObj.url);
        const txt = await res.text();
        $("#preview-modal-body").innerHTML =
          fileObj.ext === ".md" || fileObj.ext === ".markdown"
            ? `<div class="md-body">${renderSimpleMarkdown(txt)}</div>`
            : `<pre class="code-block"><code>${escapeHtml(txt)}</code></pre>`;
      } catch (err) {
        $("#preview-modal-body").innerHTML = `<p class="muted-text">读取失败：${escapeHtml(err.message)}</p>`;
      }
    } else {
      openPreviewModal(fileObj.original_name, `<iframe class="embedded-frame" sandbox src="${escapeHtml(fileObj.url)}"></iframe>`, dlUrl);
    }
  }

  function openProfileModal() {
    const p = appData.state.profile || {};
    $("#prof-stack").value = p.stack || "";
    $("#prof-scenario").value = p.scenario || "";
    $("#prof-langfuse").value = p.langfuse_mode || "";
    $("#prof-target-model").value = p.target_model || "";
    $("#prof-judge-model").value = p.judge_model || "";
    $("#profile-modal").style.display = "flex";
  }

  async function handleFilesUploadToDay(dayId, fileList) {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    let ok = 0;
    for (const f of files) {
      try {
        const res = await uploadBinaryFile(`/api/days/${dayId}/files`, f);
        appData.state = res.state;
        ok++;
      } catch (err) {
        showToast(`${f.name} 上传失败：${err.message}`);
      }
    }
    if (ok > 0) {
      showToast(`已上传 ${ok} 个作业文件`);
      renderToday();
    }
  }

  async function handleFilesUploadToLibrary(fileList) {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    let lastId = null;
    for (const f of files) {
      try {
        const res = await uploadBinaryFile("/api/library/files", f, { "X-Category": encodeURIComponent("本地资料") });
        appData.state = res.state;
        lastId = res.file.id;
      } catch (err) {
        showToast(`${f.name} 上传失败：${err.message}`);
      }
    }
    if (lastId) {
      currentReaderItem = { type: "upload", id: lastId };
      showToast("已上传至资料库，可直接在站内阅读");
      navigate("learn", "reader");
    }
  }

  function initTheme() {
    const saved = localStorage.getItem("agent-eval-theme");
    const theme = saved || (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    document.documentElement.setAttribute("data-theme", theme);
  }

  function bindGlobalEvents() {
    $$(".nav-item").forEach((btn) => {
      btn.addEventListener("click", () => navigate(btn.dataset.domain));
    });

    $("#sidebar-ws-select").addEventListener("change", async (e) => {
      if (window.AE && window.AE.lab) {
        if (typeof window.AE.lab.abortAllStreams === "function") window.AE.lab.abortAllStreams();
        if (typeof window.AE.lab.onWorkspaceChange === "function") window.AE.lab.onWorkspaceChange();
      }
      await flushPendingNotes();
      try {
        await api("/api/workspaces/switch", "POST", { workspace_id: e.target.value });
        showToast("已切换学习空间");
        await reloadBootstrap();
      } catch (err) {
        showToast(`切换失败：${err.message}`);
      }
    });

    const termCb = $("#toggle-en-terms");
    if (termCb) {
      termCb.checked = showEnTerms;
      termCb.addEventListener("change", () => {
        showEnTerms = termCb.checked;
        localStorage.setItem("agent-eval-show-en", showEnTerms ? "1" : "0");
        navigate(currentDomain, currentSubtab[currentDomain]);
      });
    }

    $("#btn-toggle-theme").addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("agent-eval-theme", next);
    });

    $("#btn-copy-brief").addEventListener("click", async () => {
      try {
        const res = await api("/api/ai-brief");
        await copyText(res.brief, "已复制学习战报，可直接发给 AI 教练点评");
      } catch (err) {
        showToast(`获取战报失败：${err.message}`);
      }
    });

    // Step navigation
    $$(".step-tab").forEach((btn) => btn.addEventListener("click", () => setStep(Number(btn.dataset.step))));
    $("#btn-to-step-2").addEventListener("click", () => setStep(2));
    $("#btn-back-step-1").addEventListener("click", () => setStep(1));
    $("#btn-to-step-3").addEventListener("click", () => setStep(3));
    $("#btn-back-step-2").addEventListener("click", () => setStep(2));
    $("#btn-go-today-quiz").addEventListener("click", () => navigate("quiz", "daily", { dayId: currentDayId }));
    $("#btn-go-lab-from-step3").addEventListener("click", () => navigate("lab", "traces"));

    $("#btn-prev-day").addEventListener("click", async () => {
      await flushPendingNotes();
      const d = appData.days.find((x) => x.id === currentDayId);
      if (d && d.day_num > 1) { currentDayId = `D${d.day_num - 1}`; setStep(1); renderToday(); }
    });
    $("#btn-next-day").addEventListener("click", async () => {
      await flushPendingNotes();
      const d = appData.days.find((x) => x.id === currentDayId);
      if (d && d.day_num < appData.days.length) { currentDayId = `D${d.day_num + 1}`; setStep(1); renderToday(); }
    });
    $("#btn-go-next-day").addEventListener("click", async () => {
      await flushPendingNotes();
      const d = appData.days.find((x) => x.id === currentDayId);
      if (d && d.day_num < appData.days.length) { currentDayId = `D${d.day_num + 1}`; setStep(1); renderToday(); }
    });

    $("#btn-copy-code").addEventListener("click", () => {
      const d = appData.days.find((x) => x.id === currentDayId);
      if (d?.code_snippet) copyText(d.code_snippet, "代码已复制");
    });

    // Notes editor
    $("#input-notes").addEventListener("input", () => {
      scheduleNoteSave(currentDayId, $("#input-notes").value, $("#input-deliverable-link").value);
    });
    $("#input-deliverable-link").addEventListener("input", () => {
      scheduleNoteSave(currentDayId, $("#input-notes").value, $("#input-deliverable-link").value);
    });
    $("#tab-note-edit").addEventListener("click", () => {
      notePreviewMode = false;
      $("#tab-note-edit").classList.add("active");
      $("#tab-note-preview").classList.remove("active");
      $("#input-notes").style.display = "block";
      $("#note-preview-box").style.display = "none";
    });
    $("#tab-note-preview").addEventListener("click", () => {
      notePreviewMode = true;
      $("#tab-note-preview").classList.add("active");
      $("#tab-note-edit").classList.remove("active");
      $("#note-preview-box").innerHTML = $("#input-notes").value.trim()
        ? renderSimpleMarkdown($("#input-notes").value)
        : `<span class="muted-text">暂无笔记内容</span>`;
      $("#input-notes").style.display = "none";
      $("#note-preview-box").style.display = "block";
    });
    $("#btn-open-deliverable-link").addEventListener("click", () => {
      const u = $("#input-deliverable-link").value.trim();
      if (!u || !/^https?:\/\//i.test(u)) return showToast("请先输入 http:// 或 https:// 开头的链接");
      window.open(u, "_blank", "noopener");
    });

    // Uploads
    const dayInput = $("#day-file-input");
    const dayZone = $("#day-upload-zone");
    $("#btn-pick-day-file").addEventListener("click", () => dayInput.click());
    dayZone.addEventListener("click", () => dayInput.click());
    dayInput.addEventListener("change", () => { handleFilesUploadToDay(currentDayId, dayInput.files); dayInput.value = ""; });
    dayZone.addEventListener("dragover", (e) => { e.preventDefault(); dayZone.classList.add("dragover"); });
    dayZone.addEventListener("dragleave", () => dayZone.classList.remove("dragover"));
    dayZone.addEventListener("drop", (e) => {
      e.preventDefault();
      dayZone.classList.remove("dragover");
      handleFilesUploadToDay(currentDayId, e.dataTransfer.files);
    });

    const libInput = $("#lib-file-input");
    $("#btn-lib-upload").addEventListener("click", () => libInput.click());
    $("#btn-today-upload-wp").addEventListener("click", () => libInput.click());
    libInput.addEventListener("change", () => { handleFilesUploadToLibrary(libInput.files); libInput.value = ""; });

    // Check-in buttons
    $("#btn-mark-done").addEventListener("click", () => patchDay(currentDayId, { status: "done" }, "已完成今日打卡 ✅"));
    $("#btn-mark-mvp").addEventListener("click", () => patchDay(currentDayId, { status: "mvp" }, "已记为 15 分钟保底打卡 🟡"));
    $("#btn-mark-blocked").addEventListener("click", () => {
      $("#blocker-box").style.display = "block";
      $("#input-blocker").focus();
    });
    $("#btn-save-blocker").addEventListener("click", () => {
      const reason = $("#input-blocker").value.trim();
      if (!reason) return showToast("请简述卡点内容");
      patchDay(currentDayId, { status: "blocked", blocker_reason: reason }, "已加入待推进清单");
    });
    $("#btn-mark-todo").addEventListener("click", () => patchDay(currentDayId, { status: "todo" }, "已重置为待开始"));

    // Reader controls
    $("#btn-toggle-toc").addEventListener("click", () => {
      readerTocCollapsed = !readerTocCollapsed;
      renderReader();
    });

    // Immersive reader
    $("#btn-imm-close").addEventListener("click", closeImmersiveOverlay);
    $("#btn-imm-switch-mode").addEventListener("click", () => {
      if (immersiveState?.kind === "reading") {
        immersiveState.mode = immersiveState.mode === "web" ? "article" : "web";
        renderImmersiveOverlay();
      }
    });
    $("#btn-imm-toggle-notes").addEventListener("click", () => {
      const pane = $("#imm-notes-pane");
      const open = pane.style.display === "none";
      pane.style.display = open ? "flex" : "none";
      $("#btn-imm-toggle-notes").textContent = open ? "隐藏笔记" : "边读边记笔记";
      if (open) $("#imm-notes-input").focus();
    });
    $("#imm-notes-input").addEventListener("input", () => {
      const val = $("#imm-notes-input").value;
      $("#input-notes").value = val;
      scheduleNoteSave(currentDayId, val, appData.state.days[currentDayId].deliverable_link || "");
    });

    // Handbook & Bookmarks
    $("#handbook-search").addEventListener("input", (e) => { handbookSearch = e.target.value; renderHandbook(); });
    $("#btn-add-bookmark").addEventListener("click", async () => {
      const title = $("#bm-title").value.trim();
      const url = $("#bm-url").value.trim();
      const category = $("#bm-cat").value.trim() || "自定义网页";
      if (!title || !url) return showToast("请填写标题和网址");
      try {
        const res = await api("/api/library/bookmarks", "POST", { title, url, category });
        appData.state = res.state;
        $("#bm-title").value = ""; $("#bm-url").value = ""; $("#bm-cat").value = "";
        showToast("已添加书签");
        renderBookmarks();
      } catch (err) {
        showToast(`添加失败：${err.message}`);
      }
    });

    // Drawer
    $("#btn-open-drawer").addEventListener("click", () => { renderDrawer(); $("#drawer-backdrop").style.display = "flex"; });
    $("#btn-close-drawer").addEventListener("click", () => { $("#drawer-backdrop").style.display = "none"; });
    $("#drawer-backdrop").addEventListener("click", (e) => { if (e.target === $("#drawer-backdrop")) $("#drawer-backdrop").style.display = "none"; });
    const addLog = async () => {
      const txt = $("#input-log").value.trim();
      if (!txt) return;
      try {
        const res = await api("/api/logs", "POST", { text: txt });
        appData.state = res.state;
        $("#input-log").value = "";
        renderDrawer();
        showToast("已记录日志");
      } catch (err) {
        showToast(`添加失败：${err.message}`);
      }
    };
    $("#btn-add-log").addEventListener("click", addLog);
    $("#input-log").addEventListener("keydown", (e) => { if (e.key === "Enter") addLog(); });

    // Profile modal
    $("#btn-open-profile").addEventListener("click", openProfileModal);
    $("#btn-strip-profile").addEventListener("click", openProfileModal);
    $("#btn-close-profile").addEventListener("click", () => { $("#profile-modal").style.display = "none"; });
    $("#btn-cancel-profile").addEventListener("click", () => { $("#profile-modal").style.display = "none"; });
    $("#profile-modal").addEventListener("click", (e) => { if (e.target === $("#profile-modal")) $("#profile-modal").style.display = "none"; });
    $$(".chip").forEach((c) => {
      c.addEventListener("click", () => { const el = $(`#${c.dataset.target}`); if (el) el.value = c.dataset.val; });
    });
    $("#btn-save-profile").addEventListener("click", async () => {
      try {
        const res = await api("/api/profile", "PUT", {
          stack: $("#prof-stack").value,
          scenario: $("#prof-scenario").value,
          langfuse_mode: $("#prof-langfuse").value,
          target_model: $("#prof-target-model").value,
          judge_model: $("#prof-judge-model").value,
        });
        appData.state = res.state;
        $("#profile-modal").style.display = "none";
        showToast("项目档案已保存");
        renderToday();
      } catch (err) {
        showToast(`保存失败：${err.message}`);
      }
    });

    // Preview modal
    $("#btn-close-preview").addEventListener("click", () => { $("#preview-modal").style.display = "none"; });
    $("#preview-modal").addEventListener("click", (e) => { if (e.target === $("#preview-modal")) $("#preview-modal").style.display = "none"; });

    // Global Escape
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      if ($("#immersive-overlay").style.display === "flex") return closeImmersiveOverlay();
      if ($("#preview-modal").style.display === "flex") $("#preview-modal").style.display = "none";
      else if ($("#profile-modal").style.display === "flex") $("#profile-modal").style.display = "none";
      else if ($("#drawer-backdrop").style.display === "flex") $("#drawer-backdrop").style.display = "none";
    });
  }

  async function reloadBootstrap() {
    appData = await api("/api/bootstrap");
    const daysState = appData.state.days;
    const focusDay =
      appData.days.find((d) => daysState[d.id].status === "in_progress") ||
      appData.days.find((d) => daysState[d.id].status === "blocked") ||
      appData.days.find((d) => daysState[d.id].status === "todo") ||
      appData.days[0];
    currentDayId = focusDay.id;
    renderShellStatus();
    await navigate(currentDomain, currentSubtab[currentDomain]);
  }

  // Expose shared namespace for quiz_ui.js, lab_ui.js, progress_ui.js
  window.AE = {
    STATUS_META,
    getData: () => appData,
    setDataState: (state, streak) => {
      appData.state = state;
      if (typeof streak === "number") appData.streak = streak;
      renderShellStatus();
    },
    updateStats: (labStats, quizSummary) => {
      if (labStats) appData.lab_stats = labStats;
      if (quizSummary) appData.quiz_summary = quizSummary;
      renderShellStatus();
    },
    reloadBootstrap,
    getCurrentDayId: () => currentDayId,
    setCurrentDayId: (id) => { currentDayId = id; currentStep = 1; },
    navigate,
    openReading: (rid) => navigate("learn", "reader", { readingId: rid }),
    openPreviewModal,
    openFilePreview,
    handleFilesUploadToDay,
    api,
    streamPost,
    prefersReducedMotion,
    uploadBinaryFile,
    escapeHtml,
    term,
    isShowEnTerms: () => showEnTerms,
    formatDurationZh,
    formatTokensZh,
    formatInline,
    renderSimpleMarkdown,
    formatBytes,
    showToast,
    copyText,
    safeHexColor,
    flushPendingNotes,
    quiz: null,
    lab: null,
    share: null,
  };

  async function init() {
    initTheme();
    bindGlobalEvents();
    try {
      await reloadBootstrap();
    } catch (err) {
      $("#day-title").textContent = "无法连接本地服务";
      $("#day-deliverable-line").textContent = `错误：${err.message}`;
    }
  }

  init();
})();
