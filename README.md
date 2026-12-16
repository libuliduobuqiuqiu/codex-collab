# Codex 协作台（`codex-collab`）

专为 **Antigravity (AGY)** 打造的多模型协作插件，将本地 **Codex CLI** 深度集成到 AGY 工作流中：
- **后台异步任务引擎**：彻底告别 MCP 3 分钟同步超时与管道阻塞，支持按游标增量拉取（`codex_job_progress`）与随时中止（`codex_job_cancel`）；
- **对话框自动去噪播报**：AGY 自动把 Codex 的思考、改写与执行里程碑简洁同步到对话框；
- **3-Tab 极简侧边栏（实时监控 / 协作配置 / 额度与历史）**：
  - 无框垂直连接时间轴 + 彩色执行类型选项卡（紫·思考 / 琥珀·改写 / 翠绿·执行 / 天蓝·总结）；
  - 右侧 90% 比例滑出详情抽屉（点击左侧留白或按 `Esc` 丝滑关闭，零抖动）+ 完整 Markdown / 代码语法高亮渲染；
  - 点击改写的文件标签直接调用 Antigravity 原生编辑器打开文件；
  - 实时 5 小时 / 7 天 Codex 额度监控与本地 Token 统计。

---

## 目录结构

```text
codex-collab/
├── plugin.json                 # Antigravity 插件元信息与版本号
├── mcp_config.json             # MCP Server 启动声明（使用 ${PLUGIN_ROOT} / ${PLUGIN_DATA}）
├── hooks.json                  # PreInvocation 策略注入声明
├── requirements.txt            # Python 后端依赖（mcp>=2.0.0）
├── bin/run-server              # 跨平台自举启动器（缺少 .venv 时自动初始化）
├── hooks/pre_invocation.py     # 每轮自动注入当前协作路由策略
├── server/
│   ├── server.py               # MCP Server + 实时进度/取消/侧边栏工具
│   ├── codex_bridge.py         # Codex CLI 桥接、额度探测与后台流式任务管理器
│   └── config_store.py         # 协作配置、看板状态与运行历史持久化
├── ui/
│   ├── src/template.html       # 侧边栏样式与双层 GPU 抽屉骨架
│   ├── src/app.ts              # 3-Tab 交互、静默轮询与 Markdown/代码渲染器
│   ├── build.mjs               # esbuild 单文件内联打包 + 语法校验
│   └── dist/app.html           # 预构建单文件产物（新机器无需 Node 即可直接运行）
├── rules/AGENTS.md             # 协作规则约束
├── skills/codex-collab/SKILL.md# 多模型交接与实时播报规范
└── scripts/
    ├── install.sh              # 一键安装 / 软链接开发挂载脚本
    └── package.sh              # 一键打包可迁移发布包（.tar.gz / .zip）
```

---

## 一、如何打包迁移到其他电脑 / 新 Antigravity

### 1. 在当前机器打包
```bash
./scripts/package.sh
```
会在 `dist/` 下生成干净的可迁移压缩包（不含 `.venv`、`node_modules`、`.git` 与任何个人历史数据，仅约 **200 KB**）：
- `dist/codex-collab-v<version>.tar.gz`（如已安装 `zip`，同时生成 `.zip`）

### 2. 在新电脑 / 新 Antigravity 中导入并启用
**前置条件**：新机器（Linux / WSL / macOS）已安装 `python3`（>=3.11）以及 `codex` CLI 并完成登录。

**方式 A：使用打包好的压缩包导入（推荐，无需 Node.js）**
```bash
tar -xzf codex-collab-v*.tar.gz
cd codex-collab-v*
./scripts/install.sh
```

**方式 B：直接从你的 Git 仓库克隆并安装**
```bash
git clone <你的仓库地址> codex-collab
cd codex-collab
./scripts/install.sh
```

> **原理说明**：Antigravity 会自动扫描 `~/.gemini/config/plugins/<插件名>/plugin.json`。`install.sh` 会将插件安装到 `~/.gemini/config/plugins/codex-collab` 并自动创建独立 `.venv` 安装 `mcp` 依赖。安装完成后打开 Antigravity（或到 **Plugins Manager** 中刷新/启用「Codex 协作台」）即可直接使用；所有用户配置、额度缓存与任务日志均自动隔离存放在 Antigravity 分配的 `${PLUGIN_DATA}` 中，与插件源码完全解耦。

---

## 二、本机开发迭代与 Git 版本维护

如果你想在 `/data/MyRepo/codex-collab` 里持续迭代这个插件，推荐用**软链接开发模式**让 Antigravity 直接加载仓库代码：

```bash
./scripts/install.sh --link
```

之后的日常开发与发版流程：
1. **修改前端 UI**：编辑 `ui/src/template.html` 或 `ui/src/app.ts` 后执行：
   ```bash
   cd ui && npm install && node build.mjs
   ```
   关掉再重新打开侧边栏即可立刻看到新版 UI（无需重启插件进程）。
2. **修改后端 Python**：编辑 `server/*.py` 后，在 Antigravity 的 **Plugins Manager** 中把 `Codex 协作台` 禁用再启用（或重启该 MCP Server）即可生效。
3. **提交版本并推送到个人远程仓库**：
   ```bash
   # 首次配置你的 Git 身份与远程仓库（只需做一次）
   git config user.name "你的名字"
   git config user.email "你的邮箱"
   git remote add origin <你的远程 Git 仓库地址>
   git push -u origin main

   # 后续迭代
   git add -A
   git commit -m "feat: 你的改动说明"
   git push
   ```
