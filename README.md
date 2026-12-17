**English** | [简体中文](README.zh-CN.md)

<p align="center"><img src="assets/logo.svg" width="72" alt="Codex Collab"></p>
<h1 align="center">Codex Collab</h1>
<p align="center">Plan in Antigravity, run Codex CLI locally and verify the work in one conversation.</p>
<p align="center">
  <img alt="Version 0.4.1" src="https://img.shields.io/badge/version-0.4.1-477ad3">
  <img alt="MIT License" src="https://img.shields.io/badge/license-MIT-269e86">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776ab">
  <img alt="Antigravity MCP App" src="https://img.shields.io/badge/Antigravity-MCP_App-815ac8">
</p>

![Codex Collab](docs/images/hero-overview.png)

## Why Codex Collab

Use Antigravity (AGY) to define a change and review the result while Codex CLI works in your checkout. A background job keeps running between tool calls. You can inspect the command that failed, follow an edit into the editor or stop a job from the same pane.

- Route five stages independently and request approval at handoff points.
- Keep conversations separate even when they share a project. Expand the monitor and run history to a project or all workspaces on demand.
- `SessionStart` binds the pane before your first message. Browse up to 30 runs in Live Monitor. A new job automatically brings you back to live activity.
- Follow activity and quiet periods, with separate limits for silence and total runtime.
- Check available five-hour and seven-day quota windows and local token statistics.

## Architecture and handoff

![Local MCP server, job manager and handoff flow](docs/images/architecture.svg)

At the start of a turn, the hook registers the conversation and injects the effective policy. AGY writes the plan to `.collab/spec.md`, waits at configured approval gates, then dispatches the job. Codex produces events and writes `.collab/exec_report.md` for independent verification. Concurrent tasks in the same checkout should use separate handoff paths or worktrees. Conversation filters separate boards and logs while files remain shared.

## Visual walkthrough

| Live monitor | Event details |
| --- | --- |
| ![Filter activity by event type](docs/images/live-monitor.png) | ![Inspect a command or file edit](docs/images/detail-drawer.png) |
| **Routing and timeouts** | **Quota and history** |
| ![Configure stages and limits](docs/images/config-panel.png) | ![Review usage and reopen runs](docs/images/quota-history.png) |

## Installation

Use Linux, WSL or macOS with Bash, Git, Python 3.11+ with venv and pip, Antigravity with MCP Apps, and an authenticated Codex CLI on the plugin host. Check `codex --version` and run `codex login` if needed. The bundled UI requires no local Node.js build.

### From Git

```bash
git clone https://github.com/libuliduobuqiuqiu/codex-collab.git
cd codex-collab
./scripts/install.sh
```

### From a prebuilt archive

