"""Codex CLI bridge: discovery, models, live quota/usage, and async streaming execution."""

from __future__ import annotations

import asyncio
import datetime as dt
import glob
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import tempfile
import time
import tomllib
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

KIND_TAGS = {
    "thought": "Codex 思考",
    "action": "Codex 执行",
    "file": "Codex 改写",
    "plan": "Codex 计划",
    "message": "Codex 总结",
    "status": "Codex 状态",
    "error": "Codex 异常",
}

SHELL_WRAPPER_RE = re.compile(
    r"""^(?:/(?:usr/)?bin/)?(?:zsh|bash|sh)\s+-(?:l?c)\s+(?P<q>['"])(?P<body>.*)(?P=q)\s*$""",
    re.S,
)

ACTIVITY_LABELS = {
    "starting": "启动中",
    "thinking": "思考分析中",
    "executing": "执行命令中",
    "writing": "修改文件中",
    "responding": "整理回复中",
    "completed": "已完成",
    "failed": "执行失败",
    "cancelled": "已中止",
    "timed_out": "执行超时",
}


def get_codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME") or "~/.codex").expanduser()


def find_codex_bin(configured: str = "") -> str | None:
    candidates: list[str] = []
    if configured:
        candidates.append(configured)
    env_bin = os.environ.get("CODEX_BIN")
    if env_bin:
        candidates.append(env_bin)
    found = shutil.which("codex")
    if found:
        candidates.append(found)

    # Search common NVM / npm / local bin locations (important when spawned with minimal PATH)
    home = Path.home()
    nvm_matches = sorted(glob.glob(str(home / ".nvm/versions/node/*/bin/codex")), reverse=True)
    candidates.extend(nvm_matches)
    candidates.extend(
        [
            "/opt/homebrew/bin/codex",
            "/usr/local/bin/codex",
            "/usr/bin/codex",
            str(home / ".local/bin/codex"),
            str(home / ".npm-global/bin/codex"),
        ]
    )

    for c in candidates:
        p = Path(c).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    return None


def _build_env_for_codex(codex_bin: str) -> dict[str, str]:
    env = dict(os.environ)
    bin_dir = str(Path(codex_bin).parent)
    cur_path = env.get("PATH", "")
    parts = [p for p in cur_path.split(":") if p]
    if bin_dir not in parts:
        parts.insert(0, bin_dir)
    for fallback in ("/usr/local/bin", "/usr/bin", "/bin"):
        if fallback not in parts:
            parts.append(fallback)
    env["PATH"] = ":".join(parts)
    return env


def read_codex_defaults() -> dict[str, Any]:
    cfg_path = get_codex_home() / "config.toml"
    out: dict[str, Any] = {
        "model": "",
        "reasoning_effort": "",
        "sandbox_mode": "",
        "model_provider": "",
    }
    if not cfg_path.exists():
        return out
    try:
        with cfg_path.open("rb") as f:
            data = tomllib.load(f)
        out["model"] = str(data.get("model") or "")
        out["reasoning_effort"] = str(data.get("model_reasoning_effort") or "")
        out["sandbox_mode"] = str(data.get("sandbox_mode") or "")
        out["model_provider"] = str(data.get("model_provider") or "")
    except Exception:
        pass
    return out


def read_codex_models() -> dict[str, Any]:
    cache_path = get_codex_home() / "models_cache.json"
    defaults = read_codex_defaults()
    models: list[dict[str, Any]] = []
    fetched_at = None
    if cache_path.exists():
        try:
            data = json.loads(cache_path.read_text(encoding="utf-8"))
            fetched_at = data.get("fetched_at")
            for m in data.get("models") or []:
                if not isinstance(m, dict):
                    continue
                slug = m.get("slug") or m.get("id") or m.get("name")
                if not slug:
                    continue
                efforts = []
                for item in m.get("supported_reasoning_levels") or []:
                    if isinstance(item, dict) and item.get("effort"):
                        efforts.append(str(item["effort"]))
                    elif isinstance(item, str):
                        efforts.append(item)
                models.append(
                    {
                        "slug": str(slug),
                        "display_name": str(m.get("display_name") or slug),
                        "efforts": efforts or ["low", "medium", "high"],
                        "default_effort": str(m.get("default_reasoning_level") or "medium"),
                        "context_window": m.get("context_window"),
                    }
                )
        except Exception:
            pass

    return {
        "defaults": defaults,
        "fetched_at": fetched_at,
        "models": models,
    }


def _fmt_reset(ts: int | float | None) -> dict[str, Any]:
    if not ts:
        return {"resets_at": None, "resets_at_text": None, "countdown_text": None}
    ts_int = int(ts)
    now = int(time.time())
    diff = max(0, ts_int - now)
    days, rem = divmod(diff, 86400)
    hours, rem = divmod(rem, 3600)
    mins = rem // 60
    if diff == 0:
        countdown = "已重置 / 即将重置"
    elif days > 0:
        countdown = f"{days}天 {hours}小时"
    elif hours > 0:
        countdown = f"{hours}小时 {mins}分钟"
    else:
        countdown = f"{mins}分钟"
    local_dt = dt.datetime.fromtimestamp(ts_int).astimezone()
    return {
        "resets_at": ts_int,
        "resets_at_text": local_dt.strftime("%m-%d %H:%M"),
        "countdown_text": countdown,
    }


def _normalize_window(raw: dict[str, Any] | None, fallback_mins: int) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    used = raw.get("usedPercent")
    if used is None:
        used = raw.get("used_percent")
    if used is None:
        return None
    used_f = round(float(used), 1)
    remaining_f = round(max(0.0, 100.0 - used_f), 1)
    mins = raw.get("windowDurationMins") or raw.get("window_minutes") or fallback_mins
    resets = _fmt_reset(raw.get("resetsAt") or raw.get("resets_at"))
    label = "5 小时额度窗口" if int(mins) <= 360 else ("7 天额度窗口" if int(mins) >= 10000 else f"{mins} 分钟窗口")
    return {
        "label": label,
        "used_percent": used_f,
        "remaining_percent": remaining_f,
        "window_minutes": int(mins),
        **resets,
    }


