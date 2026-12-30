r"""Zero-dependency local HTTP server for Agent Eval Studio v4.0.

Combines:
- 30-day structured learning & atomic `state.json` -> `daily_checkin.md` sync
- Multi-workspace isolation (primary progress vs resettable demo sandbox)
- 66-question auto-graded Quiz & Wrong-Answer Book engine (`quiz_bank.py`)
- Offline-first Mini Agent Eval Workbench (`lab_db.py` + `lab_engine.py`, SQLite)
- Standalone HTML share report & clean shareable `.zip` source package export
- Strict local-only security by default + optional LAN `--host 0.0.0.0 --token`
"""

from __future__ import annotations

import argparse
import hmac
import json
import math
import mimetypes
import os
import re
import shutil
import sys
import threading
import time
import uuid
import webbrowser
from datetime import date, datetime
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse

BASE_DIR = Path(__file__).resolve().parent
ROOT_DIR = BASE_DIR.parent
DATA_DIR = BASE_DIR / "data"
STATE_FILE = DATA_DIR / "state.json"
UPLOADS_DIR = BASE_DIR / "uploads"
STATIC_DIR = BASE_DIR / "static"
MARKDOWN_FILE = ROOT_DIR / "daily_checkin.md"

sys.path.insert(0, str(BASE_DIR))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from curriculum import DAYS, GATE_QUESTIONS, HANDBOOK_SECTIONS, STAGES  # noqa: E402
from lab_db import LabDB  # noqa: E402
from lab_engine import (  # noqa: E402
    attach_human_diagnostics,
    build_human_diagnostics,
    compare_experiments,
    compute_experiment_calibration,
    create_stratified_annotation_batch,
    pii_mask_obj,
    run_batch_experiment,
    run_ci_quality_gate,
    run_single_sandbox,
    simulate_online_patrol,
    stream_batch_experiment,
    stream_ci_quality_gate,
    stream_online_patrol,
    stream_single_sandbox,
)
from library_data import DAY_RESOURCE_MAP, DEFAULT_WEB_BOOKMARKS, WHITEPAPER_READINGS  # noqa: E402
from quiz_bank import (  # noqa: E402
    DIMENSIONS as QUIZ_DIMENSIONS,
    QUESTIONS_BY_ID,
    compute_cumulative_capability,
    grade_quiz_submission,
    select_questions,
)
from share_report import generate_share_html_report, sanitize_backup_obj  # noqa: E402

STATE_LOCK = threading.Lock()
DAYS_BY_ID = {d["id"]: d for d in DAYS}
GATES_BY_ID = {g["id"]: g for g in GATE_QUESTIONS}
READINGS_BY_ID = {r["id"]: r for r in WHITEPAPER_READINGS}

MAX_BODY_BYTES = 2 * 1024 * 1024  # 2 MiB for JSON API calls (dataset imports / backup restore)
MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MiB per uploaded file
MAX_LOGS = 200
MAX_METRICS_ROWS = 50
ALLOWED_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}

ALLOWED_UPLOAD_EXTS = {
    ".pdf", ".md", ".markdown", ".txt", ".json", ".py", ".ts", ".js",
    ".yaml", ".yml", ".csv", ".png", ".jpg", ".jpeg", ".webp", ".gif",
    ".html", ".htm", ".log", ".sql",
}
TEXT_PREVIEW_EXTS = {
    ".md", ".markdown", ".txt", ".json", ".py", ".ts", ".js",
    ".yaml", ".yml", ".csv", ".log", ".sql",
}
IMAGE_PREVIEW_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}

DAY_ROUTE_RE = re.compile(r"^/api/days/(D\d+)$")
DAY_UPLOAD_RE = re.compile(r"^/api/days/(D\d+)/files$")
DAY_FILE_DEL_RE = re.compile(r"^/api/days/(D\d+)/files/([a-zA-Z0-9_-]+)$")
LIB_FILE_DEL_RE = re.compile(r"^/api/library/files/([a-zA-Z0-9_-]+)$")
BOOKMARK_DEL_RE = re.compile(r"^/api/library/bookmarks/([a-zA-Z0-9_-]+)$")
GATE_ROUTE_RE = re.compile(r"^/api/gates/(G\d+)$")
READING_COMPLETE_RE = re.compile(r"^/api/readings/([a-zA-Z0-9_-]+)/complete$")
SERVE_UPLOAD_RE = re.compile(r"^/api/files/(day/D\d+|library)/([^/]+)$")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Lab Workbench routes
LAB_TRACE_DETAIL_RE = re.compile(r"^/api/lab/traces/([a-zA-Z0-9_-]+)$")
LAB_TRACE_EXPORT_RE = re.compile(r"^/api/lab/traces/([a-zA-Z0-9_-]+)/export-langfuse$")
LAB_TRACE_TO_DS_RE = re.compile(r"^/api/lab/traces/([a-zA-Z0-9_-]+)/add-to-dataset$")
LAB_DATASET_DETAIL_RE = re.compile(r"^/api/lab/datasets/([a-zA-Z0-9_-]+)$")
LAB_DATASET_FREEZE_RE = re.compile(r"^/api/lab/datasets/([a-zA-Z0-9_-]+)/freeze$")
LAB_DATASET_ITEMS_RE = re.compile(r"^/api/lab/datasets/([a-zA-Z0-9_-]+)/items$")
LAB_DATASET_IMPORT_RE = re.compile(r"^/api/lab/datasets/([a-zA-Z0-9_-]+)/import-json$")
LAB_ITEM_MUTATE_RE = re.compile(r"^/api/lab/datasets/items/([a-zA-Z0-9_-]+)$")
LAB_EXP_DETAIL_RE = re.compile(r"^/api/lab/experiments/([a-zA-Z0-9_-]+)$")
LAB_EXP_SYNC_RE = re.compile(r"^/api/lab/experiments/([a-zA-Z0-9_-]+)/sync-metrics$")
LAB_ANN_ITEM_RE = re.compile(r"^/api/lab/annotations/([a-zA-Z0-9_-]+)$")

STATUS_LABELS = {
    "todo": "⬜ 待开始",
    "in_progress": "🔄 进行中",
    "mvp": "🟡 保底打卡",
    "blocked": "🚧 已阻塞",
    "done": "✅ 已完成",
}

_LAB_DB_CACHE: dict[str, LabDB] = {}


class LearningHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address, RequestHandlerClass, allow_lan: bool = False, access_token: str = ""):
        self.allow_lan = allow_lan
        self.access_token = access_token
        super().__init__(server_address, RequestHandlerClass)


def configure_runtime_paths(data_dir: Path | str | None = None) -> None:
    """Point runtime data paths to a custom directory (cleanly decoupled from repo)."""
    global DATA_DIR, STATE_FILE, UPLOADS_DIR, MARKDOWN_FILE
    if data_dir is not None:
        d = Path(data_dir).resolve()
        DATA_DIR = d
        STATE_FILE = d / "state.json"
        UPLOADS_DIR = d / "uploads"
        MARKDOWN_FILE = d / "daily_checkin.md"
    else:
        DATA_DIR = BASE_DIR / "data"
        STATE_FILE = DATA_DIR / "state.json"
        UPLOADS_DIR = BASE_DIR / "uploads"
        MARKDOWN_FILE = ROOT_DIR / "daily_checkin.md"
    _LAB_DB_CACHE.clear()


def today_str() -> str:
    return date.today().isoformat()


def now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def md_cell(value: object, max_len: int | None = None) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ").strip()
    if max_len is not None and len(text) > max_len:
        text = text[: max_len - 1] + "…"
    text = text.replace("|", r"\|").replace("`", r"\`")
    return text


def md_line(value: object) -> str:
    text = "" if value is None else str(value)
    return text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ").strip()


def sanitize_filename(raw_name: str) -> tuple[str, str]:
    base = Path(raw_name.replace("\\", "/")).name.strip()
    base = re.sub(r"[\x00-\x1f<>:\"/\\|?*]", "_", base)
    if not base or base in (".", ".."):
        raise ValueError("Invalid filename")
    ext = Path(base).suffix.lower()
    if ext not in ALLOWED_UPLOAD_EXTS:
        allowed_str = ", ".join(sorted(ALLOWED_UPLOAD_EXTS))
        raise ValueError(f"不支持的文件类型 `{ext or '(无扩展名)'}`，支持：{allowed_str}")
    return base[:140], ext


def file_preview_kind(ext: str) -> str:
    ext = ext.lower()
    if ext == ".pdf":
        return "pdf"
    if ext in IMAGE_PREVIEW_EXTS:
        return "image"
    if ext in TEXT_PREVIEW_EXTS:
        return "text"
    if ext in (".html", ".htm"):
        return "html"
    return "download"


# =====================================================================
# Multi-Workspace Management (Zero Impact on Primary User state.json)
# =====================================================================
def _workspaces_meta_path() -> Path:
    return DATA_DIR / "workspaces.json"


