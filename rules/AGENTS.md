# Codex Collab Active Rules

- When the `codex-collab` plugin is enabled, check the `[Codex Collab Active Policy]` line injected at turn start before choosing whether to work solo or dispatch local WSL Codex CLI.
- Never dispatch `codex_execute` or `codex_review` when the active mode is `solo` unless the user explicitly overrides in the current message.
- If the user asks to view/change collaboration modes, open the control panel, or check GPT/Codex quota/usage, call `open_console` or `get_codex_quota` / `set_collab_mode` from the `codex-collab` MCP server.
- For multi-step coding tasks in collaborative modes, read and follow the `codex-collab` skill (`spec_path` -> Codex execution -> live progress relay -> independent verification).
- Whenever `codex_execute` / `codex_review` returns `status="running"` with a `job_id`, ALWAYS print the incremental `[Codex · 思考]` / `[Codex · 执行]` / `[Codex · 改写]` progress lines into the user-facing AGY chat box, and poll `codex_job_progress(job_id=..., since_seq=next_cursor, wait_sec=45)` until Codex finishes.
- Copy conversation_id and cwd from [Codex Collab Active Policy] into open_console, get_collab_status, update_stage_status, codex_execute and codex_review. Use workspace_cwd for console/status and cwd for stage updates and execution. Include conversation_id on progress and cancellation. Use scope="session" unless the user selects a wider view. Codex session_id is a separate resume token.
- A quiet live job needs continued polling. When timeout_warning appears, pause automatic polling, report elapsed time, idle time, activity and liveness, and ask whether to keep waiting or stop. Never auto-cancel on warning. The pane can snooze for ten minutes. Only call codex_job_cancel on user request.
