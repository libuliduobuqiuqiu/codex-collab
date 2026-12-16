#!/usr/bin/env python3
"""Fast PreInvocation hook injecting active Codex Collab routing on turn start."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

STAGE_LABELS = [
    ("analyze", "需求理解"),
    ("plan", "方案拆分"),
    ("implement", "编码实现"),
    ("test", "独立测试"),
    ("review", "交叉审查"),
]

MODE_NAMES = {
    "solo": "AGY 独立完成",
    "standard": "标准三段协作",
    "review_only": "AGY 主导 + Codex 审查",
    "codex_heavy": "Codex 深度执行 + AGY 验收",
    "custom": "自定义编排",
}

DEFAULT_STAGES = {
    "analyze": {"executor": "agy", "pause_after": False},
    "plan": {"executor": "agy", "pause_after": True},
    "implement": {"executor": "codex", "pause_after": False},
    "test": {"executor": "agy", "pause_after": False},
    "review": {"executor": "skip", "pause_after": False},
}


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def main() -> None:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except Exception:
        print("{}")
        return

    # Only inject once at the start of a user turn (debounce follow-up tool calls).
    if int(payload.get("invocationNum", 0)) != 0:
        print("{}")
        return

    data_dir = Path(
        os.environ.get("PLUGIN_DATA")
        or os.environ.get("CODEX_COLLAB_DATA_DIR")
        or str(Path.home() / ".gemini/config/plugin-data/codex-collab")
    ).expanduser()

    cfg: dict[str, Any] = {
        "mode": "standard",
        "stages": DEFAULT_STAGES,
        "codex": {
            "model": "",
            "reasoning_effort": "",
            "sandbox": "workspace-write",
            "use_worktree": False,
            "max_retries": 2,
            "fallback_to_agy": True,
        },
        "handoff": {
            "spec_path": ".collab/spec.md",
            "report_path": ".collab/exec_report.md",
        },
        "ui": {"show_turn_banner": True},
    }

    saved = _read_json(data_dir / "config.json")
    if saved:
        cfg = _merge(cfg, saved)

    cwd = payload.get("cwd") or ""
    if cwd:
        ws_saved = _read_json(Path(cwd) / ".agents" / "codex-collab.json")
        if ws_saved:
            cfg = _merge(cfg, ws_saved)

    mode = str(cfg.get("mode") or "standard")
    mode_name = MODE_NAMES.get(mode, mode)
    stages = cfg.get("stages") or DEFAULT_STAGES

    chain_parts = []
    codex_stages = []
    pause_stages = []
    for sid, label in STAGE_LABELS:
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

    step_body: dict[str, Any] = {"systemMessage": sys_msg}

    if (cfg.get("ui") or {}).get("show_turn_banner", True):
        quota_suffix = ""
        qcache = _read_json(data_dir / "quota_cache.json")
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
