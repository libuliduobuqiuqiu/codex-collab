# Codex Collab Active Rules

- When the `codex-collab` plugin is enabled, check the `[Codex Collab Active Policy]` line injected at turn start before choosing whether to work solo or dispatch local WSL Codex CLI.
- Never dispatch `codex_execute` or `codex_review` when the active mode is `solo` unless the user explicitly overrides in the current message.
- If the user asks to view/change collaboration modes, open the control panel, or check GPT/Codex quota/usage, call `open_console` or `get_codex_quota` / `set_collab_mode` from the `codex-collab` MCP server.
- For multi-step coding tasks in collaborative modes, read and follow the `codex-collab` skill (`spec_path` -> Codex execution -> live progress relay -> independent verification).
- Whenever `codex_execute` / `codex_review` returns `status="running"` with a `job_id`, ALWAYS print the incremental `[Codex · 思考]` / `[Codex · 执行]` / `[Codex · 改写]` progress lines into the user-facing AGY chat box, and poll `codex_job_progress(job_id=..., since_seq=next_cursor, wait_sec=45)` until Codex finishes.
