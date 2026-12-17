# Contributing to Codex Collab

Use Linux, WSL or macOS with Bash, Git, Python 3.11+ with venv and pip, Node.js and npm. For integration checks, sign in to Codex CLI and use Antigravity with MCP Apps enabled.

## Development

From the repository root, install UI dependencies, rebuild, then link the checkout to Antigravity.

```sh
(cd ui && npm ci && node build.mjs)
./scripts/install.sh --link
```

The installer creates a virtual environment and links the plugin directory to the checkout. It backs up an existing non-link installation. Reload the plugin in Plugins Manager after Python changes. Rebuild after editing ui/src and reopen the pane. The build checks the inline script with vm.Script. Include the regenerated ui/dist/app.html in UI changes.

## Verification

```sh
python3 -m unittest -v tests/test_timeout_and_config.py
./scripts/package.sh
tar -tzf dist/codex-collab-v*.tar.gz
```

The tests use local subprocesses and isolated data. For a manual check, open two conversations in one project. Start a job in the first and verify the second stays empty until you switch to project scope. Check the global sidebar, history, snooze and cancellation. Use a disposable workspace for execution tests.

## Pull requests

Describe the behavior, reproduction steps, compatibility concerns and test results. Include screenshots for visible changes, with sensitive paths and content removed. Update both READMEs for user-facing changes. Keep handoff documents, credentials, local logs, virtual environments and node_modules out of commits.