def _normalize_bucket(raw: dict[str, Any]) -> dict[str, Any]:
    credits_raw = raw.get("credits") if isinstance(raw.get("credits"), dict) else {}
    return {
        "limit_id": raw.get("limitId") or raw.get("limit_id") or "codex",
        "limit_name": raw.get("limitName") or raw.get("limit_name"),
        "plan_type": raw.get("planType") or raw.get("plan_type"),
        "spend_control_reached": bool(
            raw.get("spendControlReached") or raw.get("spend_control_reached") or False
        ),
        "primary": _normalize_window(raw.get("primary"), 300),
        "secondary": _normalize_window(raw.get("secondary"), 10080),
        "credits": {
            "has_credits": bool(credits_raw.get("hasCredits") or credits_raw.get("has_credits") or False),
            "unlimited": bool(credits_raw.get("unlimited") or False),
            "balance": credits_raw.get("balance"),
        },
    }


def _probe_live_rate_limits(codex_bin: str, timeout_sec: float = 10.0) -> dict[str, Any] | None:
    env = _build_env_for_codex(codex_bin)
    proc = subprocess.Popen(
        [codex_bin, "app-server", "--stdio"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        assert proc.stdin is not None and proc.stdout is not None
        messages = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"clientInfo": {"name": "agy-codex-collab", "version": "0.2.0"}},
            },
            {"jsonrpc": "2.0", "method": "initialized", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "account/rateLimits/read", "params": {}},
        ]
        for msg in messages:
            proc.stdin.write(json.dumps(msg) + "\n")
        proc.stdin.flush()

        deadline = time.monotonic() + timeout_sec
        import selectors

        sel = selectors.DefaultSelector()
        sel.register(proc.stdout, selectors.EVENT_READ)
        try:
            while time.monotonic() < deadline:
                remaining = max(0.05, deadline - time.monotonic())
                events = sel.select(timeout=remaining)
                if not events:
                    break
                line = proc.stdout.readline()
                if not line:
                    break
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if obj.get("id") == 2:
                    if "result" in obj and isinstance(obj["result"], dict):
                        return obj["result"]
                    return None
        finally:
            sel.close()
    except Exception:
        return None
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    return None


def _read_session_jsonl_rate_limits() -> dict[str, Any] | None:
    sessions_dir = get_codex_home() / "sessions"
    if not sessions_dir.exists():
        return None
    files = sorted(
        glob.glob(str(sessions_dir / "**" / "*.jsonl"), recursive=True),
        key=os.path.getmtime,
        reverse=True,
    )
    buckets: dict[str, dict[str, Any]] = {}
    latest_ts = None
    for fpath in files[:15]:
        try:
            with open(fpath, "r", encoding="utf-8", errors="ignore") as fp:
                for line in fp:
                    if '"rate_limits"' not in line:
                        continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    rl = (obj.get("payload") or {}).get("rate_limits")
                    if not isinstance(rl, dict):
                        continue
                    lid = str(rl.get("limit_id") or "codex")
                    ts = obj.get("timestamp")
                    if lid not in buckets or (ts and (not latest_ts or ts > latest_ts)):
                        buckets[lid] = _normalize_bucket(rl)
                        if ts and (not latest_ts or ts > latest_ts):
                            latest_ts = ts
        except Exception:
            continue
        if buckets:
            break
    if not buckets:
        return None
    primary_bucket = buckets.get("codex") or next(iter(buckets.values()))
    return {
        "source": "session_jsonl_fallback",
        "sampled_at": latest_ts,
        "ordinary_usage_allowed": True,
        "primary_bucket": primary_bucket,
        "buckets": list(buckets.values()),
        "reset_credits_available": 0,
    }


def read_local_token_stats() -> dict[str, Any]:
    db_path = get_codex_home() / "state_5.sqlite"
    stats: dict[str, Any] = {
        "total_threads": 0,
        "total_tokens": 0,
        "tokens_24h": 0,
        "tokens_7d": 0,
        "recent_models": [],
    }
    if not db_path.exists():
        return stats
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)
        cur = con.cursor()
        now_s = int(time.time())
        row = cur.execute("SELECT COUNT(*), COALESCE(SUM(tokens_used), 0) FROM threads").fetchone()
        if row:
            stats["total_threads"] = int(row[0] or 0)
            stats["total_tokens"] = int(row[1] or 0)
        r24 = cur.execute(
            "SELECT COALESCE(SUM(tokens_used), 0) FROM threads WHERE updated_at >= ?",
            (now_s - 86400,),
        ).fetchone()
        r7d = cur.execute(
            "SELECT COALESCE(SUM(tokens_used), 0) FROM threads WHERE updated_at >= ?",
            (now_s - 7 * 86400,),
        ).fetchone()
        stats["tokens_24h"] = int((r24[0] if r24 else 0) or 0)
        stats["tokens_7d"] = int((r7d[0] if r7d else 0) or 0)
        mrows = cur.execute(
            "SELECT model, COUNT(*), COALESCE(SUM(tokens_used), 0) FROM threads "
            "WHERE model IS NOT NULL AND model != '' GROUP BY model ORDER BY SUM(tokens_used) DESC LIMIT 5"
        ).fetchall()
        stats["recent_models"] = [
            {"model": str(m), "threads": int(c), "tokens": int(t or 0)} for m, c, t in mrows
        ]
        con.close()
    except Exception:
        pass
    return stats


