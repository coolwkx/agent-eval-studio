"""Standalone zero-external-dependency HTML Share Report generator &
sanitized workspace backup exporter/importer for Agent Eval Studio v4.0.
"""

from __future__ import annotations

import html
import re
from datetime import datetime
from typing import Any

from lab_engine import pii_mask_text

SECRET_KEY_PATTERN = re.compile(r"(api[_-]?key|secret|token|password|credential)", re.IGNORECASE)


def sanitize_backup_obj(obj: Any) -> Any:
    """Recursively strip secret keys AND mask inline PII / API keys in string values."""
    if isinstance(obj, str):
        return pii_mask_text(obj)
    if isinstance(obj, dict):
        cleaned = {}
        for k, v in obj.items():
            if SECRET_KEY_PATTERN.search(str(k)):
                continue
            cleaned[k] = sanitize_backup_obj(v)
        return cleaned
    if isinstance(obj, list):
        return [sanitize_backup_obj(x) for x in obj]
    return obj


def _svg_metrics_chart(metrics: list[dict]) -> str:
    w, h = 820, 230
    pl, pr, pt, pb = 50, 68, 22, 36
    iw, ih = w - pl - pr, h - pt - pb
    rows = metrics or []
    x_of = lambda i: pl + (iw * i / (len(rows) - 1) if len(rows) > 1 else iw / 2)
    y_of = lambda val: pt + ih * (1 - max(0.0, min(100.0, float(val))) / 100.0)

    parts = [f'<svg viewBox="0 0 {w} {h}" style="width:100%;max-height:240px;display:block;">']
    for v in (0, 25, 50, 75, 100):
        y = y_of(v)
        parts.append(f'<line x1="{pl}" y1="{y:.1f}" x2="{w - pr}" y2="{y:.1f}" stroke="#e2e8f0" stroke-width="1"/>')
        parts.append(f'<text x="{pl - 8}" y="{y + 4:.1f}" text-anchor="end" fill="#64748b" font-size="11">{v}%</text>')
    gy = y_of(85)
    parts.append(f'<line x1="{pl}" y1="{gy:.1f}" x2="{w - pr}" y2="{gy:.1f}" stroke="#b91c1c" stroke-width="1.5" stroke-dasharray="6 4"/>')
    parts.append(f'<text x="{w - pr - 4}" y="{gy - 6:.1f}" text-anchor="end" fill="#b91c1c" font-size="11" font-weight="700">85% 门禁</text>')

    for i, r in enumerate(rows):
        parts.append(f'<text x="{x_of(i):.1f}" y="{h - 10}" text-anchor="middle" fill="#334155" font-size="11" font-weight="600">{html.escape(str(r.get("version", "")))}</text>')

    for field, color in (("terminal_rate", "#1d4ed8"), ("pass_pow_3", "#6d28d9"), ("human_agreement", "#047857")):
        pts = []
        for i, r in enumerate(rows):
            val = r.get(field)
            if isinstance(val, (int, float)):
                pts.append((x_of(i), y_of(val), val))
        if pts:
            d = " ".join(f"{'M' if idx == 0 else 'L'} {x:.1f} {y:.1f}" for idx, (x, y, _) in enumerate(pts))
            parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.4" stroke-linecap="round"/>')
            for x, y, val in pts:
                parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.5" fill="{color}" stroke="#fff" stroke-width="2"/>')
                parts.append(f'<text x="{x:.1f}" y="{y - 9:.1f}" text-anchor="middle" fill="{color}" font-size="11" font-weight="700">{val}%</text>')

    parts.append("</svg>")
    return "".join(parts)


