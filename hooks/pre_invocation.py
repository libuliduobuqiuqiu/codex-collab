#!/usr/bin/env python3
"""Register sessions and inject Codex Collab routing on turn start."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.config_store import PRESETS, STAGES, ConfigStore, normalize_cwd  # noqa: E402


def main() -> None:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except Exception:
        print("{}")
        return

    # Only inject once at the start of a user turn (debounce follow-up tool calls).
    session_start = payload.get("hookEventName") == "SessionStart"
    if not session_start and int(payload.get("invocationNum", 0)) != 0:
        print("{}")
        return

    data_dir = Path(
        os.environ.get("PLUGIN_DATA")
        or os.environ.get("CODEX_COLLAB_DATA_DIR")
        or str(Path.home() / ".gemini/config/plugin-data/codex-collab")
    ).expanduser()

    store = ConfigStore(data_dir)
    cwd = normalize_cwd(payload.get("cwd") or (payload.get("workspacePaths") or [""])[0])
    conversation_id = str(payload.get("conversationId") or "")
    store.register_session(conversation_id, cwd)
    if session_start:
        print("{}")
        return
    cfg = store.load_config(cwd)

    mode = str(cfg.get("mode") or "standard")
    mode_name = PRESETS[mode]["name"]
    stages = cfg["stages"]

    chain_parts = []
    codex_stages = []
    pause_stages = []
    for stage in STAGES:
        sid, label = stage["id"], stage["label"]
        sc = stages.get(sid) or {"executor": "agy", "pause_after": False}
        ex = sc.get("executor", "agy")
        if ex == "skip":
            continue
        who = "Codex" if ex == "codex" else "AGY"
        pause_tag = "⏸" if sc.get("pause_after") else ""
        chain_parts.append(f"{label}[{who}{pause_tag}]")
        if ex == "codex":
            codex_stages.append(sid)
        if sc.get("pause_after"):
            pause_stages.append(sid)

    chain_text = " → ".join(chain_parts) if chain_parts else "AGY 独立完成"
    codex_cfg = cfg.get("codex") or {}
    handoff = cfg.get("handoff") or {}
    model_txt = codex_cfg.get("model") or "Codex默认"
    effort_txt = codex_cfg.get("reasoning_effort") or "默认"

    if mode == "solo" or not codex_stages:
        sys_msg = (
            f"[Codex Collab Active Policy] mode={mode} ({mode_name}). "
            "Handle this turn independently with AGY. Do NOT dispatch Codex CLI unless the user explicitly asks to override."
        )
    else:
        sys_msg = (
            f"[Codex Collab Active Policy] mode={mode} ({mode_name}) | routing: {chain_text} | "
            f"codex_stages={','.join(codex_stages)} | pause_after={','.join(pause_stages) or 'none'} | "
            f"spec={handoff.get('spec_path', '.collab/spec.md')} | report={handoff.get('report_path', '.collab/exec_report.md')} | "
            f"codex_model={model_txt} ({effort_txt}), sandbox={codex_cfg.get('sandbox', 'workspace-write')}, "
            f"max_retries={codex_cfg.get('max_retries', 2)}, fallback_to_agy={codex_cfg.get('fallback_to_agy', True)}. "
            "For multi-step coding tasks, follow the `codex-collab` skill, respect pause gates, and keep the side pane board updated."
        )

    sys_msg += (
        f" | conversation_id={conversation_id} | cwd={cwd}"
        f" | idle_timeout_sec={codex_cfg['idle_timeout_sec']} | timeout_sec={codex_cfg['timeout_sec']}"
        f" | on_timeout={codex_cfg['on_timeout']} (0 = unlimited). Pass conversation_id to all scoped tools."
    )
    step_body: dict[str, Any] = {"systemMessage": sys_msg}

    if (cfg.get("ui") or {}).get("show_turn_banner", True):
        quota_suffix = ""
        qcache = store.load_quota_cache()
        if qcache and qcache.get("ok"):
            pb = qcache.get("primary_bucket") or {}
            p5 = (pb.get("primary") or {}).get("remaining_percent")
            p7 = (pb.get("secondary") or {}).get("remaining_percent")
            if p5 is not None and p7 is not None:
                quota_suffix = f" · Codex 剩余额度 `5h: {p5}%` / `7d: {p7}%`"
        banner = f"> **Codex 协作台** · `{mode_name}` · {chain_text}{quota_suffix}"
        step_body["metadata"] = {"user_markdown": banner}

    out = {"injectSteps": [{"systemMessage": step_body}]}
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