def fetch_codex_quota(configured_bin: str = "") -> dict[str, Any]:
    codex_bin = find_codex_bin(configured_bin)
    fetched_at = int(time.time())
    token_stats = read_local_token_stats()

    if codex_bin:
        live = _probe_live_rate_limits(codex_bin)
        if isinstance(live, dict):
            buckets: list[dict[str, Any]] = []
            by_id = live.get("rateLimitsByLimitId")
            if isinstance(by_id, dict) and by_id:
                for b in by_id.values():
                    if isinstance(b, dict):
                        buckets.append(_normalize_bucket(b))
            elif isinstance(live.get("rateLimits"), dict):
                buckets.append(_normalize_bucket(live["rateLimits"]))

            primary_bucket = (
                _normalize_bucket(live["rateLimits"])
                if isinstance(live.get("rateLimits"), dict)
                else (buckets[0] if buckets else None)
            )
            reset_credits = live.get("rateLimitResetCredits") or {}
            return {
                "ok": True,
                "source": "codex_app_server_live",
                "fetched_at": fetched_at,
                "fetched_at_text": dt.datetime.fromtimestamp(fetched_at).astimezone().strftime("%H:%M:%S"),
                "codex_bin": codex_bin,
                "ordinary_usage_allowed": bool(live.get("ordinaryUsageAllowed", True)),
                "primary_bucket": primary_bucket,
                "buckets": buckets,
                "reset_credits_available": int(reset_credits.get("availableCount") or 0),
                "token_stats": token_stats,
            }

    fallback = _read_session_jsonl_rate_limits()
    if fallback:
        return {
            "ok": True,
            **fallback,
            "fetched_at": fetched_at,
            "fetched_at_text": dt.datetime.fromtimestamp(fetched_at).astimezone().strftime("%H:%M:%S"),
            "codex_bin": codex_bin,
            "token_stats": token_stats,
        }

    return {
        "ok": False,
        "source": "unavailable",
        "error": "未能从 Codex app-server 或本地会话日志读取到额度信息，请确认 Codex CLI 已登录。",
        "fetched_at": fetched_at,
        "fetched_at_text": dt.datetime.fromtimestamp(fetched_at).astimezone().strftime("%H:%M:%S"),
        "codex_bin": codex_bin,
        "primary_bucket": None,
        "buckets": [],
        "reset_credits_available": 0,
        "token_stats": token_stats,
    }


def _git_summary(cwd: str) -> dict[str, Any]:
    info: dict[str, Any] = {"is_git": False, "status_short": "", "diff_stat": ""}
    try:
        r = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if r.returncode != 0 or r.stdout.strip() != "true":
            return info
        info["is_git"] = True
        st = subprocess.run(["git", "status", "--short"], cwd=cwd, capture_output=True, text=True, timeout=5)
        df = subprocess.run(["git", "diff", "--stat"], cwd=cwd, capture_output=True, text=True, timeout=5)
        info["status_short"] = st.stdout.strip()[:2500]
        info["diff_stat"] = df.stdout.strip()[:2500]
    except Exception:
        pass
    return info


def _clean_text(val: Any, limit: int = 1200) -> str:
    if val is None:
        return ""
    if isinstance(val, list):
        parts: list[str] = []
        for item in val:
            if isinstance(item, dict):
                t = item.get("text") or item.get("summary_text") or item.get("content") or ""
                if t:
                    parts.append(str(t))
            elif item:
                parts.append(str(item))
        s = "\n".join(parts)
    elif isinstance(val, dict):
        s = str(val.get("text") or val.get("message") or val.get("content") or "")
    else:
        s = str(val)
    s = ANSI_RE.sub("", s).strip()
    if len(s) > limit:
        return s[:limit] + "…"
    return s


def _fmt_command(cmd: Any, cwd: str = "") -> str:
    if isinstance(cmd, list):
        if len(cmd) >= 3 and cmd[1] in ("-lc", "-c"):
            raw = str(cmd[2])
        else:
            raw = " ".join(str(x) for x in cmd)
    else:
        raw = str(cmd or "")
    raw = ANSI_RE.sub("", raw).strip()
    m = SHELL_WRAPPER_RE.match(raw)
    if m:
        raw = m.group("body").strip()
    if cwd:
        prefix = cwd.rstrip("/") + "/"
        raw = raw.replace(prefix, "").replace(f"cd {cwd.rstrip('/')} && ", "")
    # Collapse multi-line heredoc scripts into concise single-line summary
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    if len(lines) > 1:
        raw = f"{lines[0]} … ({len(lines)} 行脚本)"
    elif lines:
        raw = lines[0]
    return raw[:180] + ("…" if len(raw) > 180 else "")


def _rel_path(path: str, cwd: str) -> str:
    p = str(path or "").strip()
    if cwd:
        prefix = cwd.rstrip("/") + "/"
        if p.startswith(prefix):
            return p[len(prefix):]
    return p


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _format_ts(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts).astimezone().strftime("%H:%M:%S")


def format_events_markdown(
    meta: dict[str, Any],
    events: list[dict[str, Any]],
    *,
    include_header: bool = True,
) -> str:
    lines: list[str] = []
    if include_header:
        status = meta.get("status", "unknown")
        act = ACTIVITY_LABELS.get(meta.get("current_activity", ""), meta.get("current_activity", ""))
        elapsed = meta.get("elapsed_sec")
        if elapsed is None and meta.get("started_at"):
            end = meta.get("finished_at") or time.time()
            elapsed = round(max(0.0, float(end) - float(meta["started_at"])), 1)
        counts = meta.get("counts") or {}
        st_txt = f"运行中 · {act}" if status == "running" else act
        header = (
            f"> **Codex 实时进展** · `{st_txt}` · 已耗时 `{elapsed or 0}s`"
            f" · 思考 {counts.get('thought', 0)} · 改写 {counts.get('file', 0)} · 执行 {counts.get('action', 0)}"
        )
        lines.append(header)

    for ev in events:
        kind = ev.get("kind", "status")
        if kind == "status":
            continue
        tag = ev.get("tag") or KIND_TAGS.get(kind, "Codex")
        title = (ev.get("title") or "").strip()
        detail = (ev.get("detail") or "").strip()
        if not title and not detail:
            continue
        lines.append(f"- **[{tag}]** {title or detail.splitlines()[0][:180]}")
        if detail and detail != title and kind in ("error", "plan"):
            snippet = detail if len(detail) <= 240 else detail[:240] + "…"
            indented = "\n  ".join(snippet.splitlines()[:4])
            lines.append(f"  > {indented}")
    return "\n".join(lines)


