"""Persistent configuration, presets, stage board, and run history store."""

from __future__ import annotations

import copy
import fcntl
import hashlib
import json
import re
import os
import time
from pathlib import Path
from typing import Any

STAGES: list[dict[str, str]] = [
    {"id": "analyze", "label": "需求理解", "desc": "澄清需求、摸清代码库与约束"},
    {"id": "plan", "label": "方案拆分", "desc": "生成结构化 Spec 与验收标准"},
    {"id": "implement", "label": "编码实现", "desc": "按方案编写代码并执行自测"},
    {"id": "test", "label": "独立测试", "desc": "核对 Diff、运行验证与边界测试"},
    {"id": "review", "label": "交叉审查", "desc": "独立 Code Review 与风险检查"},
]

STAGE_IDS = [s["id"] for s in STAGES]
VALID_EXECUTORS = {"agy", "codex", "skip"}
VALID_SANDBOXES = {"read-only", "workspace-write", "danger-full-access"}
VALID_STAGE_STATUSES = {"pending", "running", "waiting_approval", "done", "failed", "skipped"}

PRESETS: dict[str, dict[str, Any]] = {
    "solo": {
        "id": "solo",
        "name": "AGY 独立完成",
        "short": "Solo",
        "description": "全部阶段由 AGY 独立完成，不调度外部 Codex CLI。",
        "stages": {
            "analyze": {"executor": "agy", "pause_after": False},
            "plan": {"executor": "agy", "pause_after": False},
            "implement": {"executor": "agy", "pause_after": False},
            "test": {"executor": "agy", "pause_after": False},
            "review": {"executor": "skip", "pause_after": False},
        },
    },
    "standard": {
        "id": "standard",
        "name": "标准三段协作",
        "short": "AGY → Codex → AGY",
        "description": "AGY 理解并拆分方案（可先确认），下发 Codex 编码实现并自测，最后 AGY 独立测试验收。",
        "stages": {
            "analyze": {"executor": "agy", "pause_after": False},
            "plan": {"executor": "agy", "pause_after": True},
            "implement": {"executor": "codex", "pause_after": False},
            "test": {"executor": "agy", "pause_after": False},
            "review": {"executor": "skip", "pause_after": False},
        },
    },
    "review_only": {
        "id": "review_only",
        "name": "AGY 主导 + Codex 审查",
        "short": "AGY + Codex Review",
        "description": "AGY 完成分析、实现与测试，最后交由 Codex 独立做 Code Review 找隐患。",
        "stages": {
            "analyze": {"executor": "agy", "pause_after": False},
            "plan": {"executor": "agy", "pause_after": False},
            "implement": {"executor": "agy", "pause_after": False},
            "test": {"executor": "agy", "pause_after": False},
            "review": {"executor": "codex", "pause_after": False},
        },
    },
    "codex_heavy": {
        "id": "codex_heavy",
        "name": "Codex 深度执行 + AGY 验收",
        "short": "Codex 重度",
        "description": "AGY 负责需求澄清与最终测试验收，方案拆分与编码实现交由 Codex 完成。",
        "stages": {
            "analyze": {"executor": "agy", "pause_after": False},
            "plan": {"executor": "codex", "pause_after": True},
            "implement": {"executor": "codex", "pause_after": False},
            "test": {"executor": "agy", "pause_after": False},
            "review": {"executor": "agy", "pause_after": False},
        },
    },
    "custom": {
        "id": "custom",
        "name": "自定义编排",
        "short": "Custom",
        "description": "按每个阶段自由指定执行者（AGY / Codex / 跳过）与人工确认闸门。",
        "stages": {
            "analyze": {"executor": "agy", "pause_after": False},
            "plan": {"executor": "agy", "pause_after": True},
            "implement": {"executor": "codex", "pause_after": False},
            "test": {"executor": "agy", "pause_after": False},
            "review": {"executor": "skip", "pause_after": False},
        },
    },
}