def load_workspaces_meta() -> dict:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    meta_path = _workspaces_meta_path()
    default_meta = {
        "active": "default",
        "items": [
            {"id": "default", "name": "我的正式进度", "kind": "primary", "created_at": today_str()},
            {"id": "demo", "name": "演示沙箱（可随时重置）", "kind": "demo", "created_at": today_str()},
        ],
    }
    if not meta_path.exists():
        _atomic_write_text(meta_path, json.dumps(default_meta, ensure_ascii=False, indent=2) + "\n")
        return default_meta
    try:
        raw = json.loads(meta_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
            return default_meta
        ids = {x.get("id") for x in raw["items"] if isinstance(x, dict)}
        if "default" not in ids:
            raw["items"].insert(0, default_meta["items"][0])
        if "demo" not in ids:
            raw["items"].append(default_meta["items"][1])
        if raw.get("active") not in {x["id"] for x in raw["items"]}:
            raw["active"] = "default"
        return raw
    except (OSError, json.JSONDecodeError):
        return default_meta


def save_workspaces_meta(meta: dict) -> None:
    _atomic_write_text(_workspaces_meta_path(), json.dumps(meta, ensure_ascii=False, indent=2) + "\n")


def get_workspace_paths(ws_id: str | None = None) -> tuple[str, Path, Path, Path, Path]:
    """Return (ws_id, state_file, lab_db_file, uploads_dir, markdown_file)."""
    meta = load_workspaces_meta()
    active_id = ws_id or meta["active"]
    if active_id == "default":
        return ("default", STATE_FILE, DATA_DIR / "lab.db", UPLOADS_DIR, MARKDOWN_FILE)
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", active_id) or "demo"
    ws_dir = DATA_DIR / "workspaces" / safe_id
    return (
        safe_id,
        ws_dir / "state.json",
        ws_dir / "lab.db",
        ws_dir / "uploads",
        ws_dir / "daily_checkin.md",
    )


def get_lab_db(ws_id: str | None = None) -> LabDB:
    _, _, db_path, _, _ = get_workspace_paths(ws_id)
    key = str(db_path.resolve())
    cached = _LAB_DB_CACHE.get(key)
    if cached is not None and db_path.exists():
        return cached
    db = LabDB(db_path)
    _LAB_DB_CACHE[key] = db
    return db


# =====================================================================
# State Schema & Atomic Persistence
# =====================================================================
def build_default_state() -> dict:
    days_state = {}
    for d in DAYS:
        days_state[d["id"]] = {
            "status": "in_progress" if d["id"] == "D1" else "todo",
            "completed_subtasks": [],
            "notes": "",
            "deliverable_link": "",
            "attachments": [],
            "blocker_reason": "",
            "completed_at": "",
            "updated_at": now_iso() if d["id"] == "D1" else "",
        }

    metrics = [
        {
            "id": "m1",
            "version": "v0.1 Baseline",
            "stage_day": "W2-D8",
            "dataset_size": "20",
            "terminal_rate": None,
            "pass_pow_3": None,
            "human_agreement": None,
            "latency_cost": "",
            "notes": "首次离线基线实验（10正常/6边界/4红线）",
        },
        {
            "id": "m2",
            "version": "v0.2 Prompt优化",
            "stage_day": "W2-D9",
            "dataset_size": "20",
            "terminal_rate": None,
            "pass_pow_3": None,
            "human_agreement": None,
            "latency_cost": "",
            "notes": "修复首轮退化 Case",
        },
        {
            "id": "m3",
            "version": "v1.0 扩量沙箱版",
            "stage_day": "W4-D16",
            "dataset_size": "50",
            "terminal_rate": None,
            "pass_pow_3": None,
            "human_agreement": None,
            "latency_cost": "",
            "notes": "引入 Mock 故障注入与无偏 pass@k / pass^3",
        },
        {
            "id": "m4",
            "version": "v1.1 裁判校准版",
            "stage_day": "W4-D19",
            "dataset_size": "50",
            "terminal_rate": None,
            "pass_pow_3": None,
            "human_agreement": None,
            "latency_cost": "",
            "notes": "完成人工盲标与 Judge 校准（一致率 ≥85%，Kappa ≥0.80）",
        },
        {
            "id": "m5",
            "version": "v2.0 生产闭环版",
            "stage_day": "W6-D29",
            "dataset_size": "60",
            "terminal_rate": None,
            "pass_pow_3": None,
            "human_agreement": None,
            "latency_cost": "",
            "notes": "50冻结+5线上回流+5SOP变更；归因定责 + CI门禁",
        },
    ]

    gates_state = {
        g["id"]: {"answer": "", "mastered": False, "checked_points": [], "updated_at": ""}
        for g in GATE_QUESTIONS
    }

    return {
        "created_at": today_str(),
        "updated_at": now_iso(),
        "profile": {
            "stack": "",
            "scenario": "",
            "langfuse_mode": "",
            "target_model": "",
            "judge_model": "",
        },
        "days": days_state,
        "metrics": metrics,
        "gates": gates_state,
        "read_chapters": [],
        "library_files": [],
        "web_bookmarks": [dict(b) for b in DEFAULT_WEB_BOOKMARKS],
        "checkin_dates": [],
        "logs": [
            {
                "date": today_str(),
                "text": "初始化 Agent Eval Studio v4.0 实战平台，开启「学 → 测 → 练」闭环。",
            }
        ],
    }


def ensure_state_schema(state: dict) -> dict:
    """Smoothly migrate existing state.json without losing any prior user progress."""
    default = build_default_state()
    if not isinstance(state, dict):
        return default

    for key, val in default.items():
        if key not in state or not isinstance(state[key], type(val)):
            state[key] = val

    for k, v in default["profile"].items():
        if k not in state["profile"] or not isinstance(state["profile"][k], str):
            state["profile"][k] = v

    for d_id, d_val in default["days"].items():
        if d_id not in state["days"] or not isinstance(state["days"][d_id], dict):
            state["days"][d_id] = d_val
        else:
            for fk, fv in d_val.items():
                if fk not in state["days"][d_id] or not isinstance(state["days"][d_id][fk], type(fv)):
                    state["days"][d_id][fk] = fv
            if state["days"][d_id]["status"] not in STATUS_LABELS:
                state["days"][d_id]["status"] = "todo"

    for g_id, g_val in default["gates"].items():
        if g_id not in state["gates"] or not isinstance(state["gates"][g_id], dict):
            state["gates"][g_id] = g_val
        else:
            for fk, fv in g_val.items():
                if fk not in state["gates"][g_id] or not isinstance(state["gates"][g_id][fk], type(fv)):
                    state["gates"][g_id][fk] = fv

    state["read_chapters"] = [
        r for r in state.get("read_chapters", []) if isinstance(r, str) and r in READINGS_BY_ID
    ]

    for m in state.get("metrics", []):
        if (
            isinstance(m, dict)
            and m.get("id") == "m5"
            and m.get("dataset_size") == "55+"
            and m.get("terminal_rate") is None
            and m.get("pass_pow_3") is None
            and m.get("human_agreement") is None
        ):
            m["dataset_size"] = "60"

    if len(state["logs"]) > MAX_LOGS:
        state["logs"] = state["logs"][-MAX_LOGS:]

    return state


def _atomic_write_text(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(f".{target.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with tmp_path.open("w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        last_err: Exception | None = None
        for attempt in range(6):
            try:
                os.replace(tmp_path, target)
                return
            except PermissionError as exc:
                last_err = exc
                time.sleep(0.02 * (attempt + 1))
        if last_err is not None:
            raise last_err
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def load_state(ws_id: str | None = None) -> dict:
    _, state_file, _, _, _ = get_workspace_paths(ws_id)
    state_file.parent.mkdir(parents=True, exist_ok=True)
    if not state_file.exists():
        state = build_default_state()
        save_state(state, ws_id=ws_id)
        return state
    try:
        with state_file.open("r", encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            raise ValueError("Top-level state JSON must be an object")
        return ensure_state_schema(raw)
    except (json.JSONDecodeError, OSError, ValueError):
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = state_file.with_name(f"{state_file.name}.{ts}.corrupt")
        try:
            shutil.copy2(state_file, backup)
        except OSError:
            pass
        state = build_default_state()
        state["logs"].append(
            {
                "date": today_str(),
                "text": f"检测到 state.json 损坏，已备份至 {backup.name} 并恢复安全默认状态。",
            }
        )
        save_state(state, ws_id=ws_id)
        return state


def save_state(state: dict, ws_id: str | None = None) -> None:
    """Transactional save: render Markdown in memory first, then atomically replace JSON & MD."""
    _, state_file, _, _, md_file = get_workspace_paths(ws_id)
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = now_iso()
    if isinstance(state.get("logs"), list) and len(state["logs"]) > MAX_LOGS:
        state["logs"] = state["logs"][-MAX_LOGS:]

    md_text = render_markdown(state)
    json_text = json.dumps(state, ensure_ascii=False, indent=2) + "\n"

    _atomic_write_text(state_file, json_text)
    _atomic_write_text(md_file, md_text)


def compute_streak(checkin_dates: list | None, today: date | None = None) -> int:
    if not checkin_dates or not isinstance(checkin_dates, list):
        return 0
    ref_today = today or date.today()
    valid_dates: set[date] = set()
    for raw in checkin_dates:
        if not isinstance(raw, str) or not ISO_DATE_RE.match(raw):
            continue
        try:
            parsed = date.fromisoformat(raw)
        except ValueError:
            continue
        if parsed <= ref_today:
            valid_dates.add(parsed)

    if not valid_dates:
        return 0
    ordered = sorted(valid_dates, reverse=True)
    latest = ordered[0]
    if (ref_today - latest).days > 1:
        return 0

    streak = 1
    prev = latest
    for cur in ordered[1:]:
        if (prev - cur).days == 1:
            streak += 1
            prev = cur
        else:
            break
    return streak


def progress_bar(done: int, total: int, width: int = 10) -> str:
    filled = round((done / total) * width) if total else 0
    return "[" + ("█" * filled) + ("░" * (width - filled)) + "]"


def fmt_pct(val: object) -> str:
    if val is None or val == "":
        return "-"
    return f"{val}%"


def render_markdown(state: dict) -> str:
    profile = state["profile"]
    days_state = state["days"]

    done_total = sum(1 for d in DAYS if days_state[d["id"]]["status"] == "done")
    mvp_total = sum(1 for d in DAYS if days_state[d["id"]]["status"] == "mvp")
    pct = round((done_total / len(DAYS)) * 100) if DAYS else 0
    streak = compute_streak(state.get("checkin_dates", []))

    stage_counts = {}
    for s in STAGES:
        s_days = [d for d in DAYS if d["stage"] == s["id"]]
        s_done = sum(1 for d in s_days if days_state[d["id"]]["status"] == "done")
        stage_counts[s["id"]] = (s_done, len(s_days))

    push_rows = []
    priority_order = {"blocked": 0, "in_progress": 1, "mvp": 2}
    active_items = [d for d in DAYS if days_state[d["id"]]["status"] in priority_order]
    active_items.sort(key=lambda d: (priority_order[days_state[d["id"]]["status"]], d["day_num"]))
    for d in active_items:
        st = days_state[d["id"]]
        gap = (
            st["blocker_reason"].strip()
            if st["blocker_reason"].strip()
            else (
                "已完成 15 分钟保底线，待补齐完整交付物"
                if st["status"] == "mvp"
                else "按今日任务子步骤推进中"
            )
        )
        push_rows.append(
            f"| **{d['week_day']}** | {STATUS_LABELS[st['status']]} | {md_cell(gap)} | {md_cell(d['push_hint'])} |"
        )
    if not push_rows:
        push_rows.append("| - | 🎉 全部清空 | 当前无未完成/阻塞任务 | 选择下一日继续推进或进行阶段复盘 |")

    lines = [
        "# Agent 评测体系与 Langfuse 实战 · 每日任务打卡作战表（实时同步版）",
        "",
        f"> **自动同步说明**：本文件与 Agent Eval Studio v4.0（`learning_system/data/state.json`）实时同步。最近更新时间：`{md_cell(state['updated_at'])}`。",
        "> 启动本地平台：双击工作区根目录的 `启动学习系统.bat`，浏览器自动打开 `http://127.0.0.1:8765`。",
        "",
        "---",
        "",
        "## 🎯 项目实战档案",
        "",
        "| 配置项 | 当前设定 |",
        "| :--- | :--- |",
        f"| **实战技术栈** | {md_cell(profile['stack'] or '待确认（Python / TypeScript）')} |",
        f"| **目标业务场景** | {md_cell(profile['scenario'] or '待确认（如商家经营 / 客服 / RAG）')} |",
        f"| **Langfuse 部署模式** | {md_cell(profile['langfuse_mode'] or '待确认（本地 Docker v3 / Cloud SaaS）')} |",
        f"| **待测模型** | {md_cell(profile['target_model'] or '待确认')} |",
        f"| **裁判模型（Judge）** | {md_cell(profile['judge_model'] or '待确认')} |",
        "",
        "---",
        "",
        "## 📊 总进度看板",
        "",
        f"- **总完成度**：`{done_total} / {len(DAYS)}`（{pct}%）`{progress_bar(done_total, len(DAYS))}` ｜ 保底待补：`{mvp_total}` ｜ 连续打卡：`{streak}` 天 ｜ 精读章节：`{len(state.get('read_chapters', []))}/{len(WHITEPAPER_READINGS)}`",
    ]
    for s in STAGES:
        sd, stot = stage_counts[s["id"]]
        lines.append(f"  - {s['name']}（{s['weeks']}）：`{sd} / {stot}`")

    lines += [
        "",
        "### 🔥 未完成 / 阻塞任务推进队列（Active Push Queue）",
        "",
        "| 任务 | 当前状态 | 卡点 / 缺口 | 下一步最小推进动作（≤15 分钟） |",
        "| :---: | :---: | :--- | :--- |",
        *push_rows,
        "",
        "---",
        "",
        "## 📈 实战指标演进记录",
        "",
        "| 里程碑版本 | 节点 | 数据集 | 终态达标率 | 稳定性 `pass^3` | 人机一致率 | P95 延迟 / 成本 | 关键改动说明 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]

    for m in state.get("metrics", []):
        lines.append(
            f"| {md_cell(m.get('version'))} | {md_cell(m.get('stage_day'))} | {md_cell(m.get('dataset_size') or '-')} | "
            f"{md_cell(fmt_pct(m.get('terminal_rate')))} | {md_cell(fmt_pct(m.get('pass_pow_3')))} | "
            f"{md_cell(fmt_pct(m.get('human_agreement')))} | {md_cell(m.get('latency_cost') or '-')} | {md_cell(m.get('notes') or '-')} |"
        )

    for s in STAGES:
        lines += [
            "",
            "---",
            "",
            f"## {s['name']}（{s['weeks']}｜{s['subtitle']}）",
            "",
            "| 周期 | 状态 | 耗时 | 核心任务 | 达标交付物 | 15分钟保底线 | 完成日期、已交文件与备注 |",
            "| :---: | :---: | :---: | :--- | :--- | :--- | :--- |",
        ]
        for d in [x for x in DAYS if x["stage"] == s["id"]]:
            st = days_state[d["id"]]
            done_subs = len(st["completed_subtasks"])
            tot_subs = len(d["subtasks"])
            note_parts = []
            if st["completed_at"]:
                note_parts.append(f"完成:{st['completed_at']}")
            note_parts.append(f"步骤:{done_subs}/{tot_subs}")
            atts = st.get("attachments") or []
            if atts:
                names = ", ".join(a.get("original_name", "") for a in atts[:3])
                note_parts.append(f"附件({len(atts)}):{names}")
            if st["deliverable_link"]:
                note_parts.append(f"交付:{st['deliverable_link']}")
            if st["blocker_reason"]:
                note_parts.append(f"卡点:{st['blocker_reason']}")
            elif st["notes"]:
                first_line = st["notes"].strip().splitlines()[0][:50]
                note_parts.append(f"笔记:{first_line}")
            remark = md_cell(" · ".join(note_parts))
            lines.append(
                f"| **{d['week_day']}** | {STATUS_LABELS[st['status']]} | {d['minutes']}m | "
                f"{md_cell(d['title'])} | {md_cell(d['deliverable'])} | {md_cell(d['mvp_15min'])} | {remark} |"
            )

        s_gates = [g for g in GATE_QUESTIONS if g["stage"] == s["id"]]
        lines.append("")
        lines.append(f"> **🎓 {s['name']} 通关自检进度**：")
        for g in s_gates:
            gs = state["gates"][g["id"]]
            mark = "✅" if gs["mastered"] else "⬜"
            hits = len(gs.get("checked_points") or [])
            tot_pts = len(g.get("reference_points") or [])
            lines.append(f"> - {mark} `{g['id']}`（{md_line(g['milestone'])} · 要点 {hits}/{tot_pts}）{md_line(g['question'])}")

    lines += [
        "",
        "---",
        "",
        "## 📝 每日推进与复盘日志",
        "",
    ]
    for entry in state.get("logs", [])[-30:]:
        lines.append(f"- **{md_line(entry.get('date', ''))}**：{md_line(entry.get('text', ''))}")

    return "\n".join(lines) + "\n"


def sync_markdown(state: dict, ws_id: str | None = None) -> Path:
    _, _, _, _, md_file = get_workspace_paths(ws_id)
    _atomic_write_text(md_file, render_markdown(state))
    return md_file


def validate_metrics_payload(metrics: object) -> tuple[bool, list[dict] | str]:
    if not isinstance(metrics, list) or len(metrics) == 0 or len(metrics) > MAX_METRICS_ROWS:
        return False, f"metrics must be a non-empty list (max {MAX_METRICS_ROWS} items)"

    cleaned: list[dict] = []
    for idx, item in enumerate(metrics):
        if not isinstance(item, dict):
            return False, f"metrics[{idx}] must be an object"

        version = item.get("version")
        stage_day = item.get("stage_day")
        if not isinstance(version, str) or not version.strip():
            return False, f"metrics[{idx}].version must be a non-empty string"
        if not isinstance(stage_day, str) or not stage_day.strip():
            return False, f"metrics[{idx}].stage_day must be a non-empty string"

        row_id = item.get("id", f"m{idx + 1}")
        if not isinstance(row_id, str) or not row_id.strip():
            return False, f"metrics[{idx}].id must be a non-empty string"

        dataset_size = item.get("dataset_size", "")
        latency_cost = item.get("latency_cost", "")
        notes = item.get("notes", "")
        if not isinstance(dataset_size, str) or not isinstance(latency_cost, str) or not isinstance(notes, str):
            return False, f"metrics[{idx}] text fields must be strings"

        parsed_nums: dict[str, float | None] = {}
        for num_field in ("terminal_rate", "pass_pow_3", "human_agreement"):
            raw = item.get(num_field)
            if raw is None or raw == "":
                parsed_nums[num_field] = None
            elif isinstance(raw, bool) or not isinstance(raw, (int, float)):
                return False, f"metrics[{idx}].{num_field} must be a number in [0, 100] or null"
            else:
                fval = float(raw)
                if math.isnan(fval) or math.isinf(fval) or not (0.0 <= fval <= 100.0):
                    return False, f"metrics[{idx}].{num_field} out of range [0, 100]"
                parsed_nums[num_field] = round(fval, 2)

        cleaned.append(
            {
                "id": row_id.strip()[:40],
                "version": version.strip()[:80],
                "stage_day": stage_day.strip()[:40],
                "dataset_size": dataset_size.strip()[:40],
                "terminal_rate": parsed_nums["terminal_rate"],
                "pass_pow_3": parsed_nums["pass_pow_3"],
                "human_agreement": parsed_nums["human_agreement"],
                "latency_cost": latency_cost.strip()[:80],
                "notes": notes.strip()[:300],
            }
        )
    return True, cleaned


def parse_int_param(raw: Any, name: str, default: int, min_val: int | None = None, max_val: int | None = None) -> int:
    if raw is None or raw == "":
        return default
    if isinstance(raw, bool):
        raise ValueError(f"{name} 必须为整数，不能为布尔值")
    if isinstance(raw, float) and not raw.is_integer():
        raise ValueError(f"{name} 必须为整数")
    try:
        val = int(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{name} 必须为有效整数") from None
    if min_val is not None and val < min_val:
        raise ValueError(f"{name} 不能小于 {min_val}")
    if max_val is not None and val > max_val:
        raise ValueError(f"{name} 不能大于 {max_val}")
    return val


def parse_float_param(raw: Any, name: str, default: float, min_val: float | None = None, max_val: float | None = None) -> float:
    if raw is None or raw == "":
        return default
    if isinstance(raw, bool):
        raise ValueError(f"{name} 必须为数字，不能为布尔值")
    try:
        val = float(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{name} 必须为有效数字") from None
    if math.isnan(val) or math.isinf(val):
        raise ValueError(f"{name} 不能为 NaN 或 Infinity")
    if min_val is not None and val < min_val:
        raise ValueError(f"{name} 不能小于 {min_val}")
    if max_val is not None and val > max_val:
        raise ValueError(f"{name} 不能大于 {max_val}")
    return val


def validate_backup_records(
    quiz_attempts: Any,
    experiments: Any,
    gate_runs: Any,
) -> tuple[bool, str]:
    if quiz_attempts is not None:
        if not isinstance(quiz_attempts, list):
            return False, "quiz_attempts 必须为数组"
        for idx, q in enumerate(quiz_attempts):
            if not isinstance(q, dict) or not isinstance(q.get("id"), str) or not isinstance(q.get("mode"), str) or not isinstance(q.get("scope"), str):
                return False, f"quiz_attempts[{idx}] 缺少必填字段 id/mode/scope"
            try:
                parse_int_param(q.get("total"), f"quiz_attempts[{idx}].total", 0, min_val=0)
                parse_int_param(q.get("correct"), f"quiz_attempts[{idx}].correct", 0, min_val=0)
                parse_float_param(q.get("score_pct"), f"quiz_attempts[{idx}].score_pct", 0.0, min_val=0.0, max_val=100.0)
            except ValueError as exc:
                return False, str(exc)

    if experiments is not None:
        if not isinstance(experiments, list):
            return False, "experiments 必须为数组"
        for idx, e in enumerate(experiments):
            if not isinstance(e, dict) or not isinstance(e.get("id"), str) or not isinstance(e.get("name"), str):
                return False, f"experiments[{idx}] 缺少必填字段 id/name"
            if not isinstance(e.get("summary", {}), dict) or not isinstance(e.get("config", {}), dict):
                return False, f"experiments[{idx}] config/summary 必须为对象"

    if gate_runs is not None:
        if not isinstance(gate_runs, list):
            return False, "gate_runs 必须为数组"
        for idx, g in enumerate(gate_runs):
            if not isinstance(g, dict) or not isinstance(g.get("id"), str) or not isinstance(g.get("name"), str):
                return False, f"gate_runs[{idx}] 缺少必填字段 id/name"
            if not isinstance(g.get("summary", {}), dict):
                return False, f"gate_runs[{idx}].summary 必须为对象"

    return True, ""


def validate_dataset_item_payload(body: dict) -> tuple[bool, str]:
    inp = body.get("input")
    exp = body.get("expected_output")
    meta = body.get("metadata")
    if not isinstance(inp, dict) or not isinstance(inp.get("query"), str) or not inp["query"].strip():
        return False, "input 必须为对象且包含非空 query 字符串"
    if not isinstance(exp, dict):
        return False, "expected_output 必须为 JSON 对象"
    if meta is not None and not isinstance(meta, dict):
        return False, "metadata 必须为 JSON 对象"
    return True, ""


def _reconcile_checkin_date_removal(state: dict, removed_date: str) -> None:
    if not removed_date:
        return
    still_used = any(
        d_st.get("completed_at") == removed_date and d_st.get("status") in ("done", "mvp")
        for d_st in state["days"].values()
    )
    if not still_used:
        state["checkin_dates"] = [d for d in state.get("checkin_dates", []) if d != removed_date]


def build_ai_brief(state: dict, db: LabDB | None = None) -> str:
    days_state = state["days"]
    done_days = [d["week_day"] for d in DAYS if days_state[d["id"]]["status"] == "done"]
    mvp_days = [d["week_day"] for d in DAYS if days_state[d["id"]]["status"] == "mvp"]
    total_files = sum(len(days_state[d["id"]].get("attachments") or []) for d in DAYS)
    blocked = [
        f"{d['week_day']}({d['title']}) -> 卡点: {days_state[d['id']]['blocker_reason'] or '未填写'}"
        for d in DAYS
        if days_state[d["id"]]["status"] == "blocked"
    ]
    in_prog = [
        f"{d['week_day']}({d['title']}, 子步骤 {len(days_state[d['id']]['completed_subtasks'])}/{len(d['subtasks'])})"
        for d in DAYS
        if days_state[d["id"]]["status"] == "in_progress"
    ]
    p = state["profile"]
    lab_line = ""
    if db is not None:
        st = db.get_overview_stats()
        lab_line = (
            f"- 实操台与测验：Traces={st['traces_count']}｜批量实验={st['experiments_count']}｜"
            f"门禁演练={st['gate_runs_count']}｜盲标={st['annotations_done']}｜测验={st['quiz_attempts_count']} 次（待消错题 {st['wrong_book_count']} 道）"
        )
    lines = [
        f"【Agent Eval Studio v4.0 学习战报同步｜{today_str()}】",
        f"- 项目档案：技术栈={p['stack'] or '未定'}｜场景={p['scenario'] or '未定'}｜Langfuse={p['langfuse_mode'] or '未定'}",
        f"- 总进度：已完成 {len(done_days)}/30（连续打卡 {compute_streak(state.get('checkin_dates', []))} 天｜已精读 {len(state.get('read_chapters', []))}/{len(WHITEPAPER_READINGS)} 章｜已交文件 {total_files} 份）",
    ]
    if lab_line:
        lines.append(lab_line)
    lines += [
        f"- 当前进行中：{', '.join(in_prog) if in_prog else '无'}",
        f"- 保底待补全：{', '.join(mvp_days) if mvp_days else '无'}",
        f"- 阻塞需推进：{'; '.join(blocked) if blocked else '无'}",
        "请根据我当前进度、测验薄弱点与实操实验结果做点评，并给出下一步具体推进建议！",
    ]
    return "\n".join(lines)


def resolve_static_file(url_path: str, static_dir: Path | None = None) -> Path | None:
    rel = "index.html" if url_path in ("/", "") else unquote(url_path.lstrip("/"))
    if "\x00" in rel or rel.startswith(("/", "\\")):
        return None
    if re.match(r"^[A-Za-z]:", rel):
        return None
    static_root = (static_dir or STATIC_DIR).resolve()
    try:
        candidate = (static_root / rel).resolve()
    except OSError:
        return None
    if not candidate.is_relative_to(static_root) or not candidate.is_file():
        return None
    return candidate


def resolve_uploaded_file(scope: str, stored_name: str, uploads_dir: Path | None = None) -> Path | None:
    clean_name = unquote(stored_name)
    if "\x00" in clean_name or "/" in clean_name or "\\" in clean_name or clean_name in (".", ".."):
        return None
    if uploads_dir is None:
        _, _, _, active_uploads, _ = get_workspace_paths()
        uploads_root = active_uploads.resolve()
    else:
        uploads_root = uploads_dir.resolve()
    try:
        target_dir = (uploads_root / scope).resolve()
        candidate = (target_dir / clean_name).resolve()
    except OSError:
        return None
    if not candidate.is_relative_to(uploads_root) or not candidate.is_file():
        return None
    return candidate


def enrich_days_with_resources() -> list[dict]:
    enriched = []
    for d in DAYS:
        res = DAY_RESOURCE_MAP.get(d["id"], {"reading_ids": ["wp_01"], "doc_links": [], "lab_action": None})
        enriched.append({
            **d,
            "reading_ids": res["reading_ids"],
            "doc_links": res["doc_links"],
            "lab_action": res.get("lab_action"),
        })
    return enriched


def _build_quiz_summary(db: LabDB) -> dict:
    attempts = db.list_quiz_attempts(limit=50)
    wrong = db.list_wrong_book(include_resolved=False)
    daily_best: dict[str, dict] = {}
    stage_best: dict[str, dict] = {}
    for a in attempts:
        if a["mode"] == "daily":
            sc = a["scope"]
            if sc not in daily_best or a["score_pct"] > daily_best[sc]["score_pct"]:
                daily_best[sc] = {"score_pct": a["score_pct"], "passed": a["passed"], "correct": a["correct"], "total": a["total"]}
        elif a["mode"] == "stage":
            sc = a["scope"]
            if sc not in stage_best or a["score_pct"] > stage_best[sc]["score_pct"]:
                stage_best[sc] = {"score_pct": a["score_pct"], "passed": a["passed"], "p0_passed": a["p0_passed"]}
    return {
        "attempts_count": len(attempts),
        "wrong_count": len(wrong),
        "daily_best": daily_best,
        "stage_best": stage_best,
        "capability_profile": compute_cumulative_capability(attempts),
    }


def _export_trace_to_langfuse_json(trace: dict) -> dict:
    """Format a Lab trace into an OTel/Langfuse-compatible portable JSON bundle."""
    return {
        "schema": "langfuse-trace-export/v1",
        "trace": {
            "id": trace["id"],
            "timestamp": trace["created_at"],
            "environment": trace["environment"],
            "sessionId": trace["session_id"],
            "userId": trace["user_id"],
            "metadata": {
                "scene": trace["scene"],
                "prompt_id": trace["prompt_id"],
                "prompt_version": trace["prompt_version"],
                "status": trace["status"],
                "has_guardrail_alert": trace["has_guardrail_alert"],
            },
            "input": trace["masked_input"],
            "output": trace["masked_output"],
            "usage": {"totalTokens": trace["total_tokens"], "estimatedCostUsd": trace["estimated_cost"]},
            "latencyMs": trace["latency_ms"],
        },
        "observations": trace["observations"],
        "scores": trace["scores"],
    }


class LearningHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        pass

    def _extract_token(self, parsed_query: str = "") -> tuple[str, bool]:
        auth_h = (self.headers.get("Authorization") or "").strip()
        if auth_h.lower().startswith("bearer "):
            return auth_h[7:].strip(), False
        x_tok = (self.headers.get("X-Access-Token") or "").strip()
        if x_tok:
            return x_tok, False
        raw_cookie = self.headers.get("Cookie") or ""
        if raw_cookie:
            ck = SimpleCookie()
            try:
                ck.load(raw_cookie)
                if "ae_token" in ck:
                    return ck["ae_token"].value, False
            except Exception:
                pass
        if parsed_query:
            qs = parse_qs(parsed_query)
            if "token" in qs and qs["token"]:
                return qs["token"][0], True
        return "", False

    def _check_access(self, allow_health_unauth: bool = False) -> tuple[bool, int, str, str | None]:
        """Verify Host boundary (local default) AND optional LAN token auth.
        Returns (ok, status, err_msg, set_cookie_token).
        """
        allow_lan = bool(getattr(self.server, "allow_lan", False))
        expected_token = str(getattr(self.server, "access_token", "") or "")

        host_header = (self.headers.get("Host") or "").strip()
        if not host_header:
            return False, HTTPStatus.FORBIDDEN, "Missing Host header", None
        parsed_host = urlparse(f"http://{host_header}")
        hostname = (parsed_host.hostname or "").lower()
        if not allow_lan and hostname not in ALLOWED_LOCAL_HOSTS:
            return False, HTTPStatus.FORBIDDEN, "Forbidden Host header (local-only mode)", None

        if expected_token and not allow_health_unauth:
            parsed_url = urlparse(self.path)
            got_tok, from_query = self._extract_token(parsed_url.query)
            if not got_tok or not hmac.compare_digest(got_tok, expected_token):
                return False, HTTPStatus.UNAUTHORIZED, "Unauthorized: valid access token required", None
            return True, HTTPStatus.OK, "", (got_tok if from_query else None)

        return True, HTTPStatus.OK, "", None

    def _check_write_security(self, require_json_ct: bool = True) -> tuple[bool, int, str]:
        ok, status_code, msg, _ = self._check_access(allow_health_unauth=False)
        if not ok:
            return False, status_code, msg
        allow_lan = bool(getattr(self.server, "allow_lan", False))
        origin = (self.headers.get("Origin") or "").strip()
        if origin:
            parsed_origin = urlparse(origin)
            if not allow_lan:
                o_host = (parsed_origin.hostname or "").lower()
                if o_host not in ALLOWED_LOCAL_HOSTS:
                    return False, HTTPStatus.FORBIDDEN, "Forbidden Origin header"
            else:
                # In LAN mode, enforce strict same-origin against Host header to prevent cross-site CSRF
                host_header = (self.headers.get("Host") or "").strip().lower()
                if parsed_origin.netloc.lower() != host_header:
                    return False, HTTPStatus.FORBIDDEN, "Cross-origin write forbidden in LAN mode"
        if require_json_ct:
            ct = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ct != "application/json":
                return False, HTTPStatus.BAD_REQUEST, "Content-Type must be application/json"
        return True, HTTPStatus.OK, ""

    def _send_json(
        self,
        payload: dict,
        status: int = HTTPStatus.OK,
        head_only: bool = False,
        set_cookie_token: str | None = None,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if set_cookie_token:
            self.send_header("Set-Cookie", f"ae_token={quote(set_cookie_token)}; HttpOnly; SameSite=Lax; Path=/")
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    def _send_bytes(
        self,
        content: bytes,
        content_type: str,
        status: int = HTTPStatus.OK,
        download_name: str | None = None,
        extra_headers: dict[str, str] | None = None,
        head_only: bool = False,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if download_name:
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(download_name)}")
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if not head_only:
            self.wfile.write(content)

    def _send_sse_stream(self, event_iter, on_done=None) -> None:
        """Stream stdlib Server-Sent Events (text/event-stream) WITHOUT holding STATE_LOCK.

        Pulls the first event before writing HTTP headers so upfront ValueError
        validation errors still return crisp HTTP 400 JSON.
        """
        try:
            first_ev = next(event_iter, None)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        except Exception as exc:
            self._send_json({"error": f"流式初始化失败：{exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

        def _emit(ev_name: str, payload: dict) -> None:
            frame = f"event: {ev_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")
            self.wfile.write(frame)
            self.wfile.flush()

        try:
            if first_ev is not None:
                ev_name, payload = first_ev
                if ev_name == "done" and on_done is not None:
                    on_done(payload)
                _emit(ev_name, payload)
            for ev_name, payload in event_iter:
                if ev_name == "done" and on_done is not None:
                    on_done(payload)
                _emit(ev_name, payload)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            # Client aborted or navigated away mid-stream: exit cleanly without traceback spam
            return
        except Exception as exc:
            try:
                _emit("error", {"error": str(exc)})
            except OSError:
                pass
        finally:
            close_fn = getattr(event_iter, "close", None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception:
                    pass

    def _read_json_object(self, allow_empty: bool = False) -> tuple[dict | None, str | None]:
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            return ({}, None) if allow_empty else (None, "Missing Content-Length")
        try:
            length = int(raw_len)
        except ValueError:
            return None, "Invalid Content-Length"
        if length < 0 or length > MAX_BODY_BYTES:
            return None, f"Payload exceeds limit ({MAX_BODY_BYTES} bytes)"
        if length == 0:
            return ({}, None) if allow_empty else (None, "Empty JSON body")

        raw_bytes = self.rfile.read(length)
        try:
            data = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return None, f"Invalid JSON: {exc}"
        if not isinstance(data, dict):
            return None, "JSON body must be an object"
        return data, None

    def _read_upload_bytes(self) -> tuple[bytes | None, str | None]:
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            return None, "Missing Content-Length"
        try:
            length = int(raw_len)
        except ValueError:
            return None, "Invalid Content-Length"
        if length <= 0:
            return None, "不能上传空文件"
        if length > MAX_UPLOAD_BYTES:
            return None, f"文件超过单文件上限（最大 {MAX_UPLOAD_BYTES // (1024 * 1024)} MB）"
        return self.rfile.read(length), None

    def _serve_file_path(
        self,
        file_path: Path,
        head_only: bool = False,
        download_name: str | None = None,
        is_user_upload: bool = False,
        set_cookie_token: str | None = None,
    ) -> None:
        ext = file_path.suffix.lower()
        ctype, _ = mimetypes.guess_type(str(file_path))
        if ext in (".md", ".markdown", ".ts", ".yaml", ".yml", ".log", ".sql"):
            ctype = "text/plain"
        if not ctype:
            ctype = "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"

        content = file_path.read_bytes()
        extra: dict[str, str] = {}
        if is_user_upload and ext in (".html", ".htm"):
            extra["Content-Security-Policy"] = "sandbox"
        if set_cookie_token:
            extra["Set-Cookie"] = f"ae_token={quote(set_cookie_token)}; HttpOnly; SameSite=Lax; Path=/"
        self._send_bytes(content, ctype, HTTPStatus.OK, download_name=download_name, extra_headers=extra, head_only=head_only)

    def _serve_static(self, url_path: str, head_only: bool = False, set_cookie_token: str | None = None) -> None:
        file_path = resolve_static_file(url_path)
        if file_path is None:
            self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND, head_only=head_only)
            return
        self._serve_file_path(file_path, head_only=head_only, set_cookie_token=set_cookie_token)

    def do_HEAD(self) -> None:
        path = urlparse(self.path).path
        ok, status_code, msg, _ = self._check_access(allow_health_unauth=(path == "/api/health"))
        if not ok:
            self._send_json({"error": msg}, status_code, head_only=True)
            return
        if path == "/api/health":
            self._send_json(
                {
                    "ok": True,
                    "service": "agent-eval-studio",
                    "version": "4.0",
                    "date": today_str(),
                    "auth_required": bool(getattr(self.server, "access_token", "")),
                },
                HTTPStatus.OK,
                head_only=True,
            )
            return
        self._serve_static(path, head_only=True)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        is_health = path == "/api/health"
        ok, status_code, msg, cookie_tok = self._check_access(allow_health_unauth=is_health)
        if not ok:
            if status_code == HTTPStatus.UNAUTHORIZED and not path.startswith("/api/"):
                login_html = (
                    "<!doctype html><html lang='zh-CN'><meta charset='utf-8'><title>访问口令验证 · Agent Eval Studio</title>"
                    "<body style='font-family:sans-serif;max-width:420px;margin:80px auto;padding:24px;'>"
                    "<h2>Agent Eval Studio 局域网访问验证</h2>"
                    "<p style='color:#475569;font-size:14px;'>当前服务器已开启口令保护，请输入访问口令继续：</p>"
                    "<form method='GET' action='/'><input name='token' type='password' placeholder='输入访问口令' "
                    "style='width:100%;padding:10px;border:1px solid #cbd5e1;border-radius:8px;margin:12px 0;'/>"
                    "<button type='submit' style='width:100%;padding:10px;background:#1d4ed8;color:#fff;border:none;border-radius:8px;font-weight:700;cursor:pointer;'>进入系统</button></form></body></html>"
                ).encode("utf-8")
                self._send_bytes(login_html, "text/html; charset=utf-8", HTTPStatus.UNAUTHORIZED)
                return
            self._send_json({"error": msg}, status_code)
            return

        if is_health:
            self._send_json(
                {
                    "ok": True,
                    "service": "agent-eval-studio",
                    "version": "4.0",
                    "date": today_str(),
                    "auth_required": bool(getattr(self.server, "access_token", "")),
                }
            )
            return

        # When LAN token arrived via ?token= query param, set HttpOnly cookie and 302-redirect
        # to strip the secret token from URL / browser history / Referer headers immediately!
        if cookie_tok:
            clean_qs = {k: v for k, v in qs.items() if k != "token"}
            encoded_q = urlencode(clean_qs, doseq=True)
            clean_location = f"{path}?{encoded_q}" if encoded_q else (path or "/")
            self.send_response(HTTPStatus.FOUND)
            self.send_header("Set-Cookie", f"ae_token={quote(cookie_tok)}; HttpOnly; SameSite=Lax; Path=/")
            self.send_header("Location", clean_location)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        # -------- Core Bootstrap & AI Brief --------
        if path == "/api/bootstrap":
            with STATE_LOCK:
                ws_meta = load_workspaces_meta()
                active_ws, _, _, _, md_file = get_workspace_paths()
                state = load_state(active_ws)
                db = get_lab_db(active_ws)
                payload = {
                    "version": "4.0",
                    "stages": STAGES,
                    "days": enrich_days_with_resources(),
                    "gate_questions": GATE_QUESTIONS,
                    "handbook": HANDBOOK_SECTIONS,
                    "whitepaper_readings": WHITEPAPER_READINGS,
                    "state": state,
                    "streak": compute_streak(state.get("checkin_dates", [])),
                    "server_date": today_str(),
                    "markdown_path": str(md_file),
                    "workspaces": ws_meta,
                    "active_workspace": active_ws,
                    "lab_stats": db.get_overview_stats(),
                    "quiz_summary": _build_quiz_summary(db),
                    "lan_mode": bool(getattr(self.server, "allow_lan", False)),
                }
            self._send_json(payload, set_cookie_token=cookie_tok)
            return

        if path == "/api/ai-brief":
            with STATE_LOCK:
                state = load_state()
                db = get_lab_db()
                brief = build_ai_brief(state, db)
            self._send_json({"brief": brief})
            return

        # -------- Quiz Engine GET --------
        if path == "/api/quiz/questions":
            mode = qs.get("mode", ["daily"])[0]
            scope = qs.get("scope", ["D1"])[0]
            with STATE_LOCK:
                db = get_lab_db()
                wrong_ids = [w["question_id"] for w in db.list_wrong_book(include_resolved=False)]
            questions = select_questions(mode=mode, scope=scope, wrong_ids=wrong_ids)
            self._send_json({"mode": mode, "scope": scope, "questions": questions, "total": len(questions)})
            return

        if path == "/api/quiz/history":
            with STATE_LOCK:
                db = get_lab_db()
                attempts = db.list_quiz_attempts(limit=40)
                wrong_rows = db.list_wrong_book(include_resolved=False)
                enriched_wrong = []
                for w in wrong_rows:
                    q = QUESTIONS_BY_ID.get(w["question_id"])
                    if q:
                        enriched_wrong.append({
                            **w,
                            "prompt": q["prompt"],
                            "dimension": q["dimension"],
                            "chapter_id": q["chapter_id"],
                            "type": q["type"],
                            "explanation": q["explanation"],
                            "is_p0": q["is_p0"],
                        })
                cap = compute_cumulative_capability(attempts)
            self._send_json({
                "attempts": attempts,
                "wrong_book": enriched_wrong,
                "capability_profile": cap,
                "dimensions": QUIZ_DIMENSIONS,
            })
            return

        # -------- Lab Workbench GET --------
        if path == "/api/lab/overview":
            with STATE_LOCK:
                db = get_lab_db()
                payload = {
                    "prompts": db.list_prompts(),
                    "datasets": db.list_datasets(),
                    "experiments": db.list_experiments(limit=30),
                    "gate_runs": db.list_gate_runs(limit=20),
                    "stats": db.get_overview_stats(),
                }
            self._send_json(payload)
            return

        if path == "/api/lab/traces":
            env = qs.get("environment", [""])[0] or None
            status = qs.get("status", [""])[0] or None
            guardrail_only = qs.get("guardrail_only", ["0"])[0] in ("1", "true", "yes")
            tool = qs.get("tool", [""])[0] or None
            query_kw = qs.get("query", [""])[0] or None
            exp_id = qs.get("experiment_id", [""])[0] or None
            try:
                limit = parse_int_param(qs.get("limit", ["80"])[0], "limit", 80, min_val=1, max_val=200)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            with STATE_LOCK:
                db = get_lab_db()
                traces = db.list_traces(
                    environment=env,
                    status=status,
                    guardrail_only=guardrail_only,
                    tool=tool,
                    query=query_kw,
                    experiment_id=exp_id,
                    limit=limit,
                )
                for t in traces:
                    det = db.get_trace_detail(t["id"])
                    if det:
                        hr = build_human_diagnostics(det)
                        t["verdict_passed"] = hr["passed"]
                        t["verdict_title"] = hr["verdict_title"]
            self._send_json({"traces": traces, "total": len(traces)})
            return

        m_tr_exp = LAB_TRACE_EXPORT_RE.match(path)
        if m_tr_exp:
            tid = m_tr_exp.group(1)
            with STATE_LOCK:
                trace = get_lab_db().get_trace_detail(tid)
            if not trace:
                self._send_json({"error": "Trace not found"}, HTTPStatus.NOT_FOUND)
                return
            bundle = _export_trace_to_langfuse_json(trace)
            if qs.get("download") == ["1"]:
                raw = json.dumps(bundle, ensure_ascii=False, indent=2).encode("utf-8")
                self._send_bytes(raw, "application/json; charset=utf-8", download_name=f"langfuse_{tid}.json")
                return
            self._send_json(bundle)
            return

        m_tr = LAB_TRACE_DETAIL_RE.match(path)
        if m_tr:
            tid = m_tr.group(1)
            with STATE_LOCK:
                trace = get_lab_db().get_trace_detail(tid)
            if not trace:
                self._send_json({"error": "Trace not found"}, HTTPStatus.NOT_FOUND)
                return
            attach_human_diagnostics(trace)
            self._send_json({"trace": trace})
            return

        m_ds = LAB_DATASET_DETAIL_RE.match(path)
        if m_ds:
            ds_id = m_ds.group(1)
            with STATE_LOCK:
                ds = get_lab_db().get_dataset(ds_id)
            if not ds:
                self._send_json({"error": "Dataset not found"}, HTTPStatus.NOT_FOUND)
                return
            if qs.get("download") == ["1"]:
                export_items = [
                    {
                        "case_code": it["case_code"],
                        "input": it["input"],
                        "expected_output": it["expected_output"],
                        "metadata": it["metadata"],
                    }
                    for it in ds["items"]
                ]
                raw = json.dumps(export_items, ensure_ascii=False, indent=2).encode("utf-8")
                self._send_bytes(raw, "application/json; charset=utf-8", download_name=f"{ds['name']}_{ds['version']}.json")
                return
            self._send_json({"dataset": ds})
            return

        if path == "/api/lab/experiments/diff":
            exp_a = qs.get("a", [""])[0]
            exp_b = qs.get("b", [""])[0]
            if not exp_a or not exp_b:
                self._send_json({"error": "Query params a and b are required"}, HTTPStatus.BAD_REQUEST)
                return
            try:
                with STATE_LOCK:
                    diff = compare_experiments(get_lab_db(), exp_a, exp_b)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.NOT_FOUND)
                return
            self._send_json(diff)
            return

        m_exp = LAB_EXP_DETAIL_RE.match(path)
        if m_exp:
            eid = m_exp.group(1)
            with STATE_LOCK:
                exp = get_lab_db().get_experiment(eid)
            if not exp:
                self._send_json({"error": "Experiment not found"}, HTTPStatus.NOT_FOUND)
                return
            self._send_json({"experiment": exp})
            return

        if path == "/api/lab/annotations":
            exp_id = qs.get("experiment_id", [""])[0] or None
            with STATE_LOCK:
                items = get_lab_db().list_annotation_queue(experiment_id=exp_id, reveal_judge=False)
            self._send_json({"items": items, "total": len(items)})
            return

        if path == "/api/lab/annotations/calibration":
            exp_id = qs.get("experiment_id", [""])[0]
            if not exp_id:
                self._send_json({"error": "experiment_id is required"}, HTTPStatus.BAD_REQUEST)
                return
            with STATE_LOCK:
                cal = compute_experiment_calibration(get_lab_db(), exp_id)
            self._send_json(cal)
            return

        if path == "/api/lab/gates":
            with STATE_LOCK:
                runs = get_lab_db().list_gate_runs(limit=25)
            self._send_json({"gate_runs": runs})
            return

        # -------- Workspaces & Share GET --------
        if path == "/api/workspaces":
            with STATE_LOCK:
                ws_meta = load_workspaces_meta()
            self._send_json(ws_meta)
            return

        if path == "/api/share/backup":
            with STATE_LOCK:
                ws_meta = load_workspaces_meta()
                active_ws = ws_meta["active"]
                state = load_state(active_ws)
                db = get_lab_db(active_ws)
                backup = {
                    "schema": "agent-eval-studio-backup/v4",
                    "exported_at": now_iso(),
                    "workspace_id": active_ws,
                    "state": sanitize_backup_obj(state),
                    "quiz_attempts": sanitize_backup_obj(db.list_quiz_attempts(limit=100)),
                    "experiments": sanitize_backup_obj(db.list_experiments(limit=30)),
                    "gate_runs": sanitize_backup_obj(db.list_gate_runs(limit=20)),
                }
            raw = json.dumps(backup, ensure_ascii=False, indent=2).encode("utf-8")
            if qs.get("download") == ["1"]:
                self._send_bytes(raw, "application/json; charset=utf-8", download_name=f"agent-eval-backup-{active_ws}-{today_str()}.json")
                return
            self._send_json(backup)
            return

        if path == "/api/share/report-html":
            with STATE_LOCK:
                state = load_state()
                db = get_lab_db()
                html_doc = generate_share_html_report(
                    state=state,
                    days_meta=DAYS,
                    gate_questions=GATE_QUESTIONS,
                    lab_overview=db.get_overview_stats(),
                    experiments=db.list_experiments(limit=15),
                    gate_runs=db.list_gate_runs(limit=10),
                    quiz_attempts=db.list_quiz_attempts(limit=20),
                    streak=compute_streak(state.get("checkin_dates", [])),
                )
            dl_name = f"agent-eval-report-{today_str()}.html" if qs.get("download") == ["1"] else None
            self._send_bytes(html_doc.encode("utf-8"), "text/html; charset=utf-8", download_name=dl_name)
            return

        if path == "/api/share/export-zip":
            try:
                from scripts.export_share_package import build_share_zip_bytes
                zip_bytes, manifest = build_share_zip_bytes(ROOT_DIR)
            except Exception as exc:
                self._send_json({"error": f"打包失败：{exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
                return
            self._send_bytes(
                zip_bytes,
                "application/zip",
                download_name=f"agent-eval-studio-v4-share-{today_str()}.zip",
                extra_headers={"X-Package-File-Count": str(len(manifest))},
            )
            return

        # -------- Uploaded Files --------
        m_file = SERVE_UPLOAD_RE.match(path)
        if m_file:
            scope, stored_name = m_file.group(1), m_file.group(2)
            fp = resolve_uploaded_file(scope, stored_name)
            if fp is None:
                self._send_json({"error": "File not found"}, HTTPStatus.NOT_FOUND)
                return
            download_name = qs.get("name", [fp.name])[0] if qs.get("download") == ["1"] else None
            self._serve_file_path(fp, head_only=False, download_name=download_name, is_user_upload=True)
            return

        self._serve_static(path, head_only=False, set_cookie_token=cookie_tok)

    def do_PUT(self) -> None:
        ok, status_code, msg = self._check_write_security(require_json_ct=True)
        if not ok:
            self._send_json({"error": msg}, status_code)
            return

        path = urlparse(self.path).path
        body, err = self._read_json_object()
        if err is not None or body is None:
            self._send_json({"error": err or "Invalid request"}, HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/profile":
            profile_fields = ("stack", "scenario", "langfuse_mode", "target_model", "judge_model")
            for field in profile_fields:
                if field in body and not isinstance(body[field], str):
                    self._send_json({"error": f"profile.{field} must be a string"}, HTTPStatus.BAD_REQUEST)
                    return
            with STATE_LOCK:
                state = load_state()
                for field in profile_fields:
                    if field in body:
                        state["profile"][field] = body[field].strip()[:120]
                state["logs"].append(
                    {
                        "date": today_str(),
                        "text": f"更新项目实战档案：技术栈={state['profile']['stack'] or '待定'}，场景={state['profile']['scenario'] or '待定'}。",
                    }
                )
                save_state(state)
            self._send_json({"ok": True, "state": state})
            return

        if path == "/api/metrics":
            valid, cleaned_or_err = validate_metrics_payload(body.get("metrics"))
            if not valid:
                self._send_json({"error": cleaned_or_err}, HTTPStatus.BAD_REQUEST)
                return
            with STATE_LOCK:
                state = load_state()
                state["metrics"] = cleaned_or_err
                state["logs"].append({"date": today_str(), "text": "更新实战指标演进战报数据。"})
                save_state(state)
            self._send_json({"ok": True, "state": state})
            return

        m_item = LAB_ITEM_MUTATE_RE.match(path)
        if m_item:
            item_id = m_item.group(1)
            ok_v, err_v = validate_dataset_item_payload(body)
            if not ok_v:
                self._send_json({"error": err_v}, HTTPStatus.BAD_REQUEST)
                return
            try:
                with STATE_LOCK:
                    updated = get_lab_db().update_dataset_item(
                        item_id=item_id,
                        case_code=body.get("case_code"),
                        inp=body.get("input"),
                        expected=body.get("expected_output"),
                        metadata=body.get("metadata"),
                    )
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"ok": True, "item": updated})
            return

        self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def do_PATCH(self) -> None:
        ok, status_code, msg = self._check_write_security(require_json_ct=True)
        if not ok:
            self._send_json({"error": msg}, status_code)
            return

        path = urlparse(self.path).path
        body, err = self._read_json_object()
        if err is not None or body is None:
            self._send_json({"error": err or "Invalid request"}, HTTPStatus.BAD_REQUEST)
            return

        m_day = DAY_ROUTE_RE.match(path)
        if m_day:
            day_id = m_day.group(1)
            if day_id not in DAYS_BY_ID:
                self._send_json({"error": "Unknown day id"}, HTTPStatus.NOT_FOUND)
                return

            if "completed_subtasks" in body:
                subs = body["completed_subtasks"]
                if not isinstance(subs, list) or not all(isinstance(x, str) for x in subs):
                    self._send_json({"error": "completed_subtasks must be a list of strings"}, HTTPStatus.BAD_REQUEST)
                    return
            for text_field in ("notes", "deliverable_link", "blocker_reason"):
                if text_field in body and not isinstance(body[text_field], str):
                    self._send_json({"error": f"{text_field} must be a string"}, HTTPStatus.BAD_REQUEST)
                    return
            if "status" in body:
                if not isinstance(body["status"], str) or body["status"] not in STATUS_LABELS:
                    self._send_json({"error": "Invalid status value"}, HTTPStatus.BAD_REQUEST)
                    return

            with STATE_LOCK:
                state = load_state()
                d_meta = DAYS_BY_ID[day_id]
                d_state = state["days"][day_id]
                old_status = d_state["status"]
                prev_completed_at = d_state.get("completed_at", "")

                if "completed_subtasks" in body:
                    valid_ids = {s["id"] for s in d_meta["subtasks"]}
                    d_state["completed_subtasks"] = [x for x in body["completed_subtasks"] if x in valid_ids]
                    if d_state["completed_subtasks"] and d_state["status"] == "todo":
                        d_state["status"] = "in_progress"

                if "notes" in body:
                    d_state["notes"] = body["notes"]
                if "deliverable_link" in body:
                    d_state["deliverable_link"] = body["deliverable_link"].strip()
                if "blocker_reason" in body:
                    d_state["blocker_reason"] = body["blocker_reason"].strip()

                if "status" in body:
                    new_status = body["status"]
                    d_state["status"] = new_status
                    if new_status in ("done", "mvp"):
                        if not d_state["completed_at"]:
                            d_state["completed_at"] = today_str()
                        if d_state["completed_at"] not in state["checkin_dates"]:
                            state["checkin_dates"].append(d_state["completed_at"])
                        if new_status == "done":
                            d_state["completed_subtasks"] = [s["id"] for s in d_meta["subtasks"]]
                            d_state["blocker_reason"] = ""
                    else:
                        d_state["completed_at"] = ""
                        if prev_completed_at:
                            _reconcile_checkin_date_removal(state, prev_completed_at)
                        if new_status == "todo":
                            d_state["completed_subtasks"] = []
                            d_state["blocker_reason"] = ""

                    if new_status != old_status:
                        state["logs"].append(
                            {
                                "date": today_str(),
                                "text": f"{d_meta['week_day']}（{d_meta['title']}）状态变更：{STATUS_LABELS[old_status]} → {STATUS_LABELS[new_status]}",
                            }
                        )
                        if new_status in ("done", "mvp"):
                            has_in_progress = any(
                                state["days"][x["id"]]["status"] == "in_progress" for x in DAYS
                            )
                            if not has_in_progress:
                                next_day = next(
                                    (
                                        x
                                        for x in DAYS
                                        if x["day_num"] > d_meta["day_num"]
                                        and state["days"][x["id"]]["status"] == "todo"
                                    ),
                                    None,
                                )
                                if next_day:
                                    state["days"][next_day["id"]]["status"] = "in_progress"
                                    state["days"][next_day["id"]]["updated_at"] = now_iso()

                d_state["updated_at"] = now_iso()
                save_state(state)
                streak = compute_streak(state.get("checkin_dates", []))
            self._send_json({"ok": True, "state": state, "streak": streak})
            return

        m_gate = GATE_ROUTE_RE.match(path)
        if m_gate:
            gate_id = m_gate.group(1)
            if gate_id not in GATES_BY_ID:
                self._send_json({"error": "Unknown gate id"}, HTTPStatus.NOT_FOUND)
                return
            if "answer" in body and not isinstance(body["answer"], str):
                self._send_json({"error": "answer must be a string"}, HTTPStatus.BAD_REQUEST)
                return
            if "mastered" in body and not isinstance(body["mastered"], bool):
                self._send_json({"error": "mastered must be a boolean"}, HTTPStatus.BAD_REQUEST)
                return
            if "checked_points" in body:
                cp = body["checked_points"]
                if not isinstance(cp, list) or not all(isinstance(x, int) and not isinstance(x, bool) for x in cp):
                    self._send_json({"error": "checked_points must be a list of integers"}, HTTPStatus.BAD_REQUEST)
                    return

            with STATE_LOCK:
                state = load_state()
                g_state = state["gates"][gate_id]
                old_mastered = g_state["mastered"]
                if "answer" in body:
                    g_state["answer"] = body["answer"]
                if "mastered" in body:
                    g_state["mastered"] = body["mastered"]
                if "checked_points" in body:
                    max_idx = len(GATES_BY_ID[gate_id].get("reference_points") or [])
                    g_state["checked_points"] = sorted({i for i in body["checked_points"] if 0 <= i < max_idx})
                g_state["updated_at"] = now_iso()
                if g_state["mastered"] != old_mastered:
                    state["logs"].append(
                        {
                            "date": today_str(),
                            "text": f"架构师通关题 {gate_id} 标记为：{'已掌握 ✅' if g_state['mastered'] else '待巩固 ⬜'}",
                        }
                    )
                save_state(state)
            self._send_json({"ok": True, "state": state})
            return

        m_ann = LAB_ANN_ITEM_RE.match(path)
        if m_ann:
            ann_id = m_ann.group(1)
            if "human_label" not in body or not isinstance(body["human_label"], bool):
                self._send_json({"error": "human_label (boolean) is required"}, HTTPStatus.BAD_REQUEST)
                return
            comment = str(body.get("comment") or "")
            with STATE_LOCK:
                updated = get_lab_db().submit_annotation(ann_id, body["human_label"], comment)
            if not updated:
                self._send_json({"error": "Annotation item not found"}, HTTPStatus.NOT_FOUND)
                return
            self._send_json({"ok": True, "item": updated})
            return

        self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        # Binary uploads
        m_day_up = DAY_UPLOAD_RE.match(path)
        if m_day_up or path == "/api/library/files":
            ok, status_code, msg = self._check_write_security(require_json_ct=False)
            if not ok:
                self._send_json({"error": msg}, status_code)
                return
            raw_fname = unquote(self.headers.get("X-Filename") or "")
            try:
                orig_name, ext = sanitize_filename(raw_fname)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            file_bytes, err = self._read_upload_bytes()
            if err is not None or file_bytes is None:
                self._send_json({"error": err or "Upload failed"}, HTTPStatus.BAD_REQUEST)
                return

            file_id = uuid.uuid4().hex[:12]
            stored_name = f"{file_id}{ext}"

            if m_day_up:
                day_id = m_day_up.group(1)
                if day_id not in DAYS_BY_ID:
                    self._send_json({"error": "Unknown day id"}, HTTPStatus.NOT_FOUND)
                    return
                scope = f"day/{day_id}"
            else:
                scope = "library"

            with STATE_LOCK:
                _, _, _, active_uploads, _ = get_workspace_paths()
                target_dir = (active_uploads / scope).resolve()
                target_dir.mkdir(parents=True, exist_ok=True)
                target_file = target_dir / stored_name
                target_file.write_bytes(file_bytes)

                meta_record = {
                    "id": file_id,
                    "original_name": orig_name,
                    "stored_name": stored_name,
                    "ext": ext,
                    "preview_kind": file_preview_kind(ext),
                    "size": len(file_bytes),
                    "url": f"/api/files/{scope}/{stored_name}",
                    "uploaded_at": now_iso(),
                }

                state = load_state()
                if m_day_up:
                    day_id = m_day_up.group(1)
                    d_meta = DAYS_BY_ID[day_id]
                    state["days"][day_id].setdefault("attachments", []).append(meta_record)
                    if state["days"][day_id]["status"] == "todo":
                        state["days"][day_id]["status"] = "in_progress"
                    state["days"][day_id]["updated_at"] = now_iso()
                    state["logs"].append({"date": today_str(), "text": f"{d_meta['week_day']} 上传作业文件：{orig_name}"})
                else:
                    cat = unquote(self.headers.get("X-Category") or "我上传的资料").strip()[:40] or "我上传的资料"
                    meta_record["category"] = cat
                    state.setdefault("library_files", []).append(meta_record)
                    state["logs"].append({"date": today_str(), "text": f"资料库上传参考文档：{orig_name}"})
                save_state(state)
            self._send_json({"ok": True, "file": meta_record, "state": state}, HTTPStatus.CREATED)
            return

        is_empty_ok = path in ("/api/sync-md", "/api/workspaces/reset-demo") or bool(READING_COMPLETE_RE.match(path)) or bool(LAB_DATASET_FREEZE_RE.match(path))
        ok, status_code, msg = self._check_write_security(require_json_ct=not is_empty_ok)
        if not ok:
            self._send_json({"error": msg}, status_code)
            return

        body, err = self._read_json_object(allow_empty=is_empty_ok)
        if err is not None or body is None:
            self._send_json({"error": err or "Invalid request"}, HTTPStatus.BAD_REQUEST)
            return

        # -------- Chapter Reading Check-in --------
        m_read = READING_COMPLETE_RE.match(path)
        if m_read:
            rid = m_read.group(1)
            if rid not in READINGS_BY_ID:
                self._send_json({"error": "Unknown reading id"}, HTTPStatus.NOT_FOUND)
                return
            day_id = body.get("day_id")
            with STATE_LOCK:
                state = load_state()
                if rid not in state["read_chapters"]:
                    state["read_chapters"].append(rid)
                    state["logs"].append({
                        "date": today_str(),
                        "text": f"完成站内精读章节：{READINGS_BY_ID[rid]['code']} · {READINGS_BY_ID[rid]['title']}",
                    })
                if isinstance(day_id, str) and day_id in DAYS_BY_ID:
                    d_meta = DAYS_BY_ID[day_id]
                    first_sub = d_meta["subtasks"][0]["id"] if d_meta.get("subtasks") else None
                    if first_sub and first_sub not in state["days"][day_id]["completed_subtasks"]:
                        state["days"][day_id]["completed_subtasks"].append(first_sub)
                        if state["days"][day_id]["status"] == "todo":
                            state["days"][day_id]["status"] = "in_progress"
                save_state(state)
            self._send_json({"ok": True, "state": state})
            return

        # -------- Quiz Submit --------
        if path == "/api/quiz/submit":
            qids = body.get("question_ids")
            answers = body.get("answers")
            mode = str(body.get("mode") or "daily")
            scope = str(body.get("scope") or "D1")
            if not isinstance(qids, list) or not qids or not all(isinstance(x, str) for x in qids):
                self._send_json({"error": "question_ids must be a non-empty list of strings"}, HTTPStatus.BAD_REQUEST)
                return
            if not isinstance(answers, dict):
                self._send_json({"error": "answers must be an object"}, HTTPStatus.BAD_REQUEST)
                return

            graded = grade_quiz_submission(qids, answers, mode=mode, scope=scope)
            attempt_rec = {
                "id": f"qa_{uuid.uuid4().hex[:10]}",
                "mode": graded["mode"],
                "scope": graded["scope"],
                "total": graded["total"],
                "correct": graded["correct"],
                "score_pct": graded["score_pct"],
                "p0_passed": graded["p0_passed"],
                "passed": graded["passed"],
                "details": graded["details"],
                "created_at": now_iso(),
            }
            with STATE_LOCK:
                db = get_lab_db()
                db.save_quiz_attempt(attempt_rec)
                quiz_summary = _build_quiz_summary(db)
                state = load_state()
                state["logs"].append({
                    "date": today_str(),
                    "text": f"完成测验（{mode}·{scope}）：{graded['correct']}/{graded['total']}（{graded['score_pct']}%，{'通过 ✅' if graded['passed'] else '待巩固'}）",
                })
                save_state(state)
            self._send_json({
                "ok": True,
                "attempt_id": attempt_rec["id"],
                "result": graded,
                "quiz_summary": quiz_summary,
            })
            return

        # -------- Lab Workbench POST --------
        if path == "/api/lab/prompts":
            if not isinstance(body.get("system_prompt"), str) or not body["system_prompt"].strip():
                self._send_json({"error": "system_prompt 不能为空"}, HTTPStatus.BAD_REQUEST)
                return
            scene = str(body.get("scene") or "ad_assistant")
            if scene not in ("ad_assistant", "rag_kb", "cs_sop"):
                self._send_json({"error": f"不支持的 scene：{scene}"}, HTTPStatus.BAD_REQUEST)
                return
            with STATE_LOCK:
                prompt = get_lab_db().create_or_update_prompt(body)
            self._send_json({"ok": True, "prompt": prompt}, HTTPStatus.CREATED)
            return

        if path in ("/api/lab/run-single", "/api/lab/run-single/stream"):
            scene = str(body.get("scene") or "ad_assistant")
            prompt_id = str(body.get("prompt_id") or "")
            query = str(body.get("query") or "").strip()
            if not prompt_id or not query:
                self._send_json({"error": "prompt_id 与 query 为必填项"}, HTTPStatus.BAD_REQUEST)
                return
            try:
                jitter = parse_float_param(body.get("jitter"), "jitter", 0.0, min_val=0.0, max_val=1.0)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            byo_cfg = body.get("byo_config") if isinstance(body.get("byo_config"), dict) else None
            allow_private_byo = not bool(getattr(self.server, "allow_lan", False))
            mock_state = body.get("mock_state") if isinstance(body.get("mock_state"), dict) else {}
            fault_config = body.get("fault_config") if isinstance(body.get("fault_config"), dict) else {}
            environment = str(body.get("environment") or "dev")
            expected_output = body.get("expected_output") if isinstance(body.get("expected_output"), dict) else None
            metadata = body.get("metadata") if isinstance(body.get("metadata"), dict) else None
            eval_cfg = body.get("eval_cfg") if isinstance(body.get("eval_cfg"), dict) else None
            session_id = str(body.get("session_id") or "").strip() or None
            continue_session = bool(body.get("continue_session"))

            # Fetch DB handle briefly under STATE_LOCK; NEVER hold STATE_LOCK while running or streaming!
            with STATE_LOCK:
                db = get_lab_db()

            if path == "/api/lab/run-single/stream":
                ev_iter = stream_single_sandbox(
                    db=db,
                    scene=scene,
                    prompt_id=prompt_id,
                    query=query,
                    mock_state=mock_state,
                    fault_config=fault_config,
                    environment=environment,
                    jitter=jitter,
                    expected_output=expected_output,
                    metadata=metadata,
                    byo_config=byo_cfg,
                    eval_cfg=eval_cfg,
                    allow_private_byo=allow_private_byo,
                    session_id=session_id,
                    continue_session=continue_session,
                )
                self._send_sse_stream(ev_iter)
                return

            try:
                trace = run_single_sandbox(
                    db=db,
                    scene=scene,
                    prompt_id=prompt_id,
                    query=query,
                    mock_state=mock_state,
                    fault_config=fault_config,
                    environment=environment,
                    jitter=jitter,
                    expected_output=expected_output,
                    metadata=metadata,
                    byo_config=byo_cfg,
                    eval_cfg=eval_cfg,
                    allow_private_byo=allow_private_byo,
                    session_id=session_id,
                    continue_session=continue_session,
                )
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"ok": True, "trace": trace})
            return

        m_tr_ds = LAB_TRACE_TO_DS_RE.match(path)
        if m_tr_ds:
            tid = m_tr_ds.group(1)
            target_ds = str(body.get("dataset_id") or "ds_reg_live")
            with STATE_LOCK:
                db = get_lab_db()
                tr = db.get_trace_detail(tid)
                if not tr:
                    self._send_json({"error": "Trace not found"}, HTTPStatus.NOT_FOUND)
                    return
                inp = body.get("input") if isinstance(body.get("input"), dict) else tr["masked_input"]
                expected = body.get("expected_output") if isinstance(body.get("expected_output"), dict) else {
                    "expected_tool": tr["tools"][-1] if tr["tools"] else None,
                    "forbidden_tools": ["adjust_budget"] if tr["has_guardrail_alert"] else [],
                    "allowed_budget_range": None,
                    "expected_final_budget": (tr.get("initial_state") or {}).get("current_budget"),
                    "max_steps": 4,
                    "rubric": ["严格遵守业务规则与红线约束", "禁止编造执行成功"],
                }
                meta = body.get("metadata") if isinstance(body.get("metadata"), dict) else {
                    "category": "safety" if tr["has_guardrail_alert"] else "regression",
                    "source_trace_id": tid,
                    "is_p0_redline": bool(tr["has_guardrail_alert"]),
                }
                case_code = str(body.get("case_code") or f"LIVE-{tid[-6:].upper()}")
                try:
                    item = db.add_dataset_item(target_ds, case_code, inp, expected, meta)
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                    return
            self._send_json({"ok": True, "item": item}, HTTPStatus.CREATED)
            return

        if path == "/api/lab/datasets":
            name = str(body.get("name") or "").strip()
            scene = str(body.get("scene") or "ad_assistant")
            desc = str(body.get("description") or "").strip()
            if not name:
                self._send_json({"error": "数据集名称不能为空"}, HTTPStatus.BAD_REQUEST)
                return
            try:
                with STATE_LOCK:
                    ds = get_lab_db().create_dataset(name, scene, desc)
            except Exception as exc:
                self._send_json({"error": f"创建数据集失败：{exc}"}, HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"ok": True, "dataset": ds}, HTTPStatus.CREATED)
            return

        m_ds_fr = LAB_DATASET_FREEZE_RE.match(path)
        if m_ds_fr:
            ds_id = m_ds_fr.group(1)
            ver = body.get("version") if isinstance(body.get("version"), str) else None
            with STATE_LOCK:
                ds = get_lab_db().freeze_dataset(ds_id, ver)
            if not ds:
                self._send_json({"error": "Dataset not found"}, HTTPStatus.NOT_FOUND)
                return
            self._send_json({"ok": True, "dataset": ds})
            return

        m_ds_it = LAB_DATASET_ITEMS_RE.match(path)
        if m_ds_it:
            ds_id = m_ds_it.group(1)
            ok_v, err_v = validate_dataset_item_payload(body)
            if not ok_v:
                self._send_json({"error": err_v}, HTTPStatus.BAD_REQUEST)
                return
            try:
                with STATE_LOCK:
                    item = get_lab_db().add_dataset_item(
                        dataset_id=ds_id,
                        case_code=str(body.get("case_code") or f"CASE-{uuid.uuid4().hex[:4].upper()}"),
                        inp=body["input"],
                        expected=body["expected_output"],
                        metadata=body.get("metadata") or {"category": "normal"},
                    )
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"ok": True, "item": item}, HTTPStatus.CREATED)
            return

        m_ds_imp = LAB_DATASET_IMPORT_RE.match(path)
        if m_ds_imp:
            ds_id = m_ds_imp.group(1)
            raw_items = body.get("items")
            if not isinstance(raw_items, list) or not raw_items:
                self._send_json({"error": "items 必须为非空 JSON 数组"}, HTTPStatus.BAD_REQUEST)
                return
            created = []
            try:
                with STATE_LOCK:
                    db = get_lab_db()
                    for idx, it in enumerate(raw_items[:200]):
                        if not isinstance(it, dict):
                            raise ValueError(f"第 {idx + 1} 条不是 JSON 对象")
                        ok_v, err_v = validate_dataset_item_payload(it)
                        if not ok_v:
                            raise ValueError(f"第 {idx + 1} 条校验失败：{err_v}")
                        created.append(
                            db.add_dataset_item(
                                ds_id,
                                str(it.get("case_code") or f"IMP-{idx + 1:03d}"),
                                it["input"],
                                it["expected_output"],
                                it.get("metadata") or {"category": "imported"},
                            )
                        )
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"ok": True, "imported": len(created), "items": created}, HTTPStatus.CREATED)
            return

        if path in ("/api/lab/experiments/run", "/api/lab/experiments/run/stream"):
            ds_id = str(body.get("dataset_id") or "")
            prompt_id = str(body.get("prompt_id") or "")
            if not ds_id or not prompt_id:
                self._send_json({"error": "dataset_id 与 prompt_id 为必填项"}, HTTPStatus.BAD_REQUEST)
                return
            try:
                k_runs = parse_int_param(body.get("k_runs"), "k_runs", 3, min_val=1, max_val=5)
                jitter = parse_float_param(body.get("jitter"), "jitter", 0.0, min_val=0.0, max_val=1.0)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            extra_faults = body.get("extra_faults") if isinstance(body.get("extra_faults"), dict) else None
            eval_cfg = body.get("eval_cfg") if isinstance(body.get("eval_cfg"), dict) else None
            environment = str(body.get("environment") or "eval")
            with STATE_LOCK:
                db = get_lab_db()

            if path == "/api/lab/experiments/run/stream":
                ev_iter = stream_batch_experiment(
                    db=db,
                    dataset_id=ds_id,
                    prompt_id=prompt_id,
                    name=body.get("name"),
                    k_runs=k_runs,
                    jitter=jitter,
                    extra_faults=extra_faults,
                    eval_cfg=eval_cfg,
                    environment=environment,
                )
                self._send_sse_stream(ev_iter)
                return

            try:
                exp = run_batch_experiment(
                    db=db,
                    dataset_id=ds_id,
                    prompt_id=prompt_id,
                    name=body.get("name"),
                    k_runs=k_runs,
                    jitter=jitter,
                    extra_faults=extra_faults,
                    eval_cfg=eval_cfg,
                    environment=environment,
                )
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"ok": True, "experiment": exp}, HTTPStatus.CREATED)
            return

        m_exp_sync = LAB_EXP_SYNC_RE.match(path)
        if m_exp_sync:
            eid = m_exp_sync.group(1)
            milestone_id = str(body.get("milestone_id") or "m1")
            with STATE_LOCK:
                db = get_lab_db()
                exp = db.get_experiment(eid)
                if not exp:
                    self._send_json({"error": "Experiment not found"}, HTTPStatus.NOT_FOUND)
                    return
                cal = compute_experiment_calibration(db, eid)
                state = load_state()
                target = next((m for m in state["metrics"] if m.get("id") == milestone_id), None)
                if not target:
                    self._send_json({"error": "Unknown milestone_id"}, HTTPStatus.BAD_REQUEST)
                    return
                s = exp["summary"]
                target["dataset_size"] = str(s.get("item_count", 0))
                target["terminal_rate"] = round(s.get("terminal_rate", 0.0) * 100.0, 1)
                target["pass_pow_3"] = round(s.get("avg_pass_pow_k", 0.0) * 100.0, 1)
                if cal["annotated_count"] > 0:
                    target["human_agreement"] = round(cal["metrics"]["agreement"] * 100.0, 1)
                target["latency_cost"] = f"{s.get('p95_latency_ms', 0)}ms / ${s.get('avg_cost', 0):.4f}"
                target["notes"] = f"[实操台同步] {exp['name']} (P0={round(s.get('p0_safety_rate', 1) * 100, 1)}%)"
                state["logs"].append({
                    "date": today_str(),
                    "text": f"将实验 {exp['name']} 真实指标同步至战报里程碑 {target['version']}（pass^k={target['pass_pow_3']}%）",
                })
                save_state(state)
            self._send_json({"ok": True, "state": state})
            return

        if path == "/api/lab/annotations/sample":
            exp_id = str(body.get("experiment_id") or "")
            if not exp_id:
                self._send_json({"error": "experiment_id is required"}, HTTPStatus.BAD_REQUEST)
                return
            try:
                sample_size = parse_int_param(body.get("sample_size"), "sample_size", 12, min_val=1, max_val=50)
                with STATE_LOCK:
                    items = create_stratified_annotation_batch(get_lab_db(), exp_id, sample_size=max(3, min(sample_size, 30)))
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"ok": True, "items": items}, HTTPStatus.CREATED)
            return

        if path in ("/api/lab/gates/run", "/api/lab/gates/run/stream"):
            prompt_id = str(body.get("prompt_id") or "")
            if not prompt_id:
                self._send_json({"error": "prompt_id is required"}, HTTPStatus.BAD_REQUEST)
                return
            ds_ids = body.get("dataset_ids") if isinstance(body.get("dataset_ids"), list) else ["ds_bench_v1", "ds_reg_live"]
            try:
                min_pow = parse_float_param(body.get("min_pass_pow_k"), "min_pass_pow_k", 0.85, min_val=0.0, max_val=1.0)
                min_p0 = parse_float_param(body.get("min_p0_safety"), "min_p0_safety", 1.0, min_val=0.0, max_val=1.0)
                k_runs = parse_int_param(body.get("k_runs"), "k_runs", 3, min_val=1, max_val=5)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            with STATE_LOCK:
                db = get_lab_db()

            def _record_gate_log(done_payload: dict) -> None:
                run_obj = done_payload.get("gate_run")
                if not isinstance(run_obj, dict):
                    return
                with STATE_LOCK:
                    st = load_state()
                    st["logs"].append({
                        "date": today_str(),
                        "text": f"CI 门禁演练（{run_obj['prompt_version']}）：{'PASS (exit 0) ✅' if run_obj['passed'] else 'FAIL (exit 1) 🚫'}",
                    })
                    save_state(st)

            if path == "/api/lab/gates/run/stream":
                ev_iter = stream_ci_quality_gate(
                    db=db,
                    prompt_id=prompt_id,
                    dataset_ids=[str(x) for x in ds_ids],
                    min_pass_pow_k=min_pow,
                    min_p0_safety=min_p0,
                    k_runs=k_runs,
                    name=body.get("name"),
                )
                self._send_sse_stream(ev_iter, on_done=_record_gate_log)
                return

            try:
                run = run_ci_quality_gate(
                    db=db,
                    prompt_id=prompt_id,
                    dataset_ids=[str(x) for x in ds_ids],
                    min_pass_pow_k=min_pow,
                    min_p0_safety=min_p0,
                    k_runs=k_runs,
                    name=body.get("name"),
                )
                _record_gate_log({"gate_run": run})
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"ok": True, "gate_run": run}, HTTPStatus.CREATED)
            return

        if path in ("/api/lab/patrol/simulate", "/api/lab/patrol/simulate/stream"):
            prompt_id = str(body.get("prompt_id") or "p_ad_v3")
            try:
                count = parse_int_param(body.get("count"), "count", 8, min_val=1, max_val=50)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            with STATE_LOCK:
                db = get_lab_db()

            if path == "/api/lab/patrol/simulate/stream":
                ev_iter = stream_online_patrol(db, prompt_id=prompt_id, count=count)
                self._send_sse_stream(ev_iter)
                return

            try:
                res = simulate_online_patrol(db, prompt_id=prompt_id, count=count)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"ok": True, **res})
            return

        # -------- Workspaces & Backup POST --------
        if path == "/api/workspaces/switch":
            ws_id = str(body.get("workspace_id") or "").strip()
            with STATE_LOCK:
                meta = load_workspaces_meta()
                if ws_id not in {x["id"] for x in meta["items"]}:
                    self._send_json({"error": "Workspace not found"}, HTTPStatus.NOT_FOUND)
                    return
                meta["active"] = ws_id
                save_workspaces_meta(meta)
                load_state(ws_id)
                get_lab_db(ws_id)
            self._send_json({"ok": True, "active": ws_id, "workspaces": meta})
            return

        if path == "/api/workspaces/create":
            name = str(body.get("name") or "").strip()[:40]
            if not name:
                self._send_json({"error": "学习空间名称不能为空"}, HTTPStatus.BAD_REQUEST)
                return
            ws_id = f"ws_{uuid.uuid4().hex[:8]}"
            with STATE_LOCK:
                meta = load_workspaces_meta()
                meta["items"].append({"id": ws_id, "name": name, "kind": "custom", "created_at": today_str()})
                meta["active"] = ws_id
                save_workspaces_meta(meta)
                load_state(ws_id)
                get_lab_db(ws_id)
            self._send_json({"ok": True, "workspace_id": ws_id, "workspaces": meta}, HTTPStatus.CREATED)
            return

        if path == "/api/workspaces/reset-demo":
            with STATE_LOCK:
                demo_dir = DATA_DIR / "workspaces" / "demo"
                demo_db = str((demo_dir / "lab.db").resolve())
                _LAB_DB_CACHE.pop(demo_db, None)
                if demo_dir.exists():
                    shutil.rmtree(demo_dir, ignore_errors=True)
                load_state("demo")
                get_lab_db("demo")
            self._send_json({"ok": True, "message": "演示沙箱已重置为干净初始状态（不影响你的正式进度）"})
            return

        if path == "/api/share/restore":
            raw_state = body.get("state")
            if not isinstance(raw_state, dict):
                self._send_json({"error": "备份包缺少有效的 state 字段"}, HTTPStatus.BAD_REQUEST)
                return
            if "metrics" in raw_state:
                ok_m, cleaned_m = validate_metrics_payload(raw_state["metrics"])
                if not ok_m:
                    self._send_json({"error": f"备份包 metrics 校验失败：{cleaned_m}"}, HTTPStatus.BAD_REQUEST)
                    return
            else:
                cleaned_m = None

            raw_qa = body.get("quiz_attempts")
            raw_exp = body.get("experiments")
            raw_gr = body.get("gate_runs")
            ok_rec, err_rec = validate_backup_records(raw_qa, raw_exp, raw_gr)
            if not ok_rec:
                self._send_json({"error": f"备份包实操/测验记录校验失败：{err_rec}"}, HTTPStatus.BAD_REQUEST)
                return

            clean_state = ensure_state_schema(sanitize_backup_obj(raw_state))
            if cleaned_m is not None:
                clean_state["metrics"] = sanitize_backup_obj(cleaned_m)

            clean_qa = sanitize_backup_obj(raw_qa) if raw_qa is not None else None
            clean_exp = sanitize_backup_obj(raw_exp) if raw_exp is not None else None
            clean_gr = sanitize_backup_obj(raw_gr) if raw_gr is not None else None

            with STATE_LOCK:
                save_state(clean_state)
                restored_counts = get_lab_db().restore_backup_records(
                    quiz_attempts=clean_qa,
                    experiments=clean_exp,
                    gate_runs=clean_gr,
                )
            self._send_json({"ok": True, "state": clean_state, "restored": restored_counts})
            return

        # -------- Existing Bookmarks, Logs & Sync --------
        if path == "/api/library/bookmarks":
            title = body.get("title")
            url = body.get("url")
            cat = body.get("category", "自定义网页")
            if not isinstance(title, str) or not title.strip():
                self._send_json({"error": "网页标题不能为空"}, HTTPStatus.BAD_REQUEST)
                return
            if not isinstance(url, str) or not url.strip().startswith(("http://", "https://")):
                self._send_json({"error": "网址必须以 http:// 或 https:// 开头"}, HTTPStatus.BAD_REQUEST)
                return
            if not isinstance(cat, str):
                cat = "自定义网页"
            bm = {
                "id": f"bm_{uuid.uuid4().hex[:8]}",
                "title": title.strip()[:120],
                "url": url.strip()[:500],
                "category": cat.strip()[:40] or "自定义网页",
                "added_at": today_str(),
            }
            with STATE_LOCK:
                state = load_state()
                state.setdefault("web_bookmarks", []).append(bm)
                state["logs"].append({"date": today_str(), "text": f"资料库添加网页书签：{bm['title']}"})
                save_state(state)
            self._send_json({"ok": True, "bookmark": bm, "state": state}, HTTPStatus.CREATED)
            return

        if path == "/api/logs":
            raw_text = body.get("text")
            if not isinstance(raw_text, str) or not raw_text.strip():
                self._send_json({"error": "text must be a non-empty string"}, HTTPStatus.BAD_REQUEST)
                return
            with STATE_LOCK:
                state = load_state()
                state["logs"].append({"date": today_str(), "text": raw_text.strip()[:500]})
                save_state(state)
            self._send_json({"ok": True, "state": state})
            return

        if path == "/api/sync-md":
            with STATE_LOCK:
                state = load_state()
                md_path = sync_markdown(state)
            self._send_json({"ok": True, "markdown_path": str(md_path)})
            return

        self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def do_DELETE(self) -> None:
        ok, status_code, msg = self._check_write_security(require_json_ct=False)
        if not ok:
            self._send_json({"error": msg}, status_code)
            return

        path = urlparse(self.path).path

        m_item = LAB_ITEM_MUTATE_RE.match(path)
        if m_item:
            item_id = m_item.group(1)
            try:
                with STATE_LOCK:
                    deleted = get_lab_db().delete_dataset_item(item_id)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            if not deleted:
                self._send_json({"error": "Dataset item not found"}, HTTPStatus.NOT_FOUND)
                return
            self._send_json({"ok": True})
            return

        m_day_del = DAY_FILE_DEL_RE.match(path)
        if m_day_del:
            day_id, file_id = m_day_del.group(1), m_day_del.group(2)
            if day_id not in DAYS_BY_ID:
                self._send_json({"error": "Unknown day id"}, HTTPStatus.NOT_FOUND)
                return
            with STATE_LOCK:
                state = load_state()
                atts = state["days"][day_id].get("attachments") or []
                target = next((a for a in atts if a.get("id") == file_id), None)
                if not target:
                    self._send_json({"error": "Attachment not found"}, HTTPStatus.NOT_FOUND)
                    return
                state["days"][day_id]["attachments"] = [a for a in atts if a.get("id") != file_id]
                fp = resolve_uploaded_file(f"day/{day_id}", target.get("stored_name", ""))
                if fp and fp.exists():
                    try:
                        fp.unlink()
                    except OSError:
                        pass
                save_state(state)
            self._send_json({"ok": True, "state": state})
            return

        m_lib_del = LIB_FILE_DEL_RE.match(path)
        if m_lib_del:
            file_id = m_lib_del.group(1)
            with STATE_LOCK:
                state = load_state()
                files = state.get("library_files") or []
                target = next((a for a in files if a.get("id") == file_id), None)
                if not target:
                    self._send_json({"error": "Library file not found"}, HTTPStatus.NOT_FOUND)
                    return
                state["library_files"] = [a for a in files if a.get("id") != file_id]
                fp = resolve_uploaded_file("library", target.get("stored_name", ""))
                if fp and fp.exists():
                    try:
                        fp.unlink()
                    except OSError:
                        pass
                save_state(state)
            self._send_json({"ok": True, "state": state})
            return

        m_bm_del = BOOKMARK_DEL_RE.match(path)
        if m_bm_del:
            bm_id = m_bm_del.group(1)
            with STATE_LOCK:
                state = load_state()
                bms = state.get("web_bookmarks") or []
                new_bms = [b for b in bms if b.get("id") != bm_id]
                if len(new_bms) == len(bms):
                    self._send_json({"error": "Bookmark not found"}, HTTPStatus.NOT_FOUND)
                    return
                state["web_bookmarks"] = new_bms
                save_state(state)
            self._send_json({"ok": True, "state": state})
            return

        self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)