@dataclass
class CodexJob:
    job_id: str
    stage: str
    mode: str
    cwd: str
    model: str
    reasoning_effort: str
    sandbox: str
    use_worktree: bool
    spec_path: str
    report_path: str
    timeout_sec: int
    job_dir: Path
    started_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    status: str = "running"  # running | completed | failed | cancelled | timed_out
    current_activity: str = "starting"
    current_detail: str = "正在启动 Codex CLI..."
    pid: int | None = None
    session_id: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    counts: dict[str, int] = field(
        default_factory=lambda: {
            "thought": 0,
            "action": 0,
            "file": 0,
            "plan": 0,
            "message": 0,
            "error": 0,
        }
    )
    events: list[dict[str, Any]] = field(default_factory=list)
    agent_messages: list[str] = field(default_factory=list)
    commands_run: list[str] = field(default_factory=list)
    files_touched: list[str] = field(default_factory=list)
    event_errors: list[str] = field(default_factory=list)
    stderr_lines: list[str] = field(default_factory=list)
    result: dict[str, Any] | None = None
    last_msg_file: str = ""
    proc: asyncio.subprocess.Process | None = None
    task: asyncio.Task[Any] | None = None
    condition: asyncio.Condition = field(default_factory=asyncio.Condition)
    _silent_thought_emitted: bool = False
    _last_meta_flush: float = 0.0

    @property
    def meta_path(self) -> Path:
        return self.job_dir / "meta.json"

    @property
    def events_path(self) -> Path:
        return self.job_dir / "events.jsonl"

    @property
    def last_seq(self) -> int:
        return self.events[-1]["seq"] if self.events else 0

    def snapshot_meta(self) -> dict[str, Any]:
        now_t = self.finished_at or time.time()
        return {
            "job_id": self.job_id,
            "stage": self.stage,
            "mode": self.mode,
            "cwd": self.cwd,
            "model": self.model,
            "reasoning_effort": self.reasoning_effort,
            "sandbox": self.sandbox,
            "use_worktree": self.use_worktree,
            "spec_path": self.spec_path,
            "report_path": self.report_path,
            "status": self.status,
            "current_activity": self.current_activity,
            "current_activity_label": ACTIVITY_LABELS.get(self.current_activity, self.current_activity),
            "current_detail": self.current_detail,
            "pid": self.pid,
            "session_id": self.session_id,
            "started_at": self.started_at,
            "updated_at": self.updated_at,
            "finished_at": self.finished_at,
            "elapsed_sec": round(max(0.0, now_t - self.started_at), 1),
            "counts": dict(self.counts),
            "last_seq": self.last_seq,
            "usage": dict(self.usage),
            "files_touched": list(self.files_touched[-30:]),
            "commands_run": list(self.commands_run[-15:]),
            "result": self.result,
        }

    def persist_meta(self, force: bool = False) -> None:
        now_t = time.monotonic()
        if not force and (now_t - self._last_meta_flush) < 0.8:
            return
        self._last_meta_flush = now_t
        try:
            _atomic_write_json(self.meta_path, self.snapshot_meta())
        except Exception:
            pass

    async def append_event(
        self,
        *,
        kind: str,
        title: str,
        detail: str = "",
        phase: str = "completed",
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ts = time.time()
        seq = self.last_seq + 1
        ev: dict[str, Any] = {
            "seq": seq,
            "ts": round(ts, 3),
            "time_text": _format_ts(ts),
            "kind": kind,
            "tag": KIND_TAGS.get(kind, "Codex"),
            "phase": phase,
            "title": title[:300],
            "detail": detail[:6000] if detail else "",
        }
        if extra:
            ev["extra"] = extra
        self.events.append(ev)
        if len(self.events) > 600:
            self.events = self.events[-600:]
        if kind in self.counts:
            self.counts[kind] += 1
        self.updated_at = ts
        if title:
            self.current_detail = f"{ev['tag']} {title}"[:240]

        try:
            self.job_dir.mkdir(parents=True, exist_ok=True)
            with self.events_path.open("a", encoding="utf-8") as fp:
                fp.write(json.dumps(ev, ensure_ascii=False) + "\n")
        except Exception:
            pass

        self.persist_meta(force=kind in ("error", "file", "message"))
        async with self.condition:
            self.condition.notify_all()
        return ev


class CodexJobManager:
    """Manages detached async Codex CLI jobs with real-time JSON event streaming."""

    def __init__(self, data_dir: str | Path) -> None:
        self.jobs_dir = Path(data_dir).expanduser() / "jobs"
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self._jobs: dict[str, CodexJob] = {}
        self._latest_job_id: str | None = None

    def set_data_dir(self, data_dir: str | Path) -> None:
        self.jobs_dir = Path(data_dir).expanduser() / "jobs"
        self.jobs_dir.mkdir(parents=True, exist_ok=True)

    def _prune_old_job_dirs(self, keep: int = 30) -> None:
        try:
            dirs = sorted(
                [p for p in self.jobs_dir.iterdir() if p.is_dir()],
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for old in dirs[keep:]:
                if old.name in self._jobs and self._jobs[old.name].status == "running":
                    continue
                shutil.rmtree(old, ignore_errors=True)
        except Exception:
            pass

    def _build_command(
        self,
        *,
        codex_bin: str,
        prompt: str,
        work_dir: str,
        spec_path: str,
        report_path: str,
        eff_model: str,
        eff_effort: str,
        eff_sandbox: str,
        eff_worktree: bool,
        resume_session_id: str,
        mode: str,
        is_git: bool,
        last_msg_file: str,
    ) -> tuple[list[str], str]:
        cmd: list[str] = [codex_bin, "exec"]
        if eff_model:
            cmd.extend(["-m", eff_model])
        if eff_effort:
            cmd.extend(["-c", f'model_reasoning_effort="{eff_effort}"'])

        if mode == "review":
            cmd.extend(["-s", "read-only", "-C", work_dir, "--json", "-o", last_msg_file])
            if not is_git:
                cmd.append("--skip-git-repo-check")
            cmd.extend(["review"])
            full_prompt = prompt.strip() or "Review the current repository changes for bugs, regressions, and edge cases."
            cmd.append("-")
        elif resume_session_id.strip():
            cmd.extend(["-s", eff_sandbox, "-C", work_dir, "--json", "-o", last_msg_file])
            if not is_git:
                cmd.append("--skip-git-repo-check")
            cmd.extend(["resume", resume_session_id.strip(), "-"])
            full_prompt = prompt
        else:
            cmd.extend(["-s", eff_sandbox, "-C", work_dir, "--json", "-o", last_msg_file])
            if eff_worktree and is_git:
                cmd.append("--worktree")
            if not is_git:
                cmd.append("--skip-git-repo-check")
            cmd.append("-")

            parts: list[str] = []
            if spec_path:
                parts.append(
                    f"请先完整阅读需求与执行方案文档 `{spec_path}`，严格按其中的改动边界、接口约定与验收标准执行。"
                )
            if prompt.strip():
                parts.append(prompt.strip())
            if report_path:
                parts.append(
                    f"完成后请将简明执行报告（修改的文件、执行的验证命令与结果、遗留风险）写入 `{report_path}`，并在最终回复中总结。"
                )
            full_prompt = "\n\n".join(parts)
        return cmd, full_prompt

    async def start_job(
        self,
        *,
        prompt: str,
        cwd: str,
        stage: str,
        codex_cfg: dict[str, Any],
        spec_path: str = "",
        report_path: str = "",
        model: str = "",
        reasoning_effort: str = "",
        sandbox: str = "",
        use_worktree: bool | None = None,
        timeout_sec: int | None = None,
        resume_session_id: str = "",
        mode: str = "exec",
        on_event: Callable[[CodexJob, dict[str, Any]], Awaitable[None] | None] | None = None,
        on_complete: Callable[[CodexJob], Awaitable[None] | None] | None = None,
    ) -> CodexJob:
        codex_bin = find_codex_bin(codex_cfg.get("codex_bin", ""))
        if not codex_bin:
            raise RuntimeError("未找到 codex 可执行文件，请检查 WSL 中的 Codex CLI 安装路径或配置 codex_bin。")

        work_dir = str(Path(cwd).expanduser().resolve())
        if not Path(work_dir).is_dir():
            raise RuntimeError(f"工作目录不存在: {work_dir}")

        eff_model = model.strip() or codex_cfg.get("model", "").strip()
        eff_effort = reasoning_effort.strip() or codex_cfg.get("reasoning_effort", "").strip()
        eff_sandbox = "read-only" if mode == "review" else (sandbox.strip() or codex_cfg.get("sandbox", "workspace-write"))
        eff_worktree = False if mode == "review" else (
            codex_cfg.get("use_worktree", False) if use_worktree is None else use_worktree
        )
        eff_timeout = int(timeout_sec or codex_cfg.get("timeout_sec", 900))
        git_before = await asyncio.to_thread(_git_summary, work_dir)

        job_id = f"cx_{dt.datetime.now().strftime('%H%M%S')}_{uuid.uuid4().hex[:6]}"
        job_dir = self.jobs_dir / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(prefix=f"{job_id}_last_", suffix=".md", delete=False) as tf:
            last_msg_file = tf.name

        cmd, full_prompt = self._build_command(
            codex_bin=codex_bin,
            prompt=prompt,
            work_dir=work_dir,
            spec_path=spec_path,
            report_path=report_path,
            eff_model=eff_model,
            eff_effort=eff_effort,
            eff_sandbox=eff_sandbox,
            eff_worktree=eff_worktree,
            resume_session_id=resume_session_id,
            mode=mode,
            is_git=bool(git_before["is_git"]),
            last_msg_file=last_msg_file,
        )

        job = CodexJob(
            job_id=job_id,
            stage=stage,
            mode=mode,
            cwd=work_dir,
            model=eff_model or "(Codex 默认)",
            reasoning_effort=eff_effort or "(Codex 默认)",
            sandbox=eff_sandbox,
            use_worktree=eff_worktree,
            spec_path=spec_path,
            report_path=report_path,
            timeout_sec=eff_timeout,
            job_dir=job_dir,
            last_msg_file=last_msg_file,
        )
        self._jobs[job_id] = job
        self._latest_job_id = job_id
        job.persist_meta(force=True)
        self._prune_old_job_dirs()

        job.task = asyncio.create_task(
            self._run_job_loop(
                job=job,
                cmd=cmd,
                full_prompt=full_prompt,
                codex_bin=codex_bin,
                on_event=on_event,
                on_complete=on_complete,
            )
        )
        return job

    async def _dispatch_callback(self, cb: Any, *args: Any) -> None:
        if not cb:
            return
        try:
            res = cb(*args)
            if asyncio.iscoroutine(res):
                await res
        except Exception:
            pass

    async def _handle_json_event(
        self,
        job: CodexJob,
        ev: dict[str, Any],
        on_event: Any,
    ) -> None:
        ev_type = str(ev.get("type") or "")
        if ev.get("thread_id") and not job.session_id:
            job.session_id = str(ev["thread_id"])
        if ev.get("session_id") and not job.session_id:
            job.session_id = str(ev["session_id"])

        emitted: dict[str, Any] | None = None

        if ev_type == "thread.started":
            job.current_activity = "thinking"
            job.current_detail = f"会话已建立 ({job.model})，开始分析任务"
            job.persist_meta(force=True)
        elif ev_type == "turn.started":
            job.current_activity = "thinking"
            job.current_detail = "正在思考与规划步骤…"
            job._silent_thought_emitted = False
            job.persist_meta()
        elif ev_type == "turn.completed":
            if isinstance(ev.get("usage"), dict):
                job.usage = ev["usage"]
            job.persist_meta(force=True)
        elif ev_type in ("error", "turn.failed"):
            msg = _clean_text(ev.get("message") or (ev.get("error") or {}).get("message"), 400)
            if msg:
                job.event_errors.append(msg)
                emitted = await job.append_event(kind="error", title=msg, phase="completed")
        elif ev_type in ("item.started", "item.updated", "item.completed") and isinstance(ev.get("item"), dict):
            item = ev["item"]
            phase = ev_type.split(".", 1)[1]
            itype = str(item.get("type") or "").lower().replace("-", "_")

            if itype == "reasoning":
                job.current_activity = "thinking"
                text = _clean_text(
                    item.get("text")
                    or item.get("summary_text")
                    or item.get("summary")
                    or item.get("content"),
                    6000,
                )
                if text and phase == "completed":
                    first_line = text.splitlines()[0][:200]
                    emitted = await job.append_event(
                        kind="thought",
                        title=first_line,
                        detail=text,
                        phase="completed",
                    )
                else:
                    job.current_detail = "正在深度思考与推理…"
                    job.persist_meta()

            elif itype in ("agent_message", "agentmessage"):
                text = _clean_text(item.get("text") or item.get("content"), 6000)
                if text and phase == "completed":
                    job.agent_messages.append(text)
                    msg_phase = str(item.get("phase") or "").lower()
                    is_commentary = msg_phase == "commentary"
                    job.current_activity = "thinking" if is_commentary else "responding"
                    first_line = text.splitlines()[0][:200]
                    emitted = await job.append_event(
                        kind="thought" if is_commentary else "message",
                        title=first_line,
                        detail=text,
                        phase="completed",
                    )

            elif itype in ("command_execution", "commandexecution"):
                raw_cmd = item.get("command") or item.get("cmd")
                cmd_str = _fmt_command(raw_cmd, job.cwd)
                full_cmd = _clean_text(raw_cmd if not isinstance(raw_cmd, list) else " ".join(str(x) for x in raw_cmd), 2000)
                if phase == "started":
                    job.current_activity = "executing"
                    job.current_detail = f"正在执行：{cmd_str}"[:200]
                    job.persist_meta()
                elif phase == "completed":
                    if cmd_str:
                        job.commands_run.append(cmd_str)
                    rc = item.get("exit_code")
                    ok_rc = rc in (None, 0)
                    badge = "✅" if ok_rc else f"❌ exit={rc}"
                    out_txt = _clean_text(item.get("aggregated_output") or item.get("output"), 4000)
                    detail_parts = [f"$ {full_cmd}"] if full_cmd else []
                    if out_txt:
                        detail_parts.append(out_txt)
                    emitted = await job.append_event(
                        kind="action",
                        title=f"{badge} `{cmd_str}`",
                        detail="\n\n".join(detail_parts),
                        phase="completed",
                        extra={"exit_code": rc, "ok": ok_rc, "command": cmd_str},
                    )

            elif itype in ("file_change", "filechange", "patch"):
                job.current_activity = "writing"
                changes = item.get("changes")
                paths: list[str] = []
                file_items: list[dict[str, str]] = []
                if isinstance(changes, list):
                    for ch in changes:
                        if isinstance(ch, dict) and ch.get("path"):
                            kind_c = str(ch.get("kind") or "update").lower()
                            act_lbl = {"add": "新增", "create": "新增", "delete": "删除", "remove": "删除"}.get(kind_c, "修改")
                            raw_p = str(ch["path"])
                            abs_p = str(Path(raw_p) if Path(raw_p).is_absolute() else (Path(job.cwd) / raw_p).resolve())
                            p = _rel_path(raw_p, job.cwd)
                            paths.append(f"{act_lbl} `{p}`")
                            file_items.append({"action": act_lbl, "path": p, "abs_path": abs_p})
                            if p not in job.files_touched:
                                job.files_touched.append(p)
                elif item.get("path"):
                    raw_p = str(item["path"])
                    abs_p = str(Path(raw_p) if Path(raw_p).is_absolute() else (Path(job.cwd) / raw_p).resolve())
                    p = _rel_path(raw_p, job.cwd)
                    paths.append(f"修改 `{p}`")
                    file_items.append({"action": "修改", "path": p, "abs_path": abs_p})
                    if p not in job.files_touched:
                        job.files_touched.append(p)
                if phase == "completed" and paths:
                    summary = "、".join(paths[:5]) + (f" 等 {len(paths)} 个文件" if len(paths) > 5 else "")
                    emitted = await job.append_event(
                        kind="file",
                        title=summary,
                        detail="\n".join(f"[{f['action']}] {f['path']}" for f in file_items),
                        phase="completed",
                        extra={"files": file_items},
                    )
                elif paths:
                    job.current_detail = f"正在改写：{paths[0]}"[:200]
                    job.persist_meta()

            elif itype in ("todo_list", "todolist", "plan"):
                items = item.get("items") or item.get("steps") or []
                if isinstance(items, list) and items and phase == "completed":
                    lines = []
                    done_cnt = 0
                    for t in items[:12]:
                        if isinstance(t, dict):
                            chk = bool(t.get("completed") or t.get("done"))
                            if chk:
                                done_cnt += 1
                            lines.append(f"{'☑' if chk else '☐'} {t.get('text') or t.get('step') or ''}")
                        else:
                            lines.append(str(t))
                    emitted = await job.append_event(
                        kind="plan",
                        title=f"步骤进度 ({done_cnt}/{len(items)})",
                        detail="\n".join(lines),
                        phase="completed",
                    )

            elif itype in ("mcp_tool_call", "web_search", "custom_tool_call"):
                job.current_activity = "executing"
                tname = item.get("tool") or item.get("name") or itype
                query_txt = _clean_text(item.get("query") or item.get("arguments") or "", 120)
                if phase == "started":
                    job.current_detail = f"调用工具 `{tname}`"
                    job.persist_meta()
                elif phase == "completed":
                    emitted = await job.append_event(
                        kind="action",
                        title=f"✅ 工具 `{tname}`" + (f" · {query_txt}" if query_txt else ""),
                        phase="completed",
                    )

            elif itype == "error":
                msg = _clean_text(item.get("message") or item.get("text"), 400)
                if msg:
                    job.event_errors.append(msg)
                    emitted = await job.append_event(kind="error", title=msg, phase=phase)

        if emitted:
            await self._dispatch_callback(on_event, job, emitted)

    async def _run_job_loop(
        self,
        *,
        job: CodexJob,
        cmd: list[str],
        full_prompt: str,
        codex_bin: str,
        on_event: Any,
        on_complete: Any,
    ) -> None:
        started_mono = time.monotonic()
        timed_out = False
        cancelled = False

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=job.cwd,
                env=_build_env_for_codex(codex_bin),
                start_new_session=True,
                limit=2**22,
            )
            job.proc = proc
            job.pid = proc.pid
            job.persist_meta(force=True)

            assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None

            async def _write_stdin() -> None:
                try:
                    proc.stdin.write(full_prompt.encode("utf-8"))
                    await proc.stdin.drain()
                except Exception:
                    pass
                finally:
                    try:
                        proc.stdin.close()
                    except Exception:
                        pass

            async def _drain_stdout() -> None:
                while True:
                    raw = await proc.stdout.readline()
                    if not raw:
                        break
                    line = raw.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    if line.startswith("{"):
                        try:
                            ev = json.loads(line)
                        except Exception:
                            continue
                        if isinstance(ev, dict):
                            await self._handle_json_event(job, ev, on_event)

            async def _drain_stderr() -> None:
                while True:
                    raw = await proc.stderr.readline()
                    if not raw:
                        break
                    line = ANSI_RE.sub("", raw.decode("utf-8", errors="replace")).rstrip()
                    if line:
                        job.stderr_lines.append(line)
                        if len(job.stderr_lines) > 120:
                            job.stderr_lines = job.stderr_lines[-120:]

            writer = asyncio.create_task(_write_stdin())
            out_reader = asyncio.create_task(_drain_stdout())
            err_reader = asyncio.create_task(_drain_stderr())

            try:
                await asyncio.wait_for(
                    asyncio.gather(writer, out_reader, err_reader, proc.wait()),
                    timeout=job.timeout_sec,
                )
            except asyncio.TimeoutError:
                timed_out = True
                await self._terminate_proc(proc)
                for t in (writer, out_reader, err_reader):
                    t.cancel()
                await asyncio.gather(writer, out_reader, err_reader, return_exceptions=True)
            except asyncio.CancelledError:
                cancelled = True
                await self._terminate_proc(proc)
                for t in (writer, out_reader, err_reader):
                    t.cancel()
                await asyncio.gather(writer, out_reader, err_reader, return_exceptions=True)

            duration_sec = round(time.monotonic() - started_mono, 2)
            last_message = ""
            try:
                if job.last_msg_file and Path(job.last_msg_file).exists():
                    last_message = Path(job.last_msg_file).read_text(encoding="utf-8", errors="replace").strip()
            except Exception:
                pass
            if not last_message and job.agent_messages:
                last_message = job.agent_messages[-1]

            git_after = await asyncio.to_thread(_git_summary, job.cwd)
            if cancelled or job.status == "cancelled":
                job.status = "cancelled"
                job.current_activity = "cancelled"
                exit_code = -2
                ok = False
                err_msg = "任务已被手动中止"
            elif timed_out:
                job.status = "timed_out"
                job.current_activity = "timed_out"
                exit_code = -1
                ok = False
                err_msg = f"Codex 执行超过 {job.timeout_sec}s 超时中止"
            else:
                exit_code = int(proc.returncode or 0)
                ok = exit_code == 0
                job.status = "completed" if ok else "failed"
                job.current_activity = "completed" if ok else "failed"
                err_msg = "" if ok else (job.event_errors[-1] if job.event_errors else f"Codex 退出码 {exit_code}")

            job.finished_at = time.time()
            job.result = {
                "ok": ok,
                "job_id": job.job_id,
                "status": job.status,
                "timed_out": timed_out,
                "cancelled": job.status == "cancelled",
                "exit_code": exit_code,
                "duration_sec": duration_sec,
                "session_id": job.session_id,
                "model": job.model,
                "reasoning_effort": job.reasoning_effort,
                "sandbox": job.sandbox,
                "use_worktree": job.use_worktree,
                "usage": dict(job.usage),
                "counts": dict(job.counts),
                "commands_run": list(job.commands_run[-15:]),
                "files_touched": list(job.files_touched[-30:]),
                "last_message": last_message[:12000],
                "errors": list(job.event_errors),
                "error": err_msg,
                "stderr_tail": "\n".join(job.stderr_lines[-30:])[-1500:] if not ok else "",
                "git_after": git_after,
                "cwd": job.cwd,
                "spec_path": job.spec_path,
                "report_path": job.report_path,
                "timestamp": int(job.finished_at),
            }
            await job.append_event(
                kind="status" if ok else "error",
                title=(
                    f"任务执行完成 ({duration_sec}s)"
                    if ok
                    else f"任务结束: {err_msg} ({duration_sec}s)"
                ),
                phase="completed",
            )
            job.persist_meta(force=True)
        except Exception as exc:
            job.finished_at = time.time()
            job.status = "failed"
            job.current_activity = "failed"
            job.result = {
                "ok": False,
                "job_id": job.job_id,
                "status": "failed",
                "exit_code": -1,
                "duration_sec": round(time.monotonic() - started_mono, 2),
                "model": job.model,
                "reasoning_effort": job.reasoning_effort,
                "error": str(exc),
                "timestamp": int(job.finished_at),
            }
            await job.append_event(kind="error", title=f"启动或运行异常: {exc}", phase="completed")
            job.persist_meta(force=True)
        finally:
            try:
                if job.last_msg_file:
                    os.unlink(job.last_msg_file)
            except Exception:
                pass
            async with job.condition:
                job.condition.notify_all()
            await self._dispatch_callback(on_complete, job)

    async def _terminate_proc(self, proc: asyncio.subprocess.Process) -> None:
        if proc.returncode is not None:
            return
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass
        try:
            await asyncio.wait_for(proc.wait(), timeout=2.0)
            return
        except Exception:
            pass
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        try:
            await asyncio.wait_for(proc.wait(), timeout=2.0)
        except Exception:
            pass

    def resolve_job_id(self, job_id: str = "") -> str | None:
        if job_id and (job_id in self._jobs or (self.jobs_dir / job_id / "meta.json").exists()):
            return job_id
        # Prefer currently running job in memory
        for jid, job in reversed(list(self._jobs.items())):
            if job.status == "running":
                return jid
        if self._latest_job_id and (
            self._latest_job_id in self._jobs or (self.jobs_dir / self._latest_job_id / "meta.json").exists()
        ):
            return self._latest_job_id
        try:
            dirs = sorted(
                [p for p in self.jobs_dir.iterdir() if p.is_dir() and (p / "meta.json").exists()],
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if dirs:
                return dirs[0].name
        except Exception:
            pass
        return None

    def _read_disk_job(self, job_id: str, since_seq: int = 0, limit: int = 60) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        jdir = self.jobs_dir / job_id
        meta_p = jdir / "meta.json"
        if not meta_p.exists():
            return None, []
        try:
            meta = json.loads(meta_p.read_text(encoding="utf-8"))
        except Exception:
            return None, []
        events: list[dict[str, Any]] = []
        ev_p = jdir / "events.jsonl"
        if ev_p.exists():
            try:
                with ev_p.open("r", encoding="utf-8", errors="ignore") as fp:
                    for line in fp:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            obj = json.loads(line)
                            if int(obj.get("seq", 0)) > since_seq:
                                events.append(obj)
                        except Exception:
                            continue
            except Exception:
                pass
        if limit > 0 and len(events) > limit:
            events = events[-limit:]
        return meta, events

    async def wait_for_progress(
        self,
        job_id: str = "",
        *,
        since_seq: int = 0,
        wait_sec: float = 0.0,
        limit: int = 50,
        wait_for_finish_only: bool = False,
    ) -> dict[str, Any]:
        resolved = self.resolve_job_id(job_id)
        if not resolved:
            return {
                "found": False,
                "job_id": job_id,
                "status": "none",
                "events": [],
                "next_cursor": since_seq,
                "meta": None,
            }

        job = self._jobs.get(resolved)
        if job is None:
            meta, events = self._read_disk_job(resolved, since_seq=since_seq, limit=limit)
            next_cur = events[-1]["seq"] if events else (meta.get("last_seq", since_seq) if meta else since_seq)
            return {
                "found": meta is not None,
                "job_id": resolved,
                "status": (meta or {}).get("status", "unknown"),
                "meta": meta,
                "events": events,
                "next_cursor": next_cur,
            }

        clamped_wait = max(0.0, min(150.0, float(wait_sec)))
        if clamped_wait > 0 and job.status == "running":
            deadline = time.monotonic() + clamped_wait
            async with job.condition:
                while job.status == "running":
                    has_new = job.last_seq > since_seq
                    if has_new and not wait_for_finish_only:
                        # Small 1.2s coalescing window so rapid events batch cleanly
                        rem = min(1.2, max(0.0, deadline - time.monotonic()))
                        if rem > 0.05:
                            try:
                                await asyncio.wait_for(job.condition.wait(), timeout=rem)
                            except asyncio.TimeoutError:
                                pass
                        break
                    rem = deadline - time.monotonic()
                    if rem <= 0:
                        break
                    try:
                        await asyncio.wait_for(job.condition.wait(), timeout=rem)
                    except asyncio.TimeoutError:
                        break

        meta = job.snapshot_meta()
        new_events = [e for e in job.events if int(e.get("seq", 0)) > since_seq]
        if limit > 0 and len(new_events) > limit:
            new_events = new_events[-limit:]
        next_cur = new_events[-1]["seq"] if new_events else max(since_seq, job.last_seq)
        return {
            "found": True,
            "job_id": job.job_id,
            "status": job.status,
            "meta": meta,
            "events": new_events,
            "next_cursor": next_cur,
        }

    async def cancel_job(self, job_id: str = "") -> dict[str, Any]:
        resolved = self.resolve_job_id(job_id)
        if not resolved or resolved not in self._jobs:
            return {"ok": False, "error": "当前没有可中止的运行中 Codex 任务。"}
        job = self._jobs[resolved]
        if job.status != "running":
            return {"ok": True, "job_id": job.job_id, "status": job.status, "message": f"任务已处于 `{job.status}` 状态。"}
        job.status = "cancelled"
        job.current_activity = "cancelled"
        if job.proc:
            await self._terminate_proc(job.proc)
        if job.task and not job.task.done():
            job.task.cancel()
            try:
                await asyncio.wait_for(asyncio.gather(job.task, return_exceptions=True), timeout=3.0)
            except Exception:
                pass
        return {
            "ok": True,
            "job_id": job.job_id,
            "status": job.status,
            "meta": job.snapshot_meta(),
            "message": f"已中止 Codex 任务 `{job.job_id}`。",
        }

    def get_latest_summary(self, limit_events: int = 40) -> dict[str, Any] | None:
        resolved = self.resolve_job_id("")
        if not resolved:
            return None
        job = self._jobs.get(resolved)
        if job is not None:
            return {
                "meta": job.snapshot_meta(),
                "events": job.events[-limit_events:],
            }
        meta, events = self._read_disk_job(resolved, since_seq=0, limit=limit_events)
        if not meta:
            return None
        return {"meta": meta, "events": events}


async def run_codex_exec(
    *,
    prompt: str,
    cwd: str,
    codex_cfg: dict[str, Any],
    spec_path: str = "",
    report_path: str = "",
    model: str = "",
    reasoning_effort: str = "",
    sandbox: str = "",
    use_worktree: bool | None = None,
    timeout_sec: int | None = None,
    resume_session_id: str = "",
    mode: str = "exec",
    data_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Compatibility helper executing a Codex job to completion."""
    mgr = CodexJobManager(data_dir or tempfile.gettempdir())
    try:
        job = await mgr.start_job(
            prompt=prompt,
            cwd=cwd,
            stage=mode,
            codex_cfg=codex_cfg,
            spec_path=spec_path,
            report_path=report_path,
            model=model,
            reasoning_effort=reasoning_effort,
            sandbox=sandbox,
            use_worktree=use_worktree,
            timeout_sec=timeout_sec,
            resume_session_id=resume_session_id,
            mode=mode,
        )
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    if job.task:
        await job.task
    return job.result or {"ok": False, "error": "Codex 任务未返回结果"}
