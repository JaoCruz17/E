#!/usr/bin/env bash
# Start one native Codex agent with restrictive defaults. AGPL-3.0-or-later.
set -euo pipefail
cd "$(dirname "$0")/.."
# Sandbox-local runtime locations, if installed here; otherwise use your PATH.
for p in /home/user/runtime-node/node_modules/.bin /home/user/agent-runtime/node_modules/.bin; do
  if [ -d "$p" ]; then export PATH="$p:$PATH"; fi
done
export VO_STATUS_DIR="${VO_STATUS_DIR:-$PWD/vo-data}"
export VO_CODEX_ENABLED=true
export VO_CODEX_BIN="${VO_CODEX_BIN:-$(command -v codex || true)}"
if [ -z "$VO_CODEX_BIN" ]; then echo 'Instale primeiro o Codex CLI: npm install -g @openai/codex' >&2; exit 1; fi
# Credentials outside project/source archives. In this conversation .local is ephemeral.
export VO_CODEX_HOME="${VO_CODEX_HOME:-$HOME/.local/share/vo-codex}"
export CODEX_HOME="$VO_CODEX_HOME"
export VO_CODEX_WORKSPACE_ROOT="${VO_CODEX_WORKSPACE_ROOT:-$VO_STATUS_DIR/codex-workspaces}"
export VO_CODEX_MAIN_WORKSPACE="${VO_CODEX_MAIN_WORKSPACE:-$VO_CODEX_WORKSPACE_ROOT/main}"
export VO_CODEX_SANDBOX="${VO_CODEX_SANDBOX:-read-only}"
export VO_CODEX_APPROVAL_POLICY="${VO_CODEX_APPROVAL_POLICY:-untrusted}"
export VO_CODEX_INCLUDE_MAIN=1
export VO_CODEX_INCLUDE_NATIVE_AGENTS=1
export VO_CLAUDE_CODE_ENABLED="${VO_CLAUDE_CODE_ENABLED:-false}"
export VO_HERMES_ENABLED="${VO_HERMES_ENABLED:-false}"
umask 077
mkdir -p "$CODEX_HOME" "$VO_CODEX_MAIN_WORKSPACE"
exec bash tools/run-community.sh
