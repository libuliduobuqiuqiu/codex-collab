#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

TARGET_BASE="${AGY_PLUGINS_DIR:-${HOME}/.gemini/config/plugins}"
TARGET_DIR="${TARGET_BASE}/codex-collab"
LINK_MODE=0
BUILD_UI=0
REINSTALL_VENV=0

usage() {
  cat <<EOF
用法: ./scripts/install.sh [选项]

将 codex-collab 插件安装或更新到 Antigravity 插件目录（默认: ~/.gemini/config/plugins/codex-collab）。

选项:
  --link            使用软链接指向当前仓库（仅用于本机二次开发实时生效）
  --build-ui        安装前强制重新构建 ui/dist/app.html（需要 Node.js）
  --reinstall-venv  强制重新执行 pip 安装/升级依赖
  --target <dir>    指定自定义安装目标目录
  -h, --help        显示帮助
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --link) LINK_MODE=1; shift ;;
    --build-ui) BUILD_UI=1; shift ;;
    --reinstall-venv) REINSTALL_VENV=1; shift ;;
    --target) TARGET_DIR="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "未知参数: $1" >&2; usage; exit 1 ;;
  esac
done

ensure_ui_built() {
  local root="$1"
  if [ "$BUILD_UI" -eq 1 ] || [ ! -f "${root}/ui/dist/app.html" ]; then
    if ! command -v node >/dev/null 2>&1; then
      echo "[错误] 缺少 ui/dist/app.html 且本机未安装 node，无法构建前端。" >&2
      exit 1
    fi
    echo "[codex-collab] 构建侧边栏 UI..."
    if [ ! -d "${root}/ui/node_modules" ]; then
      (cd "${root}/ui" && npm ci --silent || npm install --silent)
    fi
    (cd "${root}/ui" && node build.mjs)
  fi
}

ensure_venv() {
  local root="$1"
  if ! command -v python3 >/dev/null 2>&1; then
    echo "[错误] 未找到 python3，请先安装 Python 3.11+。" >&2
    exit 1
  fi
  if [ ! -x "${root}/.venv/bin/python" ]; then
    echo "[codex-collab] 创建 Python 虚拟环境 ${root}/.venv ..."
    python3 -m venv "${root}/.venv"
  fi
  if [ "$REINSTALL_VENV" -eq 0 ] && "${root}/.venv/bin/python" -c "import mcp" >/dev/null 2>&1; then
    echo "[codex-collab] 检测到已有可用的 Python 依赖环境，跳过 pip 下载（如需重装请加 --reinstall-venv）"
    return 0
  fi
  echo "[codex-collab] 安装 Python 依赖（若网络较慢可设置 PIP_INDEX_URL 使用国内镜像）..."
  "${root}/.venv/bin/pip" install --disable-pip-version-check --timeout 30 -r "${root}/requirements.txt"
}

mkdir -p "$(dirname "${TARGET_DIR}")"

if [ "$LINK_MODE" -eq 1 ]; then
  ensure_ui_built "${REPO_ROOT}"
  ensure_venv "${REPO_ROOT}"
  chmod +x "${REPO_ROOT}/bin/run-server" "${REPO_ROOT}/hooks/pre_invocation.py"
  if [ -e "${TARGET_DIR}" ] || [ -L "${TARGET_DIR}" ]; then
    if [ -L "${TARGET_DIR}" ]; then
      rm -f "${TARGET_DIR}"
    else
      BACKUP="${TARGET_DIR}.bak.$(date +%Y%m%d%H%M%S)"
      echo "[codex-collab] 备份已有目录到 ${BACKUP}"
      mv "${TARGET_DIR}" "${BACKUP}"
    fi
  fi
  ln -s "${REPO_ROOT}" "${TARGET_DIR}"
  echo "[codex-collab] 已以软链接开发模式挂载:"
  echo "  ${TARGET_DIR} -> ${REPO_ROOT}"
else
  ensure_ui_built "${REPO_ROOT}"
  echo "[codex-collab] 正在安装到 ${TARGET_DIR} ..."
  mkdir -p "${TARGET_DIR}"
  tar -C "${REPO_ROOT}" \
    --exclude='.git' \
    --exclude='.collab' \
    --exclude='.pytest_cache' \
    --exclude='.aws' \
    --exclude='.codex' \
    --exclude='.agents' \
    --exclude='.venv' \
    --exclude='ui/node_modules' \
    --exclude='./dist' \
    --exclude='__pycache__' \
    --exclude='*.pyc' \
    --exclude='*.tar.gz' \
    --exclude='*.zip' \
    -cf - . | tar -C "${TARGET_DIR}" -xf -
  chmod +x "${TARGET_DIR}/bin/run-server" "${TARGET_DIR}/hooks/pre_invocation.py"
  ensure_venv "${TARGET_DIR}"
  echo "[codex-collab] 安装完成: ${TARGET_DIR}"
fi

echo ""
echo "下一步："
echo "1. 确认本机已安装并登录 Codex CLI（codex --version）"
echo "2. 在 Antigravity 的 Plugins Manager 中启用/重载「Codex 协作台」即可使用"
