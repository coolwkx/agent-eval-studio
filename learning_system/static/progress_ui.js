(() => {
  const AE = window.AE;

  let roadmapFilter = "all";
  let roadmapSearch = "";
  let previewMetrics = null;

  // ==================== SUBTAB 1: 30 天总地图 ====================
  function renderRoadmap(container) {
    const data = AE.getData();
    const daysState = data.state.days;

    container.innerHTML = `
      <div class="section-header">
        <div>
          <h1>30 天全景学习地图</h1>
          <p class="section-sub">点击任意一天卡片即可切到「学习 → 今日学习」推进。</p>
        </div>
        <div class="roadmap-controls">
          <input type="search" id="rm-search" class="search-input" value="${AE.escapeHtml(roadmapSearch)}" placeholder="搜索任务关键词..." />
          <div class="filter-pills">
            ${[
              ["all", "全部"],
              ["in_progress", "进行中"],
              ["done", "已完成"],
              ["mvp", "保底"],
              ["blocked", "已阻塞"],
              ["todo", "待开始"],
            ]
              .map(
                ([k, lbl]) =>
                  `<button type="button" class="filter-pill ${roadmapFilter === k ? "active" : ""}" data-rmf="${k}">${lbl}</button>`
              )
              .join("")}
          </div>
        </div>
      </div>
      <div id="rm-stages-wrap"></div>
    `;

    const drawGrid = () => {
      const kw = roadmapSearch.trim().toLowerCase();
      let html = "";
      for (const stage of data.stages) {
        const sDays = data.days.filter((d) => {
          if (d.stage !== stage.id) return false;
          const st = daysState[d.id];
          if (roadmapFilter !== "all" && st.status !== roadmapFilter) return false;
          if (kw && !`${d.week_day} ${d.title} ${d.deliverable}`.toLowerCase().includes(kw)) return false;
          return true;
        });
        if (!sDays.length) continue;
        const doneInStage = data.days.filter((d) => d.stage === stage.id && daysState[d.id].status === "done").length;
        const totalInStage = data.days.filter((d) => d.stage === stage.id).length;
        html += `
          <div class="stage-block">
            <div class="stage-block-header">
              <div>
                <div class="stage-block-title" style="color:${AE.safeHexColor(stage.color)}">${AE.escapeHtml(stage.name)}</div>
                <div class="stage-block-sub">${AE.escapeHtml(stage.weeks)} · ${AE.escapeHtml(stage.subtitle)}</div>
              </div>
              <span class="status-badge status-in_progress">${doneInStage} / ${totalInStage}</span>
            </div>
            <div class="roadmap-grid">
              ${sDays
                .map((d) => {
                  const st = daysState[d.id];
                  const meta = AE.STATUS_META[st.status] || AE.STATUS_META.todo;
                  const fCnt = (st.attachments || []).length;
                  return `
                    <div class="day-card card-${st.status}" data-day-id="${AE.escapeHtml(d.id)}">
                      <div class="day-card-top">
                        <span class="day-code">${AE.escapeHtml(d.week_day)}</span>
                        <span class="status-badge ${meta.cls}">${meta.label}</span>
                      </div>
                      <div class="day-card-title">${AE.escapeHtml(d.title)}</div>
                      <div class="day-card-meta">
                        <span>约 ${d.minutes}m · 步骤 ${st.completed_subtasks.length}/${d.subtasks.length}</span>
                        <span>${fCnt ? `附件 ${fCnt}` : st.completed_at || ""}</span>
                      </div>
                    </div>`;
                })
                .join("")}
            </div>
          </div>`;
      }
      const wrap = container.querySelector("#rm-stages-wrap");
      wrap.innerHTML = html || `<div class="card muted-text">没有匹配的任务</div>`;
      wrap.querySelectorAll(".day-card").forEach((c) => {
        c.addEventListener("click", () => {
          AE.setCurrentDayId(c.dataset.dayId);
          AE.navigate("learn", "today");
        });
      });
    };

    container.querySelector("#rm-search").addEventListener("input", (e) => {
      roadmapSearch = e.target.value;
      drawGrid();
    });
    container.querySelectorAll("[data-rmf]").forEach((btn) => {
      btn.addEventListener("click", () => {
        roadmapFilter = btn.dataset.rmf;
        container.querySelectorAll("[data-rmf]").forEach((b) => b.classList.toggle("active", b === btn));
        drawGrid();
      });
    });
    drawGrid();
  }

  // ==================== SUBTAB 2: 实战指标战报 ====================
  function drawMetricsChart(container, rows) {
    const svg = container.querySelector("#metrics-chart");
    const W = 880, H = 250, pL = 52, pR = 72, pT = 22, pB = 38;
    const iW = W - pL - pR, iH = H - pT - pB;
    const xOf = (i) => pL + (rows.length > 1 ? (iW * i) / (rows.length - 1) : iW / 2);
    const yOf = (val) => pT + iH * (1 - Math.max(0, Math.min(100, val)) / 100);

    let html = "";
    for (const v of [0, 25, 50, 75, 100]) {
      const y = yOf(v);
      html += `<line x1="${pL}" y1="${y}" x2="${W - pR}" y2="${y}" stroke="var(--border)" stroke-width="1"/>`;
      html += `<text x="${pL - 8}" y="${y + 4}" text-anchor="end" fill="var(--text-muted)" font-size="11">${v}%</text>`;
    }
    const gy = yOf(85);
    html += `<line x1="${pL}" y1="${gy}" x2="${W - pR}" y2="${gy}" stroke="#b91c1c" stroke-width="1.5" stroke-dasharray="6 4"/>`;
    html += `<text x="${W - pR - 4}" y="${gy - 6}" text-anchor="end" fill="var(--danger-text)" font-size="11" font-weight="700">85% 门禁线</text>`;

    rows.forEach((r, i) => {
      html += `<text x="${xOf(i)}" y="${H - 12}" text-anchor="middle" fill="var(--text-secondary)" font-size="11" font-weight="600">${AE.escapeHtml(r.version)}</text>`;
    });

    const series = [
      { key: "terminal_rate", color: "#1d4ed8" },
      { key: "pass_pow_3", color: "#6d28d9" },
      { key: "human_agreement", color: "#047857" },
    ];
    let hasAny = false;
    for (const s of series) {
      const pts = [];
      rows.forEach((r, i) => {
        const val = r[s.key];
        if (val !== null && val !== "" && !Number.isNaN(Number(val))) {
          hasAny = true;
          pts.push({ x: xOf(i), y: yOf(Number(val)), val: Number(val) });
        }
      });
      if (!pts.length) continue;
      const dPath = pts.map((p, idx) => `${idx === 0 ? "M" : "L"} ${p.x} ${p.y}`).join(" ");
      html += `<path d="${dPath}" fill="none" stroke="${s.color}" stroke-width="2.4" stroke-linecap="round"/>`;
      for (const p of pts) {
        html += `<circle cx="${p.x}" cy="${p.y}" r="4.5" fill="${s.color}" stroke="var(--surface)" stroke-width="2"/>`;
        html += `<text x="${p.x}" y="${p.y - 9}" text-anchor="middle" fill="${s.color}" font-size="11" font-weight="700">${p.val}%</text>`;
      }
    }
    if (!hasAny) {
      html += `<text x="${W / 2}" y="${H / 2}" text-anchor="middle" fill="var(--text-muted)" font-size="13">可在实操台跑完批量实验后「一键同步指标战报」，或下方手动填写</text>`;
    }
    svg.innerHTML = html;
  }

  function renderMetrics(container) {
    const data = AE.getData();
    const isPrev = previewMetrics !== null;
    const rows = isPrev ? previewMetrics : data.state.metrics;

    container.innerHTML = `
      <div class="section-header">
        <div>
          <h1>实战指标演进战报（v0.1 → v2.0）</h1>
          <p class="section-sub">支持在「实操台 → 批量实验」直接一键写入真实实验指标，也可在此手动修订并同步 Markdown。</p>
        </div>
        <div class="metrics-actions">
          <button type="button" class="btn btn-ghost btn-sm" id="btn-demo-metrics">${isPrev ? "退出示例预览" : "示例预览"}</button>
          <button type="button" class="btn btn-primary btn-sm" id="btn-save-metrics" ${isPrev ? "disabled" : ""}>保存战报</button>
        </div>
      </div>

      ${
        isPrev
          ? `<div class="preview-banner"><span>当前处于临时示例预览模式（未改动你的真实战报数据）。</span><button type="button" class="btn btn-ghost btn-xs" id="btn-exit-prev">恢复真实数据</button></div>`
          : ""
      }

      <div class="card chart-card">
        <div class="card-header">
          <h2>核心指标演进趋势图</h2>
          <div class="chart-legend">
            <span class="legend-item"><i class="dot dot-blue"></i>任务达标率</span>
            <span class="legend-item"><i class="dot dot-purple"></i>连续 3 次全稳率</span>
            <span class="legend-item"><i class="dot dot-green"></i>人机一致率</span>
            <span class="legend-item"><i class="dot-line"></i>85% 上线门禁线</span>
          </div>
        </div>
        <div class="chart-wrap">
          <svg id="metrics-chart" viewBox="0 0 880 250" style="width:100%;max-height:260px;"></svg>
        </div>
      </div>

      <div class="card table-scroll">
        <table class="metrics-table">
          <thead><tr><th>里程碑版本</th><th>节点</th><th>数据集</th><th>达标率 (%)</th><th>3次全稳 (%)</th><th>人机一致 (%)</th><th>耗时 / 成本</th><th>关键改动说明</th></tr></thead>
          <tbody>${rows
            .map(
              (m, idx) => `
              <tr data-midx="${idx}">
                <td><strong>${AE.escapeHtml(m.version)}</strong></td>
                <td>${AE.escapeHtml(m.stage_day)}</td>
                <td><input type="text" data-field="dataset_size" value="${AE.escapeHtml(m.dataset_size || "")}" style="width:66px;" ${isPrev ? "disabled" : ""} /></td>
                <td><input type="number" min="0" max="100" step="0.1" data-field="terminal_rate" value="${m.terminal_rate ?? ""}" placeholder="-" ${isPrev ? "disabled" : ""} /></td>
                <td><input type="number" min="0" max="100" step="0.1" data-field="pass_pow_3" value="${m.pass_pow_3 ?? ""}" placeholder="-" ${isPrev ? "disabled" : ""} /></td>
                <td><input type="number" min="0" max="100" step="0.1" data-field="human_agreement" value="${m.human_agreement ?? ""}" placeholder="-" ${isPrev ? "disabled" : ""} /></td>
                <td><input type="text" data-field="latency_cost" value="${AE.escapeHtml(m.latency_cost || "")}" placeholder="1.8s / $0.008" ${isPrev ? "disabled" : ""} /></td>
                <td><input type="text" data-field="notes" value="${AE.escapeHtml(m.notes || "")}" ${isPrev ? "disabled" : ""} /></td>
              </tr>`
            )
            .join("")}</tbody>
        </table>
      </div>
    `;

    drawMetricsChart(container, rows);

    const exitPrev = () => { previewMetrics = null; renderMetrics(container); };
    container.querySelector("#btn-demo-metrics").addEventListener("click", () => {
      if (previewMetrics) return exitPrev();
      const samples = [
        { t: 55, p: 42, h: null, lc: "2.8s / $0.014" },
        { t: 74, p: 63, h: null, lc: "2.3s / $0.011" },
        { t: 84, p: 76, h: 72, lc: "2.0s / $0.010" },
        { t: 90, p: 84, h: 88, lc: "1.9s / $0.009" },
        { t: 95, p: 91, h: 92, lc: "1.6s / $0.008" },
      ];
      previewMetrics = data.state.metrics.map((m, i) => ({
        ...m,
        terminal_rate: samples[i]?.t ?? m.terminal_rate,
        pass_pow_3: samples[i]?.p ?? m.pass_pow_3,
        human_agreement: samples[i]?.h ?? m.human_agreement,
        latency_cost: samples[i]?.lc ?? m.latency_cost,
      }));
      renderMetrics(container);
    });
    const exBtn = container.querySelector("#btn-exit-prev");
    if (exBtn) exBtn.addEventListener("click", exitPrev);

    container.querySelector("#btn-save-metrics").addEventListener("click", async () => {
      const updated = data.state.metrics.map((m) => ({ ...m }));
      const errs = [];
      container.querySelectorAll("tbody tr").forEach((tr) => {
        const idx = Number(tr.dataset.midx);
        tr.querySelectorAll("input").forEach((inp) => {
          inp.classList.remove("input-invalid");
          const f = inp.dataset.field;
          if (inp.type === "number") {
            const raw = inp.value.trim();
            if (raw === "") updated[idx][f] = null;
            else {
              const num = Number(raw);
              if (Number.isNaN(num) || num < 0 || num > 100) {
                inp.classList.add("input-invalid");
                errs.push(`${updated[idx].version} 的 ${f} 需在 0~100 之间`);
              } else updated[idx][f] = num;
            }
          } else {
            updated[idx][f] = inp.value.trim();
          }
        });
      });
      if (errs.length) return AE.showToast(errs[0]);
      try {
        const res = await AE.api("/api/metrics", "PUT", { metrics: updated });
        AE.setDataState(res.state);
        AE.showToast("实战指标战报已保存并同步 Markdown ✅");
        renderMetrics(container);
      } catch (err) {
        AE.showToast(`保存失败：${err.message}`);
      }
    });
  }

  // ==================== SUBTAB 3: 我的作业库 ====================
  function renderSubmissions(container) {
    const data = AE.getData();
    const daysState = data.state.days;

    let totalFiles = 0, totalNotes = 0, doneDays = 0;
    const rows = [];
    for (const d of data.days) {
      const st = daysState[d.id];
      const atts = st.attachments || [];
      totalFiles += atts.length;
      if (st.notes && st.notes.trim()) totalNotes++;
      if (st.status === "done") doneDays++;
      if (atts.length || (st.notes && st.notes.trim()) || st.deliverable_link) {
        rows.push({ day: d, st, atts });
      }
    }

    container.innerHTML = `
      <div class="section-header">
        <div>
          <h1>我的作业与提交库</h1>
          <p class="section-sub">集中管理每日上传的交付文件、截图、代码脚本与作业笔记。</p>
        </div>
        <div class="quick-sub-upload">
          <select id="sub-day-select" class="select-input">
            ${data.days.map((d) => `<option value="${d.id}" ${d.id === AE.getCurrentDayId() ? "selected" : ""}>${AE.escapeHtml(d.week_day)} · ${AE.escapeHtml(d.title.slice(0, 18))}</option>`).join("")}
          </select>
          <input type="file" id="sub-quick-input" multiple hidden accept=".pdf,.md,.markdown,.txt,.json,.py,.ts,.js,.yaml,.yml,.csv,.png,.jpg,.jpeg,.webp,.gif,.html,.htm,.log,.sql" />
          <button type="button" class="btn btn-primary btn-sm" id="btn-sub-quick">+ 上传作业文件</button>
        </div>
      </div>

      <div class="stats-row-3">
        <div class="stat-box"><div class="stat-num">${totalFiles}</div><div class="stat-label">已上传作业文件</div></div>
        <div class="stat-box"><div class="stat-num">${totalNotes}</div><div class="stat-label">已记录复盘笔记天数</div></div>
        <div class="stat-box"><div class="stat-num">${doneDays} / ${data.days.length}</div><div class="stat-label">已完成打卡天数</div></div>
      </div>

      <div class="submissions-list">
        ${
          rows.length
            ? rows
                .map(({ day, st, atts }) => {
                  const meta = AE.STATUS_META[st.status] || AE.STATUS_META.todo;
                  return `
                    <div class="sub-day-card">
                      <div class="sub-day-head">
                        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                          <span class="day-code">${AE.escapeHtml(day.week_day)}</span>
                          <strong>${AE.escapeHtml(day.title)}</strong>
                          <span class="status-badge ${meta.cls}">${meta.label}</span>
                        </div>
                        <button type="button" class="btn btn-ghost btn-xs" data-go-day="${AE.escapeHtml(day.id)}">编辑 →</button>
                      </div>
                      ${st.notes?.trim() ? `<div class="sub-note-excerpt">${AE.escapeHtml(st.notes.trim().slice(0, 320))}</div>` : ""}
                      ${st.deliverable_link ? `<div style="margin-bottom:8px;font-size:12.5px;">交付链接：<a href="${AE.escapeHtml(st.deliverable_link)}" target="_blank" rel="noopener">${AE.escapeHtml(st.deliverable_link)}</a></div>` : ""}
                      <div class="attachment-list">${atts
                        .map(
                          (f) => `
                          <div class="attachment-item">
                            <div class="att-left">
                              <div class="att-name">${AE.escapeHtml(f.original_name)}</div>
                              <div class="att-meta">${AE.formatBytes(f.size)} · ${AE.escapeHtml(f.uploaded_at || "")}</div>
                            </div>
                            <div class="att-actions">
                              <button type="button" class="btn btn-subtle btn-xs" data-sp-day="${AE.escapeHtml(day.id)}" data-sp-fid="${AE.escapeHtml(f.id)}">预览</button>
                              <a class="btn btn-ghost btn-xs" href="${AE.escapeHtml(f.url)}?download=1&name=${encodeURIComponent(f.original_name)}">下载</a>
                            </div>
                          </div>`
                        )
                        .join("")}</div>
                    </div>`;
                })
                .join("")
            : `<div class="card muted-text" style="text-align:center;padding:34px;">还没有上传作业文件或笔记，可点击右上角直接上传。</div>`
        }
      </div>
    `;

    const inp = container.querySelector("#sub-quick-input");
    container.querySelector("#btn-sub-quick").addEventListener("click", () => inp.click());
    inp.addEventListener("change", async () => {
      const targetDay = container.querySelector("#sub-day-select").value;
      await AE.handleFilesUploadToDay(targetDay, inp.files);
      inp.value = "";
      renderSubmissions(container);
    });
    container.querySelectorAll("[data-go-day]").forEach((b) => {
      b.addEventListener("click", () => { AE.setCurrentDayId(b.dataset.goDay); AE.navigate("learn", "today"); });
    });
    container.querySelectorAll("[data-sp-fid]").forEach((b) => {
      b.addEventListener("click", () => {
        const f = (daysState[b.dataset.spDay]?.attachments || []).find((a) => a.id === b.dataset.spFid);
        if (f) AE.openFilePreview(f);
      });
    });
  }

  // ==================== SUBTAB 4: 多空间隔离 & 一键分享导出 ====================
  function renderExportHub(container) {
    const data = AE.getData();
    const ws = data.workspaces?.items || [];
    const activeWs = data.active_workspace;
    const lanCmd = `python learning_system/server.py --host 0.0.0.0 --port 8765 --token MyTeamSecret2026`;

    container.innerHTML = `
      <div class="section-header">
        <div>
          <h1>学习空间管理 & 一键分享交付</h1>
          <p class="section-sub">彻底解耦个人进度与系统代码：一键导出单文件 HTML 战报、干净可分享源码包 (.zip) 与脱敏备份包。</p>
        </div>
      </div>

      <div class="share-grid">
        <!-- 1. Standalone HTML Share Report -->
        <div class="card">
          <div class="card-header"><h2>1. 单文件独立分享战报（HTML）</h2></div>
          <p class="muted-text" style="margin-bottom:14px;">零外链、零 CDN 依赖的静态单文件 HTML，包含你的学习进度、阶段测验成绩、12 题答辩状态、实操实验结果、门禁演练与 SVG 指标曲线。直接发给同事或面试官双击即可浏览。</p>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <a class="btn btn-primary btn-sm" href="/api/share/report-html" target="_blank" rel="noopener">新窗口预览战报 ↗</a>
            <a class="btn btn-success btn-sm" href="/api/share/report-html?download=1">下载单文件 HTML 战报</a>
          </div>
        </div>

        <!-- 2. Clean Shareable Source ZIP -->
        <div class="card">
          <div class="card-header"><h2>2. 干净可分享源码包（.zip）</h2></div>
          <p class="muted-text" style="margin-bottom:14px;">自动排除个人 <code>state.json</code>、<code>lab.db</code>、<code>uploads/</code>、<code>daily_checkin.md</code> 与任何本地密钥，只打包纯净源码、种子数据、文档与启动器。别人解压双击 <code>启动学习系统.bat</code> 即可开箱即用！</p>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <a class="btn btn-primary btn-sm" href="/api/share/export-zip">📦 一键下载干净源码包 (.zip)</a>
          </div>
        </div>

        <!-- 3. Multi-Workspace Manager -->
        <div class="card">
          <div class="card-header"><h2>3. 多学习空间（正式进度 vs 演示沙箱）</h2></div>
          <div style="margin-bottom:12px;">
            ${ws
              .map(
                (w) => `
                <div class="ws-row">
                  <div>
                    <strong>${AE.escapeHtml(w.name)}</strong>
                    <div class="muted-text" style="font-size:11.5px;">ID: ${AE.escapeHtml(w.id)} · 创建于 ${AE.escapeHtml(w.created_at)}</div>
                  </div>
                  <div style="display:flex;gap:6px;">
                    ${w.id === activeWs ? `<span class="status-badge status-done">当前使用中</span>` : `<button type="button" class="btn btn-subtle btn-xs" data-ws-switch="${AE.escapeHtml(w.id)}">切换</button>`}
                    ${w.id === "demo" ? `<button type="button" class="btn btn-danger-outline btn-xs" id="btn-reset-demo">重置演示沙箱</button>` : ""}
                  </div>
                </div>`
              )
              .join("")}
          </div>
          <div style="display:flex;gap:8px;">
            <input type="text" id="new-ws-name" placeholder="新建空间名称（如：团队内训演示）" />
            <button type="button" class="btn btn-ghost btn-sm" id="btn-create-ws">新建</button>
          </div>
        </div>

        <!-- 4. Sanitized Backup + Optional LAN Sharing -->
        <div class="card">
          <div class="card-header"><h2>4. 空间脱敏备份 & 局域网协作命令</h2></div>
          <p class="muted-text" style="margin-bottom:10px;">导出备份 JSON 会自动剥离所有 API Key/Token/Secret 字段；支持导入还原到当前空间。</p>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:16px;">
            <a class="btn btn-subtle btn-sm" href="/api/share/backup?download=1">导出脱敏备份 (.json)</a>
            <input type="file" id="restore-file-inp" hidden accept=".json" />
            <button type="button" class="btn btn-ghost btn-sm" id="btn-restore-backup">导入还原备份</button>
          </div>

          <div class="code-section">
            <div class="code-header">
              <span class="code-title">可选：局域网安全口令共享启动命令（默认仅限 127.0.0.1）</span>
              <button type="button" class="btn btn-ghost btn-xs" id="btn-copy-lan">复制命令</button>
            </div>
            <pre class="code-block"><code>${AE.escapeHtml(lanCmd)}</code></pre>
          </div>
        </div>
      </div>
    `;

    container.querySelectorAll("[data-ws-switch]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await AE.api("/api/workspaces/switch", "POST", { workspace_id: btn.dataset.wsSwitch });
          AE.showToast("已切换学习空间");
          await AE.reloadBootstrap();
        } catch (err) {
          AE.showToast(`切换失败：${err.message}`);
        }
      });
    });

    const resetBtn = container.querySelector("#btn-reset-demo");
    if (resetBtn) {
      resetBtn.addEventListener("click", async () => {
        try {
          const res = await AE.api("/api/workspaces/reset-demo", "POST", {});
          AE.showToast(res.message || "演示沙箱已重置");
          if (activeWs === "demo") await AE.reloadBootstrap();
        } catch (err) {
          AE.showToast(`重置失败：${err.message}`);
        }
      });
    }

    container.querySelector("#btn-create-ws").addEventListener("click", async () => {
      const name = container.querySelector("#new-ws-name").value.trim();
      if (!name) return AE.showToast("请输入学习空间名称");
      try {
        await AE.api("/api/workspaces/create", "POST", { name });
        AE.showToast(`已创建并切换至空间「${name}」`);
        await AE.reloadBootstrap();
      } catch (err) {
        AE.showToast(`创建失败：${err.message}`);
      }
    });

    const restInp = container.querySelector("#restore-file-inp");
    container.querySelector("#btn-restore-backup").addEventListener("click", () => restInp.click());
    restInp.addEventListener("change", async () => {
      const f = restInp.files?.[0];
      if (!f) return;
      try {
        const parsed = JSON.parse(await f.text());
        await AE.api("/api/share/restore", "POST", parsed);
        AE.showToast("已成功导入备份包至当前空间 ✅");
        await AE.reloadBootstrap();
      } catch (err) {
        AE.showToast(`导入失败：${err.message}`);
      }
      restInp.value = "";
    });

    container.querySelector("#btn-copy-lan").addEventListener("click", () => AE.copyText(lanCmd, "局域网共享命令已复制"));
  }

  AE.share = {
    renderSubtab(sub) {
      if (sub === "roadmap") renderRoadmap(document.querySelector("#sub-share-roadmap"));
      else if (sub === "metrics") renderMetrics(document.querySelector("#sub-share-metrics"));
      else if (sub === "submissions") renderSubmissions(document.querySelector("#sub-share-submissions"));
      else if (sub === "export") renderExportHub(document.querySelector("#sub-share-export"));
    },
  };
})();