Download the matching tarball from [Releases](https://github.com/libuliduobuqiuqiu/codex-collab/releases) when available, or use a locally built archive.

```bash
tar -xzf codex-collab-v0.4.1.tar.gz
cd codex-collab-v0.4.1
./scripts/install.sh
```

### Development link and activation

For a development checkout, run `./scripts/install.sh --link`. The installer creates a Python environment and installs dependencies. By default the plugin lives at `~/.gemini/config/plugins/codex-collab`. Use `--target <directory>` to select another installation directory.

In Antigravity, refresh Plugins Manager, enable or reload **Codex 协作台**, and ask AGY to “Open Codex Collab and show the current policy.” The conversation pane starts with the current session. The global sidebar opens on **全部** (all projects). Use the scope buttons and session picker to change views. A fresh conversation starts with an empty monitor.

### Portable migration

Run `./scripts/package.sh` and transfer `dist/codex-collab-v0.4.1.tar.gz`. Follow the archive steps on the destination and authenticate Codex there. The archive includes the UI and documentation. Plugin data, virtual environments and handoff files stay local. To migrate settings, review and copy only `config.json` from the host-assigned `${PLUGIN_DATA}` directory and update any machine-specific paths.

## Usage

1. In **协作配置** (Collaboration Config), choose `standard` for AGY planning, Codex implementation and AGY testing. Choose `solo` for AGY alone, `review_only` for a Codex review, or `codex_heavy` for Codex planning and implementation.
2. For custom routing, assign `agy`, `codex` or `skip` to analyze, plan, implement, test and review. Check **确认** to pause after a stage. Try “Plan a fix for the failing test and wait for my approval before editing.”
3. AGY relays incremental progress in chat using the job ID and event cursor. Open **实时监控** to inspect events, click a file chip to open it, or press Esc to close details. Use **额度与历史** to reopen recent jobs. Quota is account-wide.
4. In **超时与防误杀策略**, set limits in minutes. Each stdout or stderr line resets the idle timer. Total runtime keeps accumulating. By default a threshold raises a warning and leaves the process running. **继续等待 (+10m)** resets idle time and defers checks for ten minutes. **停止任务** cancels the job. With `terminate`, a threshold sends SIGTERM to the group, escalating to SIGKILL after three seconds if needed.

## Configuration

The pane saves global settings in `${PLUGIN_DATA}/config.json`. A trusted workspace can override individual fields in `.agents/codex-collab.json`. Explicit job arguments take precedence. New limits apply to subsequent jobs.

| Field | Default and behavior |
| --- | --- |
| `mode`, `stages.<id>` | `standard`, per-stage `executor` and `pause_after` |
| `codex.model`, `codex.reasoning_effort` | Empty values inherit CLI defaults |
| `codex.sandbox`, `codex.use_worktree` | `workspace-write`, `false`. Reviews use `read-only` |
| `codex.idle_timeout_sec` | 600 seconds, range 60–7200 or 0 for unlimited |
| `codex.timeout_sec` | 1800 seconds, range 120–14400 or 0 for unlimited |
| `codex.on_timeout` | `warn` or opt in to `terminate` |
| `codex.max_retries`, `codex.fallback_to_agy` | 2 and `true`, used by AGY during verification |
| `codex.codex_bin` | Empty for automatic discovery |
| `handoff.spec_path`, `handoff.report_path` | `.collab/spec.md` and `.collab/exec_report.md` |
| `ui.show_turn_banner` | `true` displays the routing summary |

Example workspace override with a 15-minute idle warning and no total limit

```json
{
  "mode": "custom",
  "stages": {
    "plan": {"executor": "agy", "pause_after": true},
    "implement": {"executor": "codex", "pause_after": false}
  },
  "codex": {"idle_timeout_sec": 900, "timeout_sec": 0, "on_timeout": "warn"}
}
```

## MCP tools

Pass the injected `conversation_id` and working directory (`cwd` for execution and stage updates, `workspace_cwd` for queries). Implicit job lookup uses `session`, `project` or `all`. An explicit `job_id` targets that job directly.

| Tools | Purpose |
| --- | --- |
| `open_console`, `get_collab_status` | Open the app or read policy, board and job status |
| `set_collab_mode`, `update_stage_status` | Save routing and timeout policy or update a conversation board |
| `codex_execute`, `codex_review` | Start implementation or a read-only review |
| `codex_job_progress`, `codex_job_cancel` | Poll with `since_seq=next_cursor` or stop a requested job |
| `get_codex_quota` | Query quota and usage |
| `app_get_state`, `app_get_job_feed` | App-only state and incremental events |
| `app_save_config`, `app_reset_board`, `app_refresh_quota` | App-only settings, board reset and quota refresh |
| `app_snooze_timeout`, `app_cancel_job` | App-only warning controls |

## Troubleshooting

- **Missing runs?** Check the selected session and project path. Untagged legacy runs appear in project or global history. An explicit job ID can reopen a retained log.
- **No quota or CLI?** Check authentication and the plugin process PATH, or set `codex.codex_bin` to the executable. Quota availability depends on local CLI data.
- **Still seeing a ten-minute total limit?** Existing `timeout_sec` values are retained. Check both global and workspace settings. Quiet output alone does not establish that a process is stuck.

See [Contributing](CONTRIBUTING.md) and the [Changelog](CHANGELOG.md). Released under the [MIT License](LICENSE).