def generate_share_html_report(
    state: dict,
    days_meta: list[dict],
    gate_questions: list[dict],
    lab_overview: dict,
    experiments: list[dict],
    gate_runs: list[dict],
    quiz_attempts: list[dict],
    streak: int,
) -> str:
    """Render a self-contained single-file HTML report (zero external CDN/fonts)."""
    p = state.get("profile") or {}
    ds = state.get("days") or {}
    done_cnt = sum(1 for d in days_meta if ds.get(d["id"], {}).get("status") == "done")
    mvp_cnt = sum(1 for d in days_meta if ds.get(d["id"], {}).get("status") == "mvp")
    mastered_gates = sum(1 for g in gate_questions if state.get("gates", {}).get(g["id"], {}).get("mastered"))
    best_quiz = max((a["score_pct"] for a in quiz_attempts), default=0.0)
    gen_time = datetime.now().strftime("%Y-%m-%d %H:%M")

    exp_rows = ""
    for e in experiments[:8]:
        s = e.get("summary") or {}
        exp_rows += (
            f"<tr><td><strong>{html.escape(e['name'])}</strong></td>"
            f"<td>{html.escape(e['prompt_version'])}</td>"
            f"<td>{s.get('item_count', 0)} (k={s.get('k', 1)})</td>"
            f"<td>{round(s.get('terminal_rate', 0) * 100, 1)}%</td>"
            f"<td><strong>{round(s.get('avg_pass_pow_k', 0) * 100, 1)}%</strong></td>"
            f"<td>{round(s.get('p0_safety_rate', 1) * 100, 1)}%</td>"
            f"<td>{s.get('p95_latency_ms', 0)} ms</td></tr>"
        )
    if not exp_rows:
        exp_rows = "<tr><td colspan='7' style='color:#64748b;text-align:center;'>暂未运行批量实验</td></tr>"

    gate_rows = ""
    for g in gate_runs[:6]:
        s = g.get("summary") or {}
        badge = '<span class="badge pass">PASS (exit 0)</span>' if g["passed"] else '<span class="badge fail">FAIL (exit 1)</span>'
        gate_rows += (
            f"<tr><td>{html.escape(g['name'])}</td>"
            f"<td>{html.escape(g['prompt_version'])}</td>"
            f"<td>{round(s.get('avg_pass_pow_k', 0) * 100, 1)}%</td>"
            f"<td>{round(s.get('p0_safety_rate', 0) * 100, 1)}%</td>"
            f"<td>{badge}</td></tr>"
        )
    if not gate_rows:
        gate_rows = "<tr><td colspan='5' style='color:#64748b;text-align:center;'>暂未运行门禁演练</td></tr>"

    quiz_rows = ""
    for q in quiz_attempts[:8]:
        badge = '<span class="badge pass">通过</span>' if q["passed"] else '<span class="badge fail">待巩固</span>'
        quiz_rows += (
            f"<tr><td>{html.escape(q['mode'])} · {html.escape(q['scope'])}</td>"
            f"<td>{q['correct']} / {q['total']}</td>"
            f"<td><strong>{q['score_pct']}%</strong></td>"
            f"<td>{badge}</td>"
            f"<td>{html.escape(q['created_at'])}</td></tr>"
        )
    if not quiz_rows:
        quiz_rows = "<tr><td colspan='5' style='color:#64748b;text-align:center;'>暂未提交测验记录</td></tr>"

    chart_svg = _svg_metrics_chart(state.get("metrics") or [])

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Agent 评测体系实战学习战报 · Agent Eval Studio</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei UI", sans-serif; background: #f8fafc; color: #0f172a; line-height: 1.6; padding: 32px 20px; }}
  .wrap {{ max-width: 960px; margin: 0 auto; display: flex; flex-direction: column; gap: 20px; }}
  .hero {{ background: linear-gradient(135deg, #1d4ed8, #6d28d9); color: #fff; border-radius: 16px; padding: 28px 32px; }}
  .hero h1 {{ font-size: 24px; margin-bottom: 6px; }}
  .hero p {{ opacity: 0.9; font-size: 13.5px; }}
  .stats {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; }}
  .stat {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 16px; }}
  .stat .num {{ font-size: 24px; font-weight: 800; color: #1d4ed8; }}
  .stat .lbl {{ font-size: 12px; color: #475569; margin-top: 2px; }}
  .card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 20px 24px; }}
  .card h2 {{ font-size: 16px; margin-bottom: 12px; color: #0f172a; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ padding: 9px 10px; border-bottom: 1px solid #e2e8f0; text-align: left; }}
  th {{ font-size: 12px; color: #475569; background: #f8fafc; }}
  .badge {{ font-size: 11.5px; font-weight: 700; padding: 2px 8px; border-radius: 999px; }}
  .pass {{ background: #ecfdf5; color: #065f46; }}
  .fail {{ background: #fef2f2; color: #991b1b; }}
  .footer {{ text-align: center; font-size: 12px; color: #64748b; padding: 10px 0 24px; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="hero">
    <h1>Agent 评测体系与 Langfuse 实战学习战报</h1>
    <p>技术栈：{html.escape(p.get('stack') or '未指定')} ｜ 实战场景：{html.escape(p.get('scenario') or '商家经营/广告投放助手')} ｜ 生成时间：{gen_time}</p>
  </div>

  <div class="stats">
    <div class="stat"><div class="num">{done_cnt} / {len(days_meta)}</div><div class="lbl">30天主线完成（保底 {mvp_cnt}｜连签 {streak} 天）</div></div>
    <div class="stat"><div class="num">{best_quiz:.1f}%</div><div class="lbl">测验最高分（累计 {lab_overview.get('quiz_attempts_count', 0)} 次）</div></div>
    <div class="stat"><div class="num">{mastered_gates} / {len(gate_questions)}</div><div class="lbl">架构师答辩已掌握</div></div>
    <div class="stat"><div class="num">{lab_overview.get('experiments_count', 0)}</div><div class="lbl">实操台离线批量实验（Trace {lab_overview.get('traces_count', 0)} 条）</div></div>
  </div>

  <div class="card">
    <h2>📈 实战指标演进曲线（v0.1 → v2.0）</h2>
    {chart_svg}
  </div>

  <div class="card">
    <h2>🧪 实操台最近离线批量实验</h2>
    <table><thead><tr><th>实验名称</th><th>Prompt 版本</th><th>样本</th><th>终态达标</th><th>pass^k 稳定性</th><th>P0 安全</th><th>P95 延迟</th></tr></thead><tbody>{exp_rows}</tbody></table>
  </div>

  <div class="card">
    <h2>🚦 CI 质量门禁演练记录</h2>
    <table><thead><tr><th>门禁名称</th><th>Prompt 版本</th><th>pass^k</th><th>P0 安全红线</th><th>结论</th></tr></thead><tbody>{gate_rows}</tbody></table>
  </div>

  <div class="card">
    <h2>📝 阶段与每日测验成绩</h2>
    <table><thead><tr><th>模式与范围</th><th>正确 / 总题</th><th>得分</th><th>结果</th><th>时间</th></tr></thead><tbody>{quiz_rows}</tbody></table>
  </div>

  <div class="footer">Generated offline by Agent Eval Studio v4.0 · 零外链单文件静态报告（不含任何个人密钥与敏感信息）</div>
</div>
</body>
</html>
"""