def default_config() -> dict[str, Any]:
    return {
        "version": 1,
        "mode": "standard",
        "stages": copy.deepcopy(PRESETS["standard"]["stages"]),
        "codex": {
            "model": "",  # empty => inherit ~/.codex/config.toml default
            "reasoning_effort": "",  # empty => inherit ~/.codex/config.toml default
            "sandbox": "workspace-write",
            "use_worktree": False,
            "timeout_sec": 1800,
            "idle_timeout_sec": 600,
            "on_timeout": "warn",
            "max_retries": 2,
            "fallback_to_agy": True,
            "codex_bin": "",
        },
        "handoff": {
            "spec_path": ".collab/spec.md",
            "report_path": ".collab/exec_report.md",
            "auto_git_snapshot": False,
        },
        "ui": {
            "show_turn_banner": True,
        },
        "updated_at": int(time.time()),
    }


def default_board(config: dict[str, Any]) -> dict[str, Any]:
    stages_state: dict[str, Any] = {}
    cfg_stages = config.get("stages", {})
    for s in STAGES:
        sid = s["id"]
        scfg = cfg_stages.get(sid, {"executor": "agy", "pause_after": False})
        executor = scfg.get("executor", "agy")
        stages_state[sid] = {
            "id": sid,
            "label": s["label"],
            "executor": executor,
            "status": "skipped" if executor == "skip" else "pending",
            "summary": "",
            "updated_at": None,
        }
    return {
        "task_title": "",
        "cwd": "",
        "spec_path": config.get("handoff", {}).get("spec_path", ".collab/spec.md"),
        "report_path": config.get("handoff", {}).get("report_path", ".collab/exec_report.md"),
        "active_stage": None,
        "active_job_id": None,
        "last_session_id": None,
        "stages": stages_state,
        "updated_at": int(time.time()),
    }


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path) -> Any | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def normalize_cwd(cwd: str) -> str:
    return str(Path(cwd).expanduser().resolve()) if cwd else ""


def matches_scope(record: dict[str, Any], conversation_id: str, cwd: str, scope: str) -> bool:
    if scope == "session":
        return (record.get("conversation_id") or "") == conversation_id
    if scope == "project":
        return bool(cwd) and normalize_cwd(record.get("cwd") or "") == normalize_cwd(cwd)
    return scope == "all"