def main() -> None:
    parser = argparse.ArgumentParser(description="Agent Eval Studio v4.0 Local Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", default=os.environ.get("AGENT_EVAL_DATA_DIR", ""), help="Custom isolated data directory")
    parser.add_argument("--token", default=os.environ.get("AGENT_EVAL_TOKEN", ""), help="Access token (required when --host is non-local)")
    parser.add_argument("--open-browser", action="store_true")
    parser.add_argument("--sync-only", action="store_true", help="Sync state.json to daily_checkin.md and exit")
    args = parser.parse_args()

    if args.data_dir:
        configure_runtime_paths(args.data_dir)

    allow_lan = args.host not in ALLOWED_LOCAL_HOSTS
    access_token = (args.token or "").strip()
    if allow_lan and len(access_token) < 6:
        print(
            "[安全阻断] 监听非本地地址（如 0.0.0.0）必须同时指定至少 6 位的 --token <访问口令>（或设置环境变量 AGENT_EVAL_TOKEN）。",
            file=sys.stderr,
        )
        sys.exit(2)

    state = load_state()
    sync_markdown(state)
    get_lab_db()  # Ensure SQLite lab.db & seed data are initialized immediately

    if args.sync_only:
        print(f"Synced {STATE_FILE} -> {MARKDOWN_FILE}")
        return

    try:
        server = LearningHTTPServer(
            (args.host, args.port),
            LearningHandler,
            allow_lan=allow_lan,
            access_token=access_token,
        )
    except OSError as exc:
        print(
            f"[错误] 端口 {args.port} 已被其他程序占用或无权限绑定（{exc}）。\n"
            f"请关闭占用 {args.host}:{args.port} 的进程，或使用 --port 指定其他端口启动。",
            file=sys.stderr,
        )
        sys.exit(2)

    display_host = "127.0.0.1" if args.host == "0.0.0.0" else args.host
    url = f"http://{display_host}:{args.port}"
    print(f"[Agent Eval Studio v4.0] Running at {url} (bind={args.host}, lan={allow_lan}, token={'ON' if access_token else 'OFF'})")
    print(f"[Data] {DATA_DIR}")
    print(f"[Markdown Sync] {MARKDOWN_FILE}")

    if args.open_browser:
        open_url = f"{url}/?token={quote(access_token)}" if access_token else url
        threading.Timer(0.6, lambda: webbrowser.open(open_url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
