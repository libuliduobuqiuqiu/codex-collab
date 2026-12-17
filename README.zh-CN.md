[English](README.md) | **简体中文**

<p align="center"><img src="assets/logo.svg" width="72" alt="Codex Collab"></p>
<h1 align="center">Codex Collab</h1>
<p align="center">在 Antigravity 中规划任务，调用本地 Codex CLI 实现，在同一会话中验收。</p>
<p align="center">
  <img alt="Version 0.4.1" src="https://img.shields.io/badge/version-0.4.1-477ad3">
  <img alt="MIT License" src="https://img.shields.io/badge/license-MIT-269e86">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776ab">
  <img alt="Antigravity MCP App" src="https://img.shields.io/badge/Antigravity-MCP_App-815ac8">
</p>

![Codex Collab](docs/images/hero-overview.png)

## 为什么使用 Codex 协作台

由 Antigravity（AGY）明确需求并验收，让 Codex CLI 在本地工作区执行。两次工具调用之间，后台任务会继续运行。你可以在侧栏查看失败的命令、打开改动的文件，或随时停止任务。

- 五个阶段分别指定执行者，并在交接点要求人工确认。
- 同一项目里的多个会话各有看板。监控和历史可按需切换到本项目或全部工作区。
- `SessionStart` 在首条消息前登记会话。实时监控的归档栏可切换当前范围内最近 30 次执行，新任务启动时自动切回实时进度。
- 查看任务活动与静默时长，分别设置无活动超时和总时长上限。
- 查看可用的 5 小时、7 天额度窗口与本地 Token 统计。

## 架构与交接

![本地 MCP 服务、任务管理和交接流程](docs/images/architecture.svg)

每轮开始时，Hook 登记会话并注入生效策略。AGY 把方案写入 `.collab/spec.md`，在指定阶段等待确认后下发任务。Codex 持续报告事件，并将执行结果写入 `.collab/exec_report.md` 供独立验收。同一工作区并行开发时，建议为任务分别指定交接路径或使用独立工作树。会话隔离覆盖看板和日志，工作区文件仍然共享。

## 界面导览

| 实时监控 | 事件详情 |
| --- | --- |
| ![按类型筛选活动](docs/images/live-monitor.png) | ![检查命令或文件改写](docs/images/detail-drawer.png) |
| **路由与超时** | **额度与历史** |
| ![配置阶段与时限](docs/images/config-panel.png) | ![查看用量并回放任务](docs/images/quota-history.png) |

## 安装

支持 Linux、WSL 和 macOS。请准备 Bash、Git、带 venv 和 pip 的 Python 3.11+、支持 MCP Apps 的 Antigravity，并在插件运行环境中登录 Codex CLI。使用 `codex --version` 检查安装，必要时运行 `codex login`。插件已附带前端产物，无需本机构建 Node.js 项目。

### 从 Git 安装

```bash
git clone https://github.com/libuliduobuqiuqiu/codex-collab.git
cd codex-collab
./scripts/install.sh
```

### 从预构建压缩包安装