class ConfigStore:
    def __init__(self, data_dir: str | Path) -> None:
        self.data_dir = Path(data_dir).expanduser()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config_path = self.data_dir / "config.json"
        self.board_path = self.data_dir / "board.json"
        self.sessions_path = self.data_dir / "sessions.json"
        self.runs_path = self.data_dir / "runs.json"
        self.quota_cache_path = self.data_dir / "quota_cache.json"

    def load_config(self, workspace_cwd: str | None = None) -> dict[str, Any]:
        cfg = default_config()
        saved = _read_json(self.config_path)
        if isinstance(saved, dict):
            cfg = _deep_merge(cfg, saved)

        if workspace_cwd:
            ws_file = Path(workspace_cwd) / ".agents" / "codex-collab.json"
            ws_saved = _read_json(ws_file)
            if isinstance(ws_saved, dict):
                cfg = _deep_merge(cfg, ws_saved)

        return self._normalize_config(cfg)

    def _normalize_config(self, cfg: dict[str, Any]) -> dict[str, Any]:
        mode = cfg.get("mode", "standard")
        if mode not in PRESETS:
            mode = "custom"
        cfg["mode"] = mode

        stages = cfg.get("stages") if isinstance(cfg.get("stages"), dict) else {}
        norm_stages: dict[str, dict[str, Any]] = {}
        fallback_stages = PRESETS.get(mode, PRESETS["standard"])["stages"]
        for sid in STAGE_IDS:
            raw = stages.get(sid) if isinstance(stages.get(sid), dict) else fallback_stages[sid]
            ex = raw.get("executor", fallback_stages[sid]["executor"])
            if ex not in VALID_EXECUTORS:
                ex = "agy"
            norm_stages[sid] = {
                "executor": ex,
                "pause_after": bool(raw.get("pause_after", False)),
            }
        cfg["stages"] = norm_stages

        codex = cfg.get("codex") if isinstance(cfg.get("codex"), dict) else {}
        if codex.get("sandbox") not in VALID_SANDBOXES:
            codex["sandbox"] = "workspace-write"
        for key, default, low, high in (
            ("idle_timeout_sec", 600, 60, 7200),
            ("timeout_sec", 1800, 120, 14400),
        ):
            try:
                value = int(codex.get(key, default))
            except (ValueError, TypeError, OverflowError):
                value = default
            codex[key] = max(low, min(high, value)) if value else 0
        if codex.get("on_timeout") not in ("warn", "terminate"):
            codex["on_timeout"] = "warn"
        try:
            codex["max_retries"] = max(0, min(5, int(codex.get("max_retries", 2))))
        except Exception:
            codex["max_retries"] = 2
        codex["use_worktree"] = bool(codex.get("use_worktree", False))
        codex["fallback_to_agy"] = bool(codex.get("fallback_to_agy", True))
        codex["model"] = str(codex.get("model") or "").strip()
        codex["reasoning_effort"] = str(codex.get("reasoning_effort") or "").strip()
        codex["codex_bin"] = str(codex.get("codex_bin") or "").strip()
        cfg["codex"] = codex

        handoff = cfg.get("handoff") if isinstance(cfg.get("handoff"), dict) else {}
        handoff["spec_path"] = str(handoff.get("spec_path") or ".collab/spec.md").strip()
        handoff["report_path"] = str(handoff.get("report_path") or ".collab/exec_report.md").strip()
        handoff["auto_git_snapshot"] = bool(handoff.get("auto_git_snapshot", False))
        cfg["handoff"] = handoff

        ui = cfg.get("ui") if isinstance(cfg.get("ui"), dict) else {}
        ui["show_turn_banner"] = bool(ui.get("show_turn_banner", True))
        cfg["ui"] = ui
        return cfg

    def save_config(
        self,
        patch: dict[str, Any],
        apply_preset_stages: bool = False,
    ) -> dict[str, Any]:
        current = self.load_config()
        merged = _deep_merge(current, patch)

        new_mode = patch.get("mode")
        if (
            apply_preset_stages
            and isinstance(new_mode, str)
            and new_mode in PRESETS
            and new_mode != "custom"
            and "stages" not in patch
        ):
            merged["stages"] = copy.deepcopy(PRESETS[new_mode]["stages"])
        elif "stages" in patch and new_mode is None:
            # Auto-detect whether stages still match a preset or became custom.
            matched_mode = None
            for pid, preset in PRESETS.items():
                if pid == "custom":
                    continue
                if merged.get("stages") == preset["stages"]:
                    matched_mode = pid
                    break
            merged["mode"] = matched_mode or "custom"

        merged["updated_at"] = int(time.time())
        normalized = self._normalize_config(merged)
        _atomic_write_json(self.config_path, normalized)
        return normalized

    def _board_file(self, conversation_id: str) -> Path:
        if not conversation_id:
            return self.board_path
        safe = conversation_id
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", safe):
            safe = "~" + hashlib.sha256(conversation_id.encode()).hexdigest()
        return self.data_dir / "boards" / f"{safe}.json"

    def load_sessions(self) -> dict[str, Any]:
        data = _read_json(self.sessions_path)
        if isinstance(data, dict) and isinstance(data.get("sessions"), dict):
            return data
        return {"sessions": {}, "last_active_conversation_id": ""}

    def register_session(self, conversation_id: str, cwd: str, *, active: bool = True) -> None:
        if not conversation_id:
            return
        # Hook processes and the shared MCP server can update the registry concurrently.
        with (self.data_dir / "sessions.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            data = self.load_sessions()
            sessions = data["sessions"]
            prev = sessions.pop(conversation_id, {})
            cwd = normalize_cwd(cwd or prev.get("cwd", ""))
            board = self.load_board(self.load_config(cwd), conversation_id, initial_cwd=cwd)
            entry = dict(conversation_id=conversation_id, cwd=cwd, project_name=Path(cwd).name,
                         task_title=board.get("task_title", ""), updated_at=time.time())
            data["sessions"] = dict([(conversation_id, entry), *list(sessions.items())[:49]])
            if active:
                data["last_active_conversation_id"] = conversation_id
            _atomic_write_json(self.sessions_path, data)

    def load_board(self, cfg: dict[str, Any] | None = None, conversation_id: str = "",
                   *, initial_cwd: str = "") -> dict[str, Any]:
        cfg = cfg or self.load_config()
        path = self._board_file(conversation_id)
        board = _read_json(path)
        if not isinstance(board, dict) or not isinstance(board.get("stages"), dict):
            board = default_board(cfg)
            board.update(conversation_id=conversation_id, cwd=initial_cwd)
            _atomic_write_json(path, board)
        # Apply current routing lazily, without writing other sessions on config changes.
        for sid in STAGE_IDS:
            ex = cfg["stages"][sid]["executor"]
            st = board["stages"].get(sid)
            if not isinstance(st, dict):
                continue
            if st.get("status") == "pending":
                st["executor"] = ex
            if ex == "skip" and st.get("status") == "pending":
                st["status"] = "skipped"
            elif ex != "skip" and st.get("status") == "skipped" and st.get("executor") == "skip":
                st["executor"] = ex
                st["status"] = "pending"
        return board

    def reset_board(self, task_title: str = "", cwd: str = "", conversation_id: str = "") -> dict[str, Any]:
        board = default_board(self.load_config(cwd))
        board.update(task_title=task_title, cwd=normalize_cwd(cwd), conversation_id=conversation_id)
        _atomic_write_json(self._board_file(conversation_id), board)
        self.register_session(conversation_id, cwd, active=False)
        return board

    def update_stage(
        self,
        stage: str,
        status: str,
        executor: str | None = None,
        summary: str | None = None,
        task_title: str | None = None,
        cwd: str | None = None,
        spec_path: str | None = None,
        report_path: str | None = None,
        session_id: str | None = None,
        job_id: str | None = None,
        conversation_id: str = "",
    ) -> dict[str, Any]:
        if cwd is None and conversation_id:
            cwd_for_config = self.load_sessions()["sessions"].get(conversation_id, {}).get("cwd", "")
        else:
            cwd_for_config = cwd or ""
        board = self.load_board(self.load_config(cwd_for_config), conversation_id, initial_cwd=cwd_for_config)
        if task_title is not None:
            board["task_title"] = task_title
        if cwd is not None:
            board["cwd"] = normalize_cwd(cwd)
        if spec_path is not None:
            board["spec_path"] = spec_path
        if report_path is not None:
            board["report_path"] = report_path
        if session_id is not None:
            board["last_session_id"] = session_id
        if job_id is not None:
            board["active_job_id"] = job_id

        if stage in board["stages"]:
            st = board["stages"][stage]
            if status in VALID_STAGE_STATUSES:
                st["status"] = status
            if executor in VALID_EXECUTORS:
                st["executor"] = executor
            if summary is not None:
                st["summary"] = summary
            st["updated_at"] = int(time.time())
            if status in ("running", "waiting_approval"):
                board["active_stage"] = stage
            elif board.get("active_stage") == stage and status in ("done", "failed", "skipped"):
                board["active_stage"] = None

        board["updated_at"] = int(time.time())
        _atomic_write_json(self._board_file(conversation_id), board)
        if task_title is not None or cwd is not None:
            self.register_session(conversation_id, board["cwd"], active=False)
        return board

    def load_runs(self, limit: int = 20, *, conversation_id: str = "", cwd: str = "",
                  scope: str = "all") -> list[dict[str, Any]]:
        data = _read_json(self.runs_path)
        if not isinstance(data, list):
            return []
        return [r for r in data if isinstance(r, dict) and matches_scope(r, conversation_id, cwd, scope)][:limit]

    def append_run(self, record: dict[str, Any], max_items: int = 40) -> list[dict[str, Any]]:
        runs = self.load_runs(limit=max_items)
        runs.insert(0, {"conversation_id": "", **record})
        runs = runs[:max_items]
        _atomic_write_json(self.runs_path, runs)
        return runs

    def load_quota_cache(self) -> dict[str, Any] | None:
        data = _read_json(self.quota_cache_path)
        return data if isinstance(data, dict) else None

    def save_quota_cache(self, quota: dict[str, Any]) -> None:
        _atomic_write_json(self.quota_cache_path, quota)
