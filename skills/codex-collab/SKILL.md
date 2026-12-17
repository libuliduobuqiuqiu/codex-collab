---
name: codex-collab
description: Orchestrate multi-model collaborative development between Antigravity (AGY) and local WSL Codex CLI with structured spec/report handoff, customizable per-stage routing, live side-pane status board, and real-time Codex quota monitoring.
---

# Codex Collab — 多模型协作开发编排规范

当用户在开发任务中启用了协作模式（非 `solo`），或明确要求使用 Codex CLI / 查看 GPT 额度 / 打开协作台时，按本技能执行。

## 1. 遵循前台生效的路由策略

每轮对话开始时，`PreInvocation` Hook 会注入 `[Codex Collab Active Policy]`，其中包含用户在侧边栏「Codex 协作台」保存的最新模式、阶段路由与暂停闸门。你也可以随时调用 `get_collab_status` 或 `open_console` 读取并刷新侧边栏。

- **当模式为 `solo`（AGY 独立完成）**：全程由 AGY 自行完成，**禁止**调用 `codex_execute` / `codex_review`，除非用户在本轮对话中明确要求临时覆盖。
- **当模式为协作模式（`standard` / `review_only` / `codex_heavy` / `custom`）**：严格按 5 个阶段（`analyze` → `plan` → `implement` → `test` → `review`）各自指定的执行者推进，跳过标为 `skip` 的阶段。
- **简单纯问答 / 闲聊**：无需走完整的 5 阶段流程，也无需无故启动 Codex。

从策略逐字传递 `conversation_id` 给 `open_console`、`get_collab_status`、`update_stage_status`、`codex_execute`、`codex_review`、进度和取消工具。前两者及进度和取消工具用 `workspace_cwd` 传入策略的 `cwd`，阶段更新和执行工具用 `cwd`。默认按会话查询，用户明确指定时才扩大范围。Codex 的 `session_id` 仅用于恢复执行。

## 2. 标准交接流程（Handoff Contract）

对于需要修改代码的开发任务，按以下闭环执行：

1. **初始化看板**
   - 调用 `update_stage_status(conversation_id=..., stage="analyze", status="running", executor=..., task_title=..., cwd=..., reset_first=True)`。
   - 如用户尚未打开侧边栏，可在关键阶段调用 `open_console(conversation_id=..., workspace_cwd=...)` 让侧边栏实时展示当前进度。

2. **阶段 1 & 2：需求理解（`analyze`）与方案拆分（`plan`）**
   - 摸清目标代码库上下文，并将结构化方案写入配置的 `spec_path`（默认 `.collab/spec.md`），内容至少包含：
     1. 任务目标与背景
     2. 明确改动范围（目标文件/模块）与**禁止修改区域**
     3. 接口/数据结构与边界约束
     4. **可机检的验收标准与测试命令**（例如 `pytest ...` / `npm test`）
   - 更新看板 `plan` 状态。
   - **尊重暂停确认闸门**：如果路由中 `plan` 的 `pause_after=true`，先将 `plan` 标记为 `waiting_approval`，把方案要点与文件链接发给用户，**等待用户确认后再下发给 Codex**！

3. **阶段 3：编码实现（`implement`）与实时进度转播**
   - 若执行者为 `codex`：调用 `codex_execute(conversation_id=..., prompt=..., cwd=..., stage="implement", spec_path=..., report_path=..., wait_sec=45)`。
     - 不要把整份代码粘贴到 `prompt` 里，直接让 Codex 阅读 `spec_path` 并在工作区内实现与自测，同时产出 `report_path`（默认 `.collab/exec_report.md`）。
     - **后台异步与防超时机制**：`codex_execute` 会在后台独立子进程中运行并逐行解析 `codex exec --json` 的实时事件（写入 `events.jsonl`），彻底避免 MCP 3 分钟超时与管道阻塞。
     - **AGY 会话框自动播报规范（去噪极简）**：
       - 若 `codex_execute` 返回 `status="running"`（附带 `job_id` 与 `next_cursor`），AGY **自动**把本段去噪后的关键里程碑简洁输出到 AGY 对话框（无需用户去点侧边栏刷新或同步）：
         - `**[Codex 思考]**`：Codex 的推理与阶段思路
         - `**[Codex 改写]**`：修改/新增的相对文件路径
         - `**[Codex 执行]**`：去壳后的单行核心命令与 ✅/❌ 状态（不贴原始 `/usr/bin/zsh -lc` 和长日志）
       - 播报完毕后，立即调用 `codex_job_progress(job_id=..., since_seq=next_cursor, wait_sec=45)` 拉取下一批增量事件（不要用 shell `ps`/`sleep` 轮询），循环直至 `status` 离开 `running`。
       - 进程存活且无告警时，即使静默也继续轮询。出现 `timeout_warning` 时暂停自动轮询，汇报总耗时、静默时长、当前活动和进程状态，请用户选择继续等待（侧栏可延长 10 分钟）或停止。禁止因告警自动取消。
       - 若用户要求中止后台任务，调用 `codex_job_cancel(job_id=...)`。
   - 若执行者为 `agy`：由 AGY 直接实现并更新看板状态。

4. **阶段 4：独立测试验收（`test`）**
   - 当执行者为 `agy` 时，AGY 扮演独立 QA：
     - 检查 `git diff` 与 `report_path`，核对是否存在越界修改或遗漏；
     - 亲自运行验证/测试命令，检查边界条件；
     - **验收不通过时**：汇总明确的缺陷清单与复现步骤：
       - 若未超过 `max_retries` 且当前模式允许 Codex 修复，可将缺陷清单追加到方案或通过 `resume_session_id` 打回 `codex_execute` 修复；
       - 若超过 `max_retries` 且 `fallback_to_agy=true`，由 AGY 直接接管修复并如实向用户汇报。

5. **阶段 5：交叉代码审查（`review`）**
   - 若配置为 `codex`，调用 `codex_review(conversation_id=..., cwd=..., focus=...)` 在只读沙箱中执行独立 Review，并汇总高/中/低风险建议。

## 3. 实时额度与透明汇报

- 当用户询问 GPT / Codex 用量或额度时，调用 `get_codex_quota(force_refresh=True)` 或 `open_console(refresh_quota=True)` 展示 5 小时窗口、7 天窗口剩余百分比、重置倒计时、套餐类型及本地 Token 统计。
- 在每个协作任务结束时，简明汇报：**哪些阶段由 AGY 完成、哪些阶段由 Codex 完成、验证结果如何、以及本轮消耗后的最新 Codex 剩余额度**。
