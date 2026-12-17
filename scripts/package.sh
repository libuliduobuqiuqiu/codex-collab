#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

VERSION="$(python3 -c "import json; print(json.load(open('${REPO_ROOT}/plugin.json'))['version'])")"
OUT_DIR="${REPO_ROOT}/dist"
PKG_NAME="codex-collab-v${VERSION}"
mkdir -p "${OUT_DIR}"
STAGE_DIR="$(mktemp -d "${OUT_DIR}/.stage.XXXXXXXX")"
trap 'rm -rf "${STAGE_DIR}"' EXIT

if [ -d "${REPO_ROOT}/ui/node_modules" ] && command -v node >/dev/null 2>&1; then
  echo "[package] 重新构建并校验 ui/dist/app.html ..."
  (cd "${REPO_ROOT}/ui" && node build.mjs)
elif [ ! -f "${REPO_ROOT}/ui/dist/app.html" ]; then
  echo "[错误] 缺少 ui/dist/app.html，请先在 ui/ 目录执行 npm install && node build.mjs" >&2
  exit 1
fi

mkdir -p "${OUT_DIR}" "${STAGE_DIR}/${PKG_NAME}"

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
  -cf - . | tar -C "${STAGE_DIR}/${PKG_NAME}" -xf -

chmod +x \
  "${STAGE_DIR}/${PKG_NAME}/bin/run-server" \
  "${STAGE_DIR}/${PKG_NAME}/hooks/pre_invocation.py" \
  "${STAGE_DIR}/${PKG_NAME}/scripts/install.sh" \
  "${STAGE_DIR}/${PKG_NAME}/scripts/package.sh"

TARBALL="${OUT_DIR}/${PKG_NAME}.tar.gz"
tar -C "${STAGE_DIR}" -czf "${TARBALL}" "${PKG_NAME}"
echo "[package] 已生成可迁移发布包: ${TARBALL} ($(du -h "${TARBALL}" | cut -f1))"

if command -v zip >/dev/null 2>&1; then
  ZIPBALL="${OUT_DIR}/${PKG_NAME}.zip"
  rm -f "${ZIPBALL}"
  (cd "${STAGE_DIR}" && zip -qr "${ZIPBALL}" "${PKG_NAME}")
  echo "[package] 已生成 Zip 发布包:   ${ZIPBALL} ($(du -h "${ZIPBALL}" | cut -f1))"
fi