可从 [Releases](https://github.com/libuliduobuqiuqiu/codex-collab/releases) 下载已发布的对应版本，或使用本地生成的压缩包。

```bash
tar -xzf codex-collab-v0.4.1.tar.gz
cd codex-collab-v0.4.1
./scripts/install.sh
```

### 开发软链接与启用

开发时运行 `./scripts/install.sh --link`。安装脚本会创建 Python 虚拟环境并安装依赖。默认目录为 `~/.gemini/config/plugins/codex-collab`，可用 `--target <目录>` 自定义。

在 Antigravity 的 Plugins Manager 中刷新，启用或重载 **Codex 协作台**，然后对 AGY 说「打开 Codex 协作台，显示当前策略」。会话侧栏默认显示本会话，全局侧栏默认显示**全部**。使用范围按钮和会话选择器切换视图。新会话的监控页初始为空。

### 跨机器迁移

运行 `./scripts/package.sh`，将 `dist/codex-collab-v0.4.1.tar.gz` 复制到目标机器。按上面的压缩包安装步骤操作，并在目标机器登录 Codex。发布包包含界面和文档，插件数据、虚拟环境和交接文件保留在本地。如需迁移设置，请检查并单独复制宿主分配的 `${PLUGIN_DATA}` 目录下的 `config.json`，更新机器相关路径。

## 使用指南

1. 在**协作配置**中选择 `standard`，由 AGY 规划、Codex 实现、AGY 测试。希望 AGY 独立执行时选择 `solo`，只需 Codex 审查时选择 `review_only`，希望 Codex 同时负责规划与实现时选择 `codex_heavy`。
2. 自定义路由时，为需求理解、方案拆分、编码实现、独立测试和交叉审查分别指定 `agy`、`codex` 或 `skip`。勾选**确认**后，该阶段结束时会暂停。可以试试「为失败的测试制定修复计划，等我确认后再改代码」。
3. AGY 用任务 ID 和事件游标在聊天区增量播报进展。在**实时监控**中查看事件，点击文件标签打开文件，按 Esc 关闭详情。通过**额度与历史**回看近期任务。额度按账号统计。
4. 在**超时与防误杀策略**中按分钟设置时限。标准输出或错误输出每产生一行，静默计时便会重置，总耗时继续累计。默认达到阈值时只告警，进程继续运行。**继续等待 (+10m)** 重置静默计时并将检查推迟十分钟。**停止任务**会取消任务。选择 `terminate` 后，超时会向进程组发送 SIGTERM，三秒后仍未退出时发送 SIGKILL。

## 配置参考

侧栏设置全局保存到 `${PLUGIN_DATA}/config.json`。可信工作区可用 `.agents/codex-collab.json` 覆盖单个字段。显式任务参数优先。超时设置变更从后续任务开始生效。

| 字段 | 默认值与用途 |
| --- | --- |
| `mode`、`stages.<id>` | `standard`，各阶段使用 `executor` 和 `pause_after` |
| `codex.model`、`codex.reasoning_effort` | 留空时继承 CLI 默认配置 |
| `codex.sandbox`、`codex.use_worktree` | `workspace-write`、`false`。审查使用 `read-only` |
| `codex.idle_timeout_sec` | 默认 600 秒，范围 60–7200，0 表示不限 |
| `codex.timeout_sec` | 默认 1800 秒，范围 120–14400，0 表示不限 |
| `codex.on_timeout` | 默认 `warn`，可选 `terminate` |
| `codex.max_retries`、`codex.fallback_to_agy` | 2 和 `true`，供 AGY 验收时使用 |
| `codex.codex_bin` | 留空时自动查找 |
| `handoff.spec_path`、`handoff.report_path` | `.collab/spec.md` 和 `.collab/exec_report.md` |
| `ui.show_turn_banner` | `true` 显示每轮路由摘要 |

下面的工作区配置在静默 15 分钟后告警，不限制总时长。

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

## MCP 工具

传入策略注入的 `conversation_id` 和工作目录（执行与阶段更新使用 `cwd`，查询使用 `workspace_cwd`）。省略任务 ID 时按 `session`、`project` 或 `all` 查询。显式传入 `job_id` 时直接定位该任务。

| 工具 | 功能 |
| --- | --- |
| `open_console`、`get_collab_status` | 打开面板或查看策略、看板与任务状态 |
| `set_collab_mode`、`update_stage_status` | 保存路由及超时策略，或更新会话看板 |
| `codex_execute`、`codex_review` | 启动实现或只读审查 |
| `codex_job_progress`、`codex_job_cancel` | 使用 `since_seq=next_cursor` 轮询，或按要求中止任务 |
| `get_codex_quota` | 查询额度与用量 |
| `app_get_state`、`app_get_job_feed` | 面板专用，获取状态与增量事件 |
| `app_save_config`、`app_reset_board`、`app_refresh_quota` | 面板专用，保存设置、重置看板与刷新额度 |
| `app_snooze_timeout`、`app_cancel_job` | 面板专用，延长等待或停止任务 |

## 常见问题

- **找不到历史任务？** 检查所选会话和项目路径。没有会话标识的旧记录可在项目或全局历史中查看。日志尚在时也可通过明确的任务 ID 回看。
- **查不到额度或 CLI？** 检查登录状态和插件进程的 PATH，或用 `codex.codex_bin` 指定可执行文件。额度显示取决于本地 CLI 数据是否可用。
- **总上限仍是十分钟？** 升级时会保留已有 `timeout_sec`。请同时检查全局与工作区设置。仅凭输出静默无法判断进程已经卡死。

参阅[贡献指南](CONTRIBUTING.md)和[更新日志](CHANGELOG.md)。本项目采用 [MIT 许可证](LICENSE)。
