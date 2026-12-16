#!/usr/bin/env python3
"""Antigravity MCP Server + MCP App backend for Codex CLI multi-model collaboration."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from mcp import types
from mcp.server.mcpserver import MCPServer

# Ensure plugin root is on sys.path when executed as script
PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

from server.codex_bridge import (  # noqa: E402
    CodexJob,
    CodexJobManager,
    fetch_codex_quota,
    find_codex_bin,
    format_events_markdown,
    read_codex_models,
)
from server.config_store import (  # noqa: E402
    PRESETS,
    STAGES,
    ConfigStore,
)

APP_URI = "ui://codex-collab/app.html"
PANE_META: dict[str, Any] = {
    "ui": {"resourceUri": APP_URI},
    "com.google.antigravity/ui": {
        "entrypoints": [
            {"type": "aux_pane", "title": "Codex 协作台"},
            {"type": "global", "title": "Codex 协作台"},
        ]
    },
}
APP_ONLY_META: dict[str, Any] = {
    "ui": {"visibility": ["app"]},
}

_DATA_DIR = Path(
    os.environ.get("CODEX_COLLAB_DATA_DIR")
    or os.environ.get("PLUGIN_DATA")
    or str(Path.home() / ".gemini/config/plugin-data/codex-collab")
).expanduser()

store = ConfigStore(_DATA_DIR)
jobs = CodexJobManager(_DATA_DIR)
_board_throttle: dict[str, float] = {}

mcp = MCPServer(
    name="codex-collab",
    title="Codex 协作台",
    instructions=(
        "Multi-model collaboration orchestrator between Antigravity (AGY) and local WSL Codex CLI. "
        "Respect the active mode and per-stage routing table, keep the side pane board updated, "
        "use spec/report files for handoff, and relay live [Codex · 思考]/[Codex · 执行] progress "
        "via codex_job_progress into the user conversation while long Codex jobs run."
    ),
)


def _load_app_html() -> str:
    override = os.environ.get("CODEX_COLLAB_APP_HTML")
    html_path = Path(override) if override else (PLUGIN_ROOT / "ui" / "dist" / "app.html")
    if html_path.exists():
        return html_path.read_text(encoding="utf-8")
    return (
        "<!doctype html><html><body style='font-family:sans-serif;padding:16px'>"
        "<h3>Codex 协作台 UI 未构建</h3>"
        f"<p>未找到 {html_path}</p></body></html>"
    )


def _format_routing_summary(cfg: dict[str, Any]) -> str:
    mode = cfg.get("mode", "standard")
    preset_name = PRESETS.get(mode, {}).get("name", mode)
    parts: list[str] = []
    for s in STAGES:
        sid = s["id"]
        scfg = cfg["stages"].get(sid, {})
        ex = scfg.get("executor", "agy")
        if ex == "skip":
            continue
        badge = "AGY" if ex == "agy" else "Codex"
        pause = "(需确认)" if scfg.get("pause_after") else ""
        parts.append(f"{s['label']}[{badge}{pause}]")
    codex_model = cfg["codex"].get("model") or "Codex默认"
    effort = cfg["codex"].get("reasoning_effort") or "默认"
    return f"模式: {preset_name} ({mode}) | 流程: {' → '.join(parts)} | Codex: {codex_model} ({effort})"


def _format_quota_summary(quota: dict[str, Any] | None) -> str:
    if not quota or not quota.get("ok"):
        return f"Codex 额度: 暂不可用 ({(quota or {}).get('error', '未刷新')})"
    pb = quota.get("primary_bucket") or {}
    p = pb.get("primary") or {}
    s = pb.get("secondary") or {}
    lines = [
        f"Codex 额度状态 ({quota.get('source', '')} · {quota.get('fetched_at_text', '')}):",
        f"- 套餐: {pb.get('plan_type') or 'unknown'} | 常规可用: {'是' if quota.get('ordinary_usage_allowed') else '否'} | 免费重置次数: {quota.get('reset_credits_available', 0)}",
    ]
    if p:
        lines.append(
            f"- {p.get('label', '5小时窗口')}: 已用 {p.get('used_percent')}% / 剩余 {p.get('remaining_percent')}% (重置: {p.get('resets_at_text')} · {p.get('countdown_text')})"
        )
    if s:
        lines.append(
            f"- {s.get('label', '7天窗口')}: 已用 {s.get('used_percent')}% / 剩余 {s.get('remaining_percent')}% (重置: {s.get('resets_at_text')} · {s.get('countdown_text')})"
        )
    ts = quota.get("token_stats") or {}
    if ts.get("total_tokens"):
        lines.append(
            f"- 本地 Codex Token 统计: 近24h {ts.get('tokens_24h', 0):,} | 近7天 {ts.get('tokens_7d', 0):,} | 累计 {ts.get('total_tokens', 0):,} ({ts.get('total_threads', 0)} 会话)"
        )
    return "\n".join(lines)


async def _get_quota_smart(force_live: bool = False, max_age_sec: int = 90) -> dict[str, Any]:
    cfg = store.load_config()
    cached = store.load_quota_cache()
    now = int(time.time())
    if not force_live and cached and cached.get("ok") and (now - int(cached.get("fetched_at") or 0)) <= max_age_sec:
        return cached
    quota = await asyncio.to_thread(fetch_codex_quota, cfg["codex"].get("codex_bin", ""))
    store.save_quota_cache(quota)
    return quota


async def _build_full_state(force_refresh_quota: bool = False, workspace_cwd: str | None = None) -> dict[str, Any]:
    cfg = store.load_config(workspace_cwd=workspace_cwd)
    board = store.load_board(cfg)
    runs = store.load_runs(limit=15)
    models_info = read_codex_models()
    quota = await _get_quota_smart(force_live=force_refresh_quota)
    codex_bin = find_codex_bin(cfg["codex"].get("codex_bin", ""))
    active_job = jobs.get_latest_summary(limit_events=60)
    return {
        "config": cfg,
        "presets": list(PRESETS.values()),
        "stages_meta": STAGES,
        "board": board,
        "runs": runs,
        "active_job": active_job,
        "models_info": models_info,
        "quota": quota,
        "codex_bin": codex_bin,
        "data_dir": str(store.data_dir),
    }


def _on_job_event(job: CodexJob, ev: dict[str, Any]) -> None:
    now_m = time.monotonic()
    last = _board_throttle.get(job.job_id, 0.0)
    if (now_m - last) < 1.8 and ev.get("kind") not in ("error", "file", "message"):
        return
    _board_throttle[job.job_id] = now_m
    elapsed = round(max(0.0, time.time() - job.started_at))
    tag = ev.get("tag", "[Codex]")
    title = (ev.get("title") or "").strip()[:110]
    store.update_stage(
        stage=job.stage,
        status="running",
        executor="codex",
        summary=f"{tag} {title} ({elapsed}s)",
        job_id=job.job_id,
        session_id=job.session_id,
    )


async def _on_job_complete(job: CodexJob) -> None:
    _board_throttle.pop(job.job_id, None)
    result = job.result or {"ok": False, "error": "任务无返回结果"}
    await _get_quota_smart(force_live=True)

    run_record = {
        "job_id": job.job_id,
        "timestamp": result.get("timestamp") or int(time.time()),
        "stage": job.stage,
        "mode": job.mode,
        "ok": bool(result.get("ok")),
        "status": job.status,
        "exit_code": result.get("exit_code"),
        "duration_sec": result.get("duration_sec"),
        "model": result.get("model"),
        "reasoning_effort": result.get("reasoning_effort"),
        "session_id": result.get("session_id"),
        "usage": result.get("usage") or {},
        "counts": result.get("counts") or {},
        "cwd": job.cwd,
        "summary": (result.get("last_message") or result.get("error") or "")[:300],
    }
    store.append_run(run_record)

    final_status = "done" if result.get("ok") else "failed"
    short_sum = (
        f"完成 ({result.get('duration_sec')}s, model={result.get('model')})"
        if result.get("ok")
        else f"{job.status} (exit={result.get('exit_code')}, {result.get('error') or (result.get('errors') or [''])[0]})"
    )
    store.update_stage(
        stage=job.stage,
        status=final_status,
        executor="codex",
        summary=short_sum,
        session_id=result.get("session_id"),
        job_id=job.job_id,
    )


def _format_completed_result(
    meta: dict[str, Any],
    events: list[dict[str, Any]],
    cfg: dict[str, Any],
    quota: dict[str, Any] | None = None,
) -> str:
    result = meta.get("result") or {}
    ok = bool(result.get("ok"))
    lines = [
        f"Codex 执行{'成功' if ok else '失败'} | Job: `{meta.get('job_id')}` | 阶段: {meta.get('stage')} | 耗时: {result.get('duration_sec', meta.get('elapsed_sec'))}s | 模型: {meta.get('model')} ({meta.get('reasoning_effort')})",
    ]
    if result.get("session_id"):
        lines.append(f"Session ID: {result['session_id']}")
    if result.get("usage"):
        lines.append(f"Token 用量: {json.dumps(result['usage'], ensure_ascii=False)}")
    if events:
        lines.append("本段 Codex 执行动态:\n" + format_events_markdown(meta, events, include_header=False))
    if result.get("git_after", {}).get("diff_stat"):
        lines.append("Git 变更统计:\n" + result["git_after"]["diff_stat"])
    if result.get("last_message"):
        lines.append("Codex 最终回复:\n" + result["last_message"])
    if not ok:
        if result.get("error"):
            lines.append("错误: " + str(result["error"]))
        if result.get("errors"):
            lines.append("事件错误: " + "; ".join(result["errors"]))
        if result.get("stderr_tail"):
            lines.append("Stderr 尾部:\n" + result["stderr_tail"])
        if cfg["codex"].get("fallback_to_agy"):
            lines.append("提示: 已开启失败降级策略，若连续重试无效可由 AGY 直接接管修复。")
    if quota:
        lines.append(_format_quota_summary(quota))
    return "\n\n".join(lines)


def _format_running_progress(progress: dict[str, Any]) -> str:
    meta = progress.get("meta") or {}
    events = [e for e in (progress.get("events") or []) if e.get("kind") != "status"]
    header_and_events = format_events_markdown(meta, events, include_header=True)
    next_cur = progress.get("next_cursor", 0)
    jid = progress.get("job_id", "")
    lines = [header_and_events]
    if not events:
        lines.append(
            f"- **[Codex 状态]** {meta.get('current_detail') or meta.get('current_activity_label') or '后台处理中…'}"
        )
    lines.append(
        f"请直接把上述去噪后的 **[Codex 思考]** / **[Codex 改写]** / **[Codex 执行]** 要点简洁输出到 AGY 对话框（不要贴原始命令外壳），"
        f"然后调用 `codex_job_progress(job_id=\"{jid}\", since_seq={next_cur}, wait_sec=45)` 继续跟进。"
    )
    return "\n\n".join(lines)


@mcp.resource(
    APP_URI,
    name="Codex 协作台 UI",
    description="Interactive control panel for AGY + Codex CLI multi-model collaboration, live stream, and quota monitoring.",
    mime_type="text/html;profile=mcp-app",
    meta={"ui": {"prefersBorder": False}},
)
def app_html_resource() -> str:
    return _load_app_html()


@mcp.tool(
    name="open_console",
    title="Codex 协作台",
    description=(
        "打开或刷新 Antigravity 侧边栏「Codex 协作台」交互面板，展示当前协作模式、阶段路由、"
        "Codex 实时思考/执行流、实时任务看板以及 Codex/GPT 实时用量额度。"
    ),
    meta=PANE_META,
)
async def open_console(refresh_quota: bool = False, workspace_cwd: str = "") -> types.CallToolResult:
    state = await _build_full_state(
        force_refresh_quota=refresh_quota,
        workspace_cwd=workspace_cwd or None,
    )
    summary = _format_routing_summary(state["config"]) + "\n" + _format_quota_summary(state["quota"])
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=summary)],
        structured_content=state,
    )


@mcp.tool(
    name="get_collab_status",
    title="获取当前协作策略与看板状态",
    description="读取当前生效的协作模式、各阶段路由表、当前任务看板、活跃 Codex 任务进度与额度摘要。",
)
async def get_collab_status(workspace_cwd: str = "", refresh_quota: bool = False) -> types.CallToolResult:
    state = await _build_full_state(
        force_refresh_quota=refresh_quota,
        workspace_cwd=workspace_cwd or None,
    )
    active_job = state.get("active_job")
    job_line = ""
    if active_job and active_job.get("meta"):
        jm = active_job["meta"]
        job_line = (
            f"\n最近 Codex 任务: `{jm.get('job_id')}` | 状态: `{jm.get('status')}` ({jm.get('current_activity_label')})"
            f" | 已耗时 {jm.get('elapsed_sec')}s | 当前: {jm.get('current_detail')}"
        )
    text = (
        _format_routing_summary(state["config"])
        + "\n"
        + _format_quota_summary(state["quota"])
        + f"\n当前任务: {state['board'].get('task_title') or '(未设置)'} | 活动阶段: {state['board'].get('active_stage') or '无'}"
        + job_line
    )
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)],
        structured_content={
            "config": state["config"],
            "board": state["board"],
            "quota": state["quota"],
            "active_job": active_job,
        },
    )


@mcp.tool(
    name="set_collab_mode",
    title="切换协作模式或阶段路由",
    description=(
        "切换当前协作模式（solo / standard / review_only / codex_heavy / custom），"
        "或按阶段自定义执行者（agy / codex / skip）及 Codex 模型参数。保存后立即对后续轮次生效。"
    ),
)
async def set_collab_mode(
    mode: str = "",
    stage_overrides: dict[str, dict[str, Any]] | None = None,
    codex_model: str | None = None,
    reasoning_effort: str | None = None,
    sandbox: str | None = None,
    use_worktree: bool | None = None,
    show_turn_banner: bool | None = None,
) -> types.CallToolResult:
    patch: dict[str, Any] = {}
    apply_preset = False
    if mode:
        patch["mode"] = mode
        apply_preset = stage_overrides is None
    if stage_overrides:
        patch["stages"] = stage_overrides
    codex_patch: dict[str, Any] = {}
    if codex_model is not None:
        codex_patch["model"] = codex_model
    if reasoning_effort is not None:
        codex_patch["reasoning_effort"] = reasoning_effort
    if sandbox is not None:
        codex_patch["sandbox"] = sandbox
    if use_worktree is not None:
        codex_patch["use_worktree"] = use_worktree
    if codex_patch:
        patch["codex"] = codex_patch
    if show_turn_banner is not None:
        patch["ui"] = {"show_turn_banner": show_turn_banner}

    cfg = store.save_config(patch, apply_preset_stages=apply_preset)
    text = "已更新协作配置。\n" + _format_routing_summary(cfg)
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)],
        structured_content={"config": cfg, "board": store.load_board(cfg)},
    )


@mcp.tool(
    name="update_stage_status",
    title="更新阶段执行看板",
    description=(
        "更新当前任务的阶段进度（analyze / plan / implement / test / review），"
        "状态可选 pending / running / waiting_approval / done / failed / skipped，便于前台侧边栏实时查看。"
    ),
)
async def update_stage_status(
    stage: str,
    status: str,
    executor: str = "",
    summary: str = "",
    task_title: str = "",
    cwd: str = "",
    spec_path: str = "",
    report_path: str = "",
    reset_first: bool = False,
) -> types.CallToolResult:
    if reset_first:
        store.reset_board(task_title=task_title, cwd=cwd)
    board = store.update_stage(
        stage=stage,
        status=status,
        executor=executor or None,
        summary=summary if summary else None,
        task_title=task_title if task_title else None,
        cwd=cwd if cwd else None,
        spec_path=spec_path if spec_path else None,
        report_path=report_path if report_path else None,
    )
    text = f"阶段 `{stage}` 已更新为 `{status}`" + (f" ({summary})" if summary else "")
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)],
        structured_content={"board": board},
    )


@mcp.tool(
    name="get_codex_quota",
    title="查询 Codex / GPT 实时用量额度",
    description="实时查询 WSL 本地 Codex CLI 的 5 小时窗口、7 天窗口额度百分比、重置倒计时、套餐类型与近期 Token 统计。",
)
async def get_codex_quota(force_refresh: bool = True) -> types.CallToolResult:
    quota = await _get_quota_smart(force_live=force_refresh)
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=_format_quota_summary(quota))],
        structured_content=quota,
    )


@mcp.tool(
    name="codex_execute",
    title="下发任务给 Codex CLI 执行（支持后台流式进度）",
    description=(
        "将需求文档/方案（spec_path）与具体指令下发给本地 WSL Codex CLI 后台异步执行（彻底避免 MCP 3 分钟超时与管道阻塞）。"
        "默认最多同步等待 wait_sec（默认 45 秒，最大 150 秒）；若任务仍在执行，会立即返回 job_id、next_cursor 以及"
        "已产生的 [Codex · 思考] / [Codex · 执行] / [Codex · 改写] 实时动态，供 AGY 转播到对话框并通过 codex_job_progress 继续拉取。"
    ),
)
async def codex_execute(
    prompt: str,
    cwd: str,
    stage: str = "implement",
    spec_path: str = "",
    report_path: str = "",
    model: str = "",
    reasoning_effort: str = "",
    sandbox: str = "",
    use_worktree: bool | None = None,
    timeout_sec: int | None = None,
    resume_session_id: str = "",
    wait_sec: int = 45,
    async_mode: bool = False,
    force: bool = False,
) -> types.CallToolResult:
    cfg = store.load_config(workspace_cwd=cwd)
    stage_cfg = cfg["stages"].get(stage, {})
    if cfg["mode"] == "solo" and not force:
        msg = "当前处于「AGY 独立完成 (solo)」模式，已阻止调度 Codex CLI。如需本次强制使用，请切换模式或传入 force=True。"
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=msg)],
            structured_content={"ok": False, "blocked_by_mode": True, "mode": "solo"},
            is_error=True,
        )

    eff_spec = spec_path if spec_path != "__none__" else ""
    if not spec_path and spec_path != "__none__":
        eff_spec = cfg["handoff"].get("spec_path", "")
    eff_report = report_path if report_path != "__none__" else ""
    if not report_path and report_path != "__none__":
        eff_report = cfg["handoff"].get("report_path", "")

    try:
        job = await jobs.start_job(
            prompt=prompt,
            cwd=cwd,
            stage=stage,
            codex_cfg=cfg["codex"],
            spec_path=eff_spec,
            report_path=eff_report,
            model=model,
            reasoning_effort=reasoning_effort,
            sandbox=sandbox,
            use_worktree=use_worktree,
            timeout_sec=timeout_sec,
            resume_session_id=resume_session_id,
            mode="exec",
            on_event=_on_job_event,
            on_complete=_on_job_complete,
        )
    except Exception as exc:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"启动 Codex 任务失败: {exc}")],
            structured_content={"ok": False, "error": str(exc)},
            is_error=True,
        )

    store.update_stage(
        stage=stage,
        status="running",
        executor="codex",
        summary=f"已启动后台任务 {job.job_id} ({job.model})...",
        cwd=cwd,
        spec_path=eff_spec,
        report_path=eff_report,
        job_id=job.job_id,
    )

    eff_wait = 0 if async_mode else max(0, min(150, int(wait_sec)))
    progress = await jobs.wait_for_progress(
        job.job_id,
        since_seq=0,
        wait_sec=eff_wait,
        limit=50,
        wait_for_finish_only=True,
    )
    meta = progress.get("meta") or job.snapshot_meta()
    board = store.load_board(cfg)

    if progress["status"] == "running":
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=_format_running_progress(progress))],
            structured_content={
                "ok": True,
                "status": "running",
                "job_id": job.job_id,
                "next_cursor": progress["next_cursor"],
                "meta": meta,
                "events": progress["events"],
                "board": board,
                "stage_cfg": stage_cfg,
            },
            is_error=False,
        )

    quota = await _get_quota_smart(force_live=False)
    result = meta.get("result") or {"ok": False}
    text = _format_completed_result(meta, progress["events"], cfg, quota=quota)
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)],
        structured_content={
            "status": progress["status"],
            "job_id": job.job_id,
            "next_cursor": progress["next_cursor"],
            "result": result,
            "meta": meta,
            "events": progress["events"],
            "board": board,
            "quota": quota,
            "stage_cfg": stage_cfg,
        },
        is_error=not bool(result.get("ok")),
    )


@mcp.tool(
    name="codex_review",
    title="使用 Codex CLI 做独立代码审查（支持后台流式进度）",
    description="在只读沙箱中后台启动本地 Codex CLI 做独立 Code Review，返回实时思考/审查进度或最终审查结论。",
)
async def codex_review(
    cwd: str,
    focus: str = "",
    model: str = "",
    reasoning_effort: str = "",
    timeout_sec: int | None = None,
    wait_sec: int = 45,
    async_mode: bool = False,
    force: bool = False,
) -> types.CallToolResult:
    cfg = store.load_config(workspace_cwd=cwd)
    if cfg["mode"] == "solo" and not force:
        msg = "当前处于「AGY 独立完成 (solo)」模式，已阻止调度 Codex Review。如需本次强制使用，请切换模式或传入 force=True。"
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=msg)],
            structured_content={"ok": False, "blocked_by_mode": True},
            is_error=True,
        )

    try:
        job = await jobs.start_job(
            prompt=focus or "Review current changes for correctness, edge cases, security, and maintainability.",
            cwd=cwd,
            stage="review",
            codex_cfg=cfg["codex"],
            model=model,
            reasoning_effort=reasoning_effort,
            sandbox="read-only",
            use_worktree=False,
            timeout_sec=timeout_sec,
            mode="review",
            on_event=_on_job_event,
            on_complete=_on_job_complete,
        )
    except Exception as exc:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"启动 Codex Review 失败: {exc}")],
            structured_content={"ok": False, "error": str(exc)},
            is_error=True,
        )

    store.update_stage(
        stage="review",
        status="running",
        executor="codex",
        summary=f"正在运行 Codex Review ({job.job_id})...",
        cwd=cwd,
        job_id=job.job_id,
    )

    eff_wait = 0 if async_mode else max(0, min(150, int(wait_sec)))
    progress = await jobs.wait_for_progress(
        job.job_id,
        since_seq=0,
        wait_sec=eff_wait,
        limit=50,
        wait_for_finish_only=True,
    )
    meta = progress.get("meta") or job.snapshot_meta()
    board = store.load_board(cfg)

    if progress["status"] == "running":
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=_format_running_progress(progress))],
            structured_content={
                "ok": True,
                "status": "running",
                "job_id": job.job_id,
                "next_cursor": progress["next_cursor"],
                "meta": meta,
                "events": progress["events"],
                "board": board,
            },
            is_error=False,
        )

    quota = await _get_quota_smart(force_live=False)
    result = meta.get("result") or {"ok": False}
    text = _format_completed_result(meta, progress["events"], cfg, quota=quota)
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)],
        structured_content={
            "status": progress["status"],
            "job_id": job.job_id,
            "next_cursor": progress["next_cursor"],
            "result": result,
            "meta": meta,
            "events": progress["events"],
            "board": board,
            "quota": quota,
        },
        is_error=not bool(result.get("ok")),
    )


@mcp.tool(
    name="codex_job_progress",
    title="拉取 Codex 后台任务实时进度与思考/执行日志",
    description=(
        "类似 GET /jobs/{job_id}/events：按游标 since_seq 增量获取正在运行或刚结束的 Codex 任务的实时思考（[Codex · 思考]）、"
        "命令执行（[Codex · 执行]）、文件改写（[Codex · 改写]）与回复日志。支持长轮询 wait_sec（0~120秒），"
        "有新事件或任务完成时会提前返回。若省略 job_id 则自动查询最新任务。"
    ),
)
async def codex_job_progress(
    job_id: str = "",
    since_seq: int = 0,
    wait_sec: int = 35,
    limit: int = 40,
) -> types.CallToolResult:
    clamped_wait = max(0, min(120, int(wait_sec)))
    clamped_limit = max(1, min(120, int(limit)))
    progress = await jobs.wait_for_progress(
        job_id,
        since_seq=max(0, int(since_seq)),
        wait_sec=clamped_wait,
        limit=clamped_limit,
        wait_for_finish_only=False,
    )
    if not progress.get("found"):
        return types.CallToolResult(
            content=[types.TextContent(type="text", text="未找到对应的 Codex 后台任务。")],
            structured_content=progress,
            is_error=False,
        )

    meta = progress.get("meta") or {}
    cfg = store.load_config(workspace_cwd=meta.get("cwd") or None)
    board = store.load_board(cfg)

    if progress["status"] == "running":
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=_format_running_progress(progress))],
            structured_content={
                **progress,
                "board": board,
            },
            is_error=False,
        )

    quota = await _get_quota_smart(force_live=False)
    result = meta.get("result") or {"ok": False}
    text = _format_completed_result(meta, progress["events"], cfg, quota=quota)
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)],
        structured_content={
            **progress,
            "result": result,
            "board": board,
            "quota": quota,
        },
        is_error=not bool(result.get("ok")),
    )


@mcp.tool(
    name="codex_job_cancel",
    title="中止运行中的 Codex 后台任务",
    description="安全终止正在运行的 Codex 后台任务进程组并更新看板状态。若省略 job_id 则中止当前活跃任务。",
)
async def codex_job_cancel(job_id: str = "") -> types.CallToolResult:
    res = await jobs.cancel_job(job_id)
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=res.get("message") or res.get("error") or "done")],
        structured_content=res,
        is_error=not bool(res.get("ok")),
    )


# ── App-only tools (hidden from model, callable directly by the MCP App UI) ──


@mcp.tool(
    name="app_get_state",
    title="获取协作台完整状态",
    description="App-only tool returning config, presets, models, board, runs, active_job, and cached quota.",
    meta=APP_ONLY_META,
)
async def app_get_state(refresh_quota: bool = False) -> types.CallToolResult:
    state = await _build_full_state(force_refresh_quota=refresh_quota)
    return types.CallToolResult(
        content=[types.TextContent(type="text", text="ok")],
        structured_content=state,
    )


@mcp.tool(
    name="app_get_job_feed",
    title="侧边栏拉取 Codex 实时执行流",
    description="App-only lightweight endpoint polling live Codex thought/action events and board status.",
    meta=APP_ONLY_META,
)
async def app_get_job_feed(job_id: str = "", since_seq: int = 0, limit: int = 80) -> types.CallToolResult:
    progress = await jobs.wait_for_progress(
        job_id,
        since_seq=max(0, int(since_seq)),
        wait_sec=0,
        limit=max(1, min(200, int(limit))),
    )
    cfg = store.load_config()
    board = store.load_board(cfg)
    runs = store.load_runs(limit=15)
    return types.CallToolResult(
        content=[types.TextContent(type="text", text="ok")],
        structured_content={
            "progress": progress,
            "board": board,
            "runs": runs,
        },
    )


@mcp.tool(
    name="app_cancel_job",
    title="侧边栏中止 Codex 任务",
    description="App-only tool cancelling the active Codex job from the side pane.",
    meta=APP_ONLY_META,
)
async def app_cancel_job(job_id: str = "") -> types.CallToolResult:
    res = await jobs.cancel_job(job_id)
    state = await _build_full_state(force_refresh_quota=False)
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=res.get("message") or res.get("error") or "done")],
        structured_content={"cancel": res, **state},
    )


@mcp.tool(
    name="app_save_config",
    title="保存协作台配置",
    description="App-only tool persisting mode, stage routing, and Codex settings immediately.",
    meta=APP_ONLY_META,
)
async def app_save_config(
    patch: dict[str, Any],
    apply_preset_stages: bool = False,
) -> types.CallToolResult:
    store.save_config(patch, apply_preset_stages=apply_preset_stages)
    state = await _build_full_state(force_refresh_quota=False)
    return types.CallToolResult(
        content=[types.TextContent(type="text", text="saved")],
        structured_content=state,
    )


@mcp.tool(
    name="app_refresh_quota",
    title="刷新实时 Codex 额度",
    description="App-only tool forcing a live zero-token query to Codex app-server rate limits.",
    meta=APP_ONLY_META,
)
async def app_refresh_quota() -> types.CallToolResult:
    quota = await _get_quota_smart(force_live=True)
    return types.CallToolResult(
        content=[types.TextContent(type="text", text="refreshed")],
        structured_content={"quota": quota},
    )


@mcp.tool(
    name="app_reset_board",
    title="重置阶段看板",
    description="App-only tool resetting the current task stage board.",
    meta=APP_ONLY_META,
)
async def app_reset_board(task_title: str = "") -> types.CallToolResult:
    store.reset_board(task_title=task_title)
    state = await _build_full_state(force_refresh_quota=False)
    return types.CallToolResult(
        content=[types.TextContent(type="text", text="reset")],
        structured_content=state,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Codex Collab MCP Server")
    parser.add_argument("--data-dir", default=None, help="Persistent plugin data directory")
    args, _ = parser.parse_known_args()
    global store, jobs
    if args.data_dir:
        store = ConfigStore(args.data_dir)
        jobs.set_data_dir(args.data_dir)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
