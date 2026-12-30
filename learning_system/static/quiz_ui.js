(() => {
  const AE = window.AE;
  const gateTimers = new Map();
  const gateSeq = new Map();

  let activeDailyDayId = null;
  let activeQuestions = [];
  let activeMode = "daily";
  let activeScope = "D1";
  let lastResult = null;
  let historyCache = null;

  const TYPE_LABELS = {
    single: "单选题",
    multi: "多选题",
    bool: "判断题",
    numeric: "量化计算题",
    diagnostic: "调用记录排错诊断",
    json_check: "JSON 结构实操校验",
    regex_check: "脱敏正则实操校验",
  };

  function renderQuestionInputs(q, idx) {
    const t = q.type;
    let body = "";
    if (q.trace_snippet) {
      body += `<pre class="code-block" style="margin-bottom:12px;"><code>${AE.escapeHtml(q.trace_snippet)}</code></pre>`;
    }

    if (t === "single" || t === "diagnostic") {
      body += `<div class="quiz-options">${(q.options || [])
        .map(
          (o) => `
          <label class="quiz-opt">
            <input type="radio" name="q_${AE.escapeHtml(q.id)}" value="${AE.escapeHtml(o.key)}" />
            <span><strong>${AE.escapeHtml(o.key)}.</strong> ${AE.formatInline(o.text)}</span>
          </label>`
        )
        .join("")}</div>`;
    } else if (t === "multi") {
      body += `<div class="quiz-options">${(q.options || [])
        .map(
          (o) => `
          <label class="quiz-opt">
            <input type="checkbox" name="q_${AE.escapeHtml(q.id)}" value="${AE.escapeHtml(o.key)}" />
            <span><strong>${AE.escapeHtml(o.key)}.</strong> ${AE.formatInline(o.text)}</span>
          </label>`
        )
        .join("")}</div>`;
    } else if (t === "bool") {
      body += `
        <div class="quiz-options">
          <label class="quiz-opt"><input type="radio" name="q_${AE.escapeHtml(q.id)}" value="true" /><span>正确</span></label>
          <label class="quiz-opt"><input type="radio" name="q_${AE.escapeHtml(q.id)}" value="false" /><span>错误</span></label>
        </div>`;
    } else if (t === "numeric") {
      body += `
        <div style="display:flex;align-items:center;gap:8px;max-width:280px;">
          <input type="text" data-num-q="${AE.escapeHtml(q.id)}" placeholder="输入数值..." />
          <span class="muted-text" style="white-space:nowrap;">${AE.escapeHtml(q.unit || "")}</span>
        </div>`;
    } else if (t === "json_check" || t === "regex_check") {
      const rows = t === "json_check" ? 9 : 2;
      body += `
        <div style="margin-bottom:6px;display:flex;justify-content:space-between;align-items:center;">
          <span class="muted-text" style="font-size:12px;">后端使用纯 Python 安全校验器逐条测试（零 eval/exec）</span>
          <button type="button" class="link-btn" data-fill-starter="${AE.escapeHtml(q.id)}">填入参考骨架</button>
        </div>
        <textarea class="quiz-code-input" rows="${rows}" data-code-q="${AE.escapeHtml(q.id)}" placeholder="${t === "json_check" ? "输入合法 JSON 对象..." : "输入 Python 正则表达式..."}">${AE.escapeHtml(q.starter_code || "")}</textarea>
      `;
    }

    return `
      <div class="quiz-card" data-qcard="${AE.escapeHtml(q.id)}">
        <div class="quiz-q-head">
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            <span class="status-badge status-in_progress">#${idx + 1} · ${TYPE_LABELS[t] || t}</span>
            <span class="status-badge status-todo">${AE.escapeHtml(q.dimension)}</span>
            ${q.is_p0 ? `<span class="status-badge status-blocked">P0 红线必对</span>` : ""}
          </div>
          <span class="muted-text" style="font-size:12px;">${AE.escapeHtml(q.id)}</span>
        </div>
        <div class="quiz-q-title">${AE.formatInline(q.prompt)}</div>
        ${body}
        <div class="quiz-fb-slot" id="fb_${AE.escapeHtml(q.id)}"></div>
      </div>
    `;
  }

  function collectAnswers(container, questions) {
    const ans = {};
    for (const q of questions) {
      if (q.type === "single" || q.type === "diagnostic") {
        const checked = container.querySelector(`input[name="q_${q.id}"]:checked`);
        ans[q.id] = checked ? checked.value : "";
      } else if (q.type === "multi") {
        ans[q.id] = Array.from(container.querySelectorAll(`input[name="q_${q.id}"]:checked`)).map((x) => x.value);
      } else if (q.type === "bool") {
        const checked = container.querySelector(`input[name="q_${q.id}"]:checked`);
        ans[q.id] = checked ? checked.value === "true" : null;
      } else if (q.type === "numeric") {
        const inp = container.querySelector(`[data-num-q="${q.id}"]`);
        ans[q.id] = inp ? inp.value.trim() : "";
      } else {
        const ta = container.querySelector(`[data-code-q="${q.id}"]`);
        ans[q.id] = ta ? ta.value : "";
      }
    }
    return ans;
  }

  function renderGradingFeedback(container, result) {
    for (const d of result.details || []) {
      const slot = container.querySelector(`#fb_${d.question_id}`);
      if (!slot) continue;
      let casesHtml = "";
      if (d.case_results && d.case_results.length) {
        casesHtml = `<div class="case-check-list">${d.case_results
          .map(
            (c) => `
            <div class="case-check-row">
              <span>${c.passed ? "✅" : "❌"} ${AE.escapeHtml(c.case)}</span>
              <span>${AE.escapeHtml(c.detail)}</span>
            </div>`
          )
          .join("")}</div>`;
      }
      slot.innerHTML = `
        <div class="quiz-feedback ${d.is_correct ? "ok" : "err"}">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
            <strong>${d.is_correct ? "✅ 回答正确" : `❌ 回答错误 · 期望：${AE.escapeHtml(d.expected_display)}`}</strong>
            <button type="button" class="link-btn" data-jump-chapter="${AE.escapeHtml(d.chapter_id)}">回看对应白皮书章节 →</button>
          </div>
          <div style="margin-top:6px;">${AE.formatInline(d.explanation)}</div>
          ${casesHtml}
        </div>
      `;
      slot.querySelector("[data-jump-chapter]").addEventListener("click", () => AE.openReading(d.chapter_id));
    }
  }

  async function renderQuizPaper(container, mode, scope, title, subtitle) {
    activeMode = mode;
    activeScope = scope;
    lastResult = null;
    container.innerHTML = `<div class="quiz-shell"><div class="card muted-text">加载题目中...</div></div>`;
    try {
      const res = await AE.api(`/api/quiz/questions?mode=${encodeURIComponent(mode)}&scope=${encodeURIComponent(scope)}`);
      activeQuestions = res.questions || [];
    } catch (err) {
      container.innerHTML = `<div class="quiz-shell"><div class="card">加载失败：${AE.escapeHtml(err.message)}</div></div>`;
      return;
    }

    if (!activeQuestions.length) {
      container.innerHTML = `
        <div class="quiz-shell">
          <div class="card" style="text-align:center;padding:36px;">
            <h2 style="margin-bottom:8px;">🎉 当前列表为空</h2>
            <p class="muted-text">太棒了，当前没有待重练题目！</p>
          </div>
        </div>`;
      return;
    }

    const dayOpts = AE.getData().days
      .map((d) => `<option value="${d.id}" ${d.id === scope ? "selected" : ""}>${AE.escapeHtml(d.week_day)} · ${AE.escapeHtml(d.title.slice(0, 22))}</option>`)
      .join("");

    container.innerHTML = `
      <div class="quiz-shell">
        <div class="section-header">
          <div>
            <h1>${AE.escapeHtml(title)}</h1>
            <p class="section-sub">${AE.escapeHtml(subtitle)}</p>
          </div>
          ${mode === "daily" ? `<select class="select-input" id="quiz-daily-select">${dayOpts}</select>` : ""}
        </div>

        <div id="quiz-result-banner"></div>
        <div id="quiz-q-list">${activeQuestions.map((q, i) => renderQuestionInputs(q, i)).join("")}</div>

        <div class="card" style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;">
          <span class="muted-text">共 ${activeQuestions.length} 题 · 及格线：≥ 80% 且 P0 红线题 100% 正确</span>
          <button type="button" class="btn btn-primary" id="btn-submit-quiz">提交并自动判分</button>
        </div>
      </div>
    `;

    const sel = container.querySelector("#quiz-daily-select");
    if (sel) {
      sel.addEventListener("change", () => {
        activeDailyDayId = sel.value;
        renderQuizPaper(container, "daily", sel.value, `每日微测 · ${sel.value}`, "与当天学习任务精准绑定，答错自动归入错题本。");
      });
    }

    container.querySelectorAll("[data-fill-starter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const q = activeQuestions.find((x) => x.id === btn.dataset.fillStarter);
        const ta = container.querySelector(`[data-code-q="${q.id}"]`);
        if (q && ta) ta.value = q.starter_code || "";
      });
    });

    container.querySelector("#btn-submit-quiz").addEventListener("click", async () => {
      const answers = collectAnswers(container, activeQuestions);
      try {
        const res = await AE.api("/api/quiz/submit", "POST", {
          mode: activeMode,
          scope: activeScope,
          question_ids: activeQuestions.map((q) => q.id),
          answers,
        });
        lastResult = res.result;
        AE.updateStats(null, res.quiz_summary);
        renderGradingFeedback(container, res.result);

        const banner = container.querySelector("#quiz-result-banner");
        const passed = res.result.passed;
        banner.innerHTML = `
          <div class="gate-banner ${passed ? "pass" : "fail"}">
            <div>
              <strong>${passed ? "🎉 通关成功！" : "📌 尚未达标（错题已自动收进错题本）"}</strong>
              <div style="font-size:13px;margin-top:3px;">
                得分：<strong>${res.result.score_pct}%</strong>（${res.result.correct}/${res.result.total}）
                · P0 红线：${res.result.p0_passed ? "100% 守住 ✅" : `${res.result.p0_correct}/${res.result.p0_total} 失守 ❌`}
              </div>
            </div>
            <div style="display:flex;gap:8px;">
              ${!passed ? `<button type="button" class="btn btn-ghost btn-xs" id="btn-go-wrong-after">去错题本复盘 →</button>` : ""}
              <button type="button" class="btn btn-primary btn-xs" id="btn-retry-quiz">重做本套</button>
            </div>
          </div>
          <div class="card" style="margin-bottom:14px;">
            <div class="card-header"><h3>本次分维度表现</h3></div>
            <div class="cap-bars">${res.result.dimension_profile
              .map(
                (d) => `
                <div class="cap-bar-row">
                  <span>${AE.escapeHtml(d.dimension)}</span>
                  <div class="cap-track"><div class="cap-fill" style="width:${d.pct}%"></div></div>
                  <strong>${d.pct}% (${d.correct}/${d.total})</strong>
                </div>`
              )
              .join("")}</div>
          </div>
        `;
        const wBtn = banner.querySelector("#btn-go-wrong-after");
        if (wBtn) wBtn.addEventListener("click", () => AE.navigate("quiz", "wrong"));
        banner.querySelector("#btn-retry-quiz").addEventListener("click", () =>
          renderQuizPaper(container, activeMode, activeScope, title, subtitle)
        );
        banner.scrollIntoView({ behavior: "smooth", block: "start" });
        AE.showToast(`判分完成：${res.result.score_pct}%`);
      } catch (err) {
        AE.showToast(`判分失败：${err.message}`);
      }
    });
  }

  async function renderStageHub(container) {
    container.innerHTML = `<div class="quiz-shell"><div class="card muted-text">加载考试中心...</div></div>`;
    try {
      historyCache = await AE.api("/api/quiz/history");
    } catch (err) {
      container.innerHTML = `<div class="quiz-shell"><div class="card">加载失败：${AE.escapeHtml(err.message)}</div></div>`;
      return;
    }

    const cap = historyCache.capability_profile || [];
    const attempts = historyCache.attempts || [];

    container.innerHTML = `
      <div class="quiz-shell">
        <div class="section-header">
          <div>
            <h1>阶段通关考试 & 8 维能力画像</h1>
            <p class="section-sub">及格硬门槛：总分 ≥ 80% 且 P0 安全红线题 100% 通过，全面检验理论与实操迁移能力。</p>
          </div>
        </div>

        <div class="stats-row-3" style="grid-template-columns:repeat(4,1fr);">
          <div class="stat-box">
            <div style="font-weight:700;margin-bottom:4px;">阶段一 · 入门筑基</div>
            <div class="muted-text" style="font-size:12px;margin-bottom:10px;">12 题 · 白皮书全览 / 冷启动 / Langfuse 基础</div>
            <button type="button" class="btn btn-primary btn-sm btn-block" data-exam="S1">开始 S1 通关考</button>
          </div>
          <div class="stat-box">
            <div style="font-weight:700;margin-bottom:4px;">阶段二 · 进阶深化</div>
            <div class="muted-text" style="font-size:12px;margin-bottom:10px;">12 题 · 沙箱 / pass^k / 置信区间 / 裁判校准</div>
            <button type="button" class="btn btn-primary btn-sm btn-block" data-exam="S2">开始 S2 通关考</button>
          </div>
          <div class="stat-box">
            <div style="font-weight:700;margin-bottom:4px;">阶段三 · 实战闭环</div>
            <div class="muted-text" style="font-size:12px;margin-bottom:10px;">12 题 · RAG 三节点 / 归因 / 红队正则 / CI 门禁</div>
            <button type="button" class="btn btn-primary btn-sm btn-block" data-exam="S3">开始 S3 通关考</button>
          </div>
          <div class="stat-box">
            <div style="font-weight:700;margin-bottom:4px;">综合摸底全卷</div>
            <div class="muted-text" style="font-size:12px;margin-bottom:10px;">16 题 · 覆盖全部 8 大能力维度与实操校验题</div>
            <button type="button" class="btn btn-success btn-sm btn-block" data-exam="ALL">开始综合摸底</button>
          </div>
        </div>

        <div class="card" style="margin-bottom:16px;">
          <div class="card-header"><h2>累计 8 维能力画像（自动聚合历史作答）</h2></div>
          <div class="cap-bars">${cap
            .map(
              (c) => `
              <div class="cap-bar-row">
                <span>${AE.escapeHtml(c.dimension)}</span>
                <div class="cap-track"><div class="cap-fill" style="width:${c.pct}%;background:${c.pct >= 80 ? "var(--btn-success-bg)" : c.total ? "var(--btn-primary-bg)" : "var(--border-strong)"}"></div></div>
                <strong>${c.total ? `${c.pct}% (${c.correct}/${c.total})` : "未测"}</strong>
              </div>`
            )
            .join("")}</div>
        </div>

        <div class="card">
          <div class="card-header"><h2>最近测验记录</h2></div>
          ${
            attempts.length
              ? `<div class="table-scroll"><table class="data-table"><thead><tr><th>模式</th><th>范围</th><th>得分</th><th>P0 红线</th><th>结论</th><th>时间</th></tr></thead><tbody>${attempts
                  .slice(0, 12)
                  .map(
                    (a) => `
                    <tr>
                      <td>${AE.escapeHtml(a.mode)}</td>
                      <td><strong>${AE.escapeHtml(a.scope)}</strong></td>
                      <td>${a.score_pct}% (${a.correct}/${a.total})</td>
                      <td>${a.p0_passed ? "✅ 100%" : "❌ 失守"}</td>
                      <td><span class="status-badge ${a.passed ? "status-done" : "status-blocked"}">${a.passed ? "通过" : "待巩固"}</span></td>
                      <td>${AE.escapeHtml(a.created_at)}</td>
                    </tr>`
                  )
                  .join("")}</tbody></table></div>`
              : `<div class="muted-text">暂无测验记录，点击上方任一试卷立即开考。</div>`
          }
        </div>
      </div>
    `;

    container.querySelectorAll("[data-exam]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sc = btn.dataset.exam;
        const labelMap = { S1: "阶段一通关考", S2: "阶段二通关考", S3: "阶段三通关考", ALL: "综合摸底全卷" };
        renderQuizPaper(container, "stage", sc, labelMap[sc], "及格线：≥ 80% 且 P0 红线题 100% 正确");
      });
    });
  }

  async function renderWrongBook(container) {
    container.innerHTML = `<div class="quiz-shell"><div class="card muted-text">加载错题本...</div></div>`;
    try {
      historyCache = await AE.api("/api/quiz/history");
    } catch (err) {
      container.innerHTML = `<div class="quiz-shell"><div class="card">加载失败：${AE.escapeHtml(err.message)}</div></div>`;
      return;
    }

    const wrong = historyCache.wrong_book || [];
    container.innerHTML = `
      <div class="quiz-shell">
        <div class="section-header">
          <div>
            <h1>错题本与薄弱点重练</h1>
            <p class="section-sub">自动收录所有答错题目；二次做对后自动移出错题本，支持一键跳转原白皮书章节。</p>
          </div>
          ${wrong.length ? `<button type="button" class="btn btn-primary btn-sm" id="btn-practice-wrong">重练全部错题（${wrong.length} 道）</button>` : ""}
        </div>
        ${
          wrong.length
            ? wrong
                .map(
                  (w) => `
                  <div class="quiz-card">
                    <div class="quiz-q-head">
                      <div style="display:flex;gap:6px;flex-wrap:wrap;">
                        <span class="status-badge status-blocked">错 ${w.wrong_count} 次</span>
                        <span class="status-badge status-todo">${AE.escapeHtml(w.dimension)}</span>
                        ${w.is_p0 ? `<span class="status-badge status-blocked">P0 红线</span>` : ""}
                      </div>
                      <button type="button" class="link-btn" data-wrong-chap="${AE.escapeHtml(w.chapter_id)}">回看对应白皮书章节 →</button>
                    </div>
                    <div class="quiz-q-title">${AE.formatInline(w.prompt)}</div>
                    <div class="quiz-feedback ok" style="margin-top:8px;">
                      <strong>解析：</strong>${AE.formatInline(w.explanation)}
                    </div>
                  </div>`
                )
                .join("")
            : `<div class="card" style="text-align:center;padding:36px;"><h3>🎉 错题本已清空</h3><p class="muted-text" style="margin-top:6px;">目前没有任何未消灭的错题，继续保持！</p></div>`
        }
      </div>
    `;

    const pBtn = container.querySelector("#btn-practice-wrong");
    if (pBtn) {
      pBtn.addEventListener("click", () =>
        renderQuizPaper(container, "wrong", "wrong_book", "错题本专项重练", "答对的题目将自动从错题本中消除 ✅")
      );
    }
    container.querySelectorAll("[data-wrong-chap]").forEach((btn) => {
      btn.addEventListener("click", () => AE.openReading(btn.dataset.wrongChap));
    });
  }

  function renderGates(container) {
    const data = AE.getData();
    const gatesState = data.state.gates;
    const masteredCount = data.gate_questions.filter((g) => gatesState[g.id]?.mastered).length;

    container.innerHTML = `
      <div class="quiz-shell">
        <div class="section-header">
          <div>
            <h1>架构师答辩自检（G1 – G12）</h1>
            <p class="section-sub">先独立作答，再展开核对要点并逐条勾选命中维度，系统自动计算要点命中率与归档状态。</p>
          </div>
          <span class="gate-summary-pill">已掌握 ${masteredCount} / ${data.gate_questions.length}</span>
        </div>
        <div id="gates-list-wrap">${data.gate_questions
          .map((g) => {
            const gs = gatesState[g.id] || { answer: "", mastered: false, checked_points: [] };
            const checkedSet = new Set(gs.checked_points || []);
            const pts = g.reference_points || [];
            const hitPct = pts.length ? Math.round((checkedSet.size / pts.length) * 100) : 0;
            return `
              <div class="gate-card ${gs.mastered ? "mastered" : ""}" data-gid="${AE.escapeHtml(g.id)}">
                <div class="gate-head">
                  <div class="gate-q">${AE.escapeHtml(g.id)}. ${AE.formatInline(g.question)}</div>
                  <div style="display:flex;gap:6px;align-items:center;flex-shrink:0;">
                    <span class="status-badge ${hitPct >= 75 ? "status-done" : "status-todo"}" data-hit-badge="${AE.escapeHtml(g.id)}">要点 ${checkedSet.size}/${pts.length} (${hitPct}%)</span>
                    <span class="gate-tag">${AE.escapeHtml(g.milestone)}</span>
                  </div>
                </div>
                <textarea rows="3" data-gate-ans="${AE.escapeHtml(g.id)}" placeholder="先写下你的架构师口述答辩思路（自动保存）...">${AE.escapeHtml(gs.answer || "")}</textarea>
                <div class="gate-actions">
                  <button type="button" class="btn btn-ghost btn-xs" data-toggle-ref="${AE.escapeHtml(g.id)}">展开要点自检清单 (${checkedSet.size}/${pts.length})</button>
                  <button type="button" class="btn ${gs.mastered ? "btn-success" : "btn-subtle"} btn-xs" data-toggle-master="${AE.escapeHtml(g.id)}">
                    ${gs.mastered ? "已掌握 ✓" : "标记为已掌握"}
                  </button>
                </div>
                <div class="gate-ref" id="gref-${AE.escapeHtml(g.id)}" style="display:none;">
                  <div style="font-size:12px;font-weight:700;color:var(--primary-text);margin-bottom:6px;">勾选你在回答中命中的核心要点：</div>
                  <div class="gate-checklist">${pts
                    .map(
                      (pt, idx) => `
                      <label class="gate-check-item">
                        <input type="checkbox" data-gpt-gid="${AE.escapeHtml(g.id)}" data-gpt-idx="${idx}" ${checkedSet.has(idx) ? "checked" : ""} />
                        <span>${AE.formatInline(pt)}</span>
                      </label>`
                    )
                    .join("")}</div>
                </div>
              </div>
            `;
          })
          .join("")}</div>
      </div>
    `;

    // Auto-save answers without resetting inputs
    container.querySelectorAll("[data-gate-ans]").forEach((ta) => {
      ta.addEventListener("input", () => {
        const gid = ta.dataset.gateAns;
        const val = ta.value;
        clearTimeout(gateTimers.get(gid));
        gateTimers.set(
          gid,
          setTimeout(async () => {
            const seq = (gateSeq.get(gid) || 0) + 1;
            gateSeq.set(gid, seq);
            try {
              const res = await AE.api(`/api/gates/${gid}`, "PATCH", { answer: val });
              if (gateSeq.get(gid) === seq) AE.setDataState(res.state);
            } catch (err) {
              AE.showToast(`保存答辩失败：${err.message}`);
            }
          }, 550)
        );
      });
    });

    container.querySelectorAll("[data-toggle-ref]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const box = container.querySelector(`#gref-${btn.dataset.toggleRef}`);
        box.style.display = box.style.display === "none" ? "block" : "none";
      });
    });

    container.querySelectorAll("[data-gpt-gid]").forEach((cb) => {
      cb.addEventListener("change", async () => {
        const gid = cb.dataset.gptGid;
        const checked = Array.from(container.querySelectorAll(`[data-gpt-gid="${gid}"]:checked`)).map((x) => Number(x.dataset.gptIdx));
        try {
          const res = await AE.api(`/api/gates/${gid}`, "PATCH", { checked_points: checked });
          AE.setDataState(res.state);
          const g = data.gate_questions.find((x) => x.id === gid);
          const tot = (g?.reference_points || []).length;
          const pct = tot ? Math.round((checked.length / tot) * 100) : 0;
          const badge = container.querySelector(`[data-hit-badge="${gid}"]`);
          if (badge) {
            badge.textContent = `要点 ${checked.length}/${tot} (${pct}%)`;
            badge.className = `status-badge ${pct >= 75 ? "status-done" : "status-todo"}`;
          }
        } catch (err) {
          AE.showToast(`保存失败：${err.message}`);
        }
      });
    });

    container.querySelectorAll("[data-toggle-master]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const gid = btn.dataset.toggleMaster;
        const cur = Boolean(AE.getData().state.gates[gid]?.mastered);
        try {
          const res = await AE.api(`/api/gates/${gid}`, "PATCH", { mastered: !cur });
          AE.setDataState(res.state);
          renderGates(container);
        } catch (err) {
          AE.showToast(`更新失败：${err.message}`);
        }
      });
    });
  }

  AE.quiz = {
    renderSubtab(sub, opts = {}) {
      if (sub === "daily") {
        const dayId = opts.dayId || activeDailyDayId || AE.getCurrentDayId();
        activeDailyDayId = dayId;
        renderQuizPaper(
          document.querySelector("#sub-quiz-daily"),
          "daily",
          dayId,
          `每日微测 · ${dayId}`,
          "与当前学习日主题强绑定（客观题 + 量化计算 + 调用记录排错 + JSON/正则实操校验）"
        );
      } else if (sub === "stage") {
        renderStageHub(document.querySelector("#sub-quiz-stage"));
      } else if (sub === "wrong") {
        renderWrongBook(document.querySelector("#sub-quiz-wrong"));
      } else if (sub === "gates") {
        renderGates(document.querySelector("#sub-quiz-gates"));
      }
    },
  };
})();
