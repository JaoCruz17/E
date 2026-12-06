#!/usr/bin/env bash
# OpenRouter via OpenCode. Community extension, AGPL-3.0-or-later.
set -euo pipefail
cd "$(dirname "$0")/.."
for p in /home/user/runtime-node/node_modules/.bin /home/user/agent-runtime/node_modules/.bin; do
  if [ -d "$p" ]; then export PATH="$p:$PATH"; fi
done
export VO_STATUS_DIR="${VO_STATUS_DIR:-$PWD/vo-data}"
export VO_OPENCODE_ENABLED=true
export VO_OPENCODE_BIN="${VO_OPENCODE_BIN:-$(command -v opencode || true)}"
if [ -z "$VO_OPENCODE_BIN" ]; then echo 'Instale: npm install -g opencode-ai@1.19.6' >&2; exit 1; fi
export VO_OPENCODE_CONFIG_DIR="${VO_OPENCODE_CONFIG_DIR:-$HOME/.local/share/vo-openrouter/config}"
export VO_OPENCODE_MAIN_WORKSPACE="${VO_OPENCODE_MAIN_WORKSPACE:-$VO_STATUS_DIR/openrouter-workspace}"
export VO_OPENCODE_WORKSPACE_ROOT="${VO_OPENCODE_WORKSPACE_ROOT:-$VO_STATUS_DIR/openrouter-agents}"
export VO_OPENCODE_INCLUDE_MAIN=1
export VO_CODEX_ENABLED=false
export VO_CLAUDE_CODE_ENABLED=false
export VO_HERMES_ENABLED=false
umask 077
mkdir -p "$VO_OPENCODE_CONFIG_DIR" "$VO_OPENCODE_MAIN_WORKSPACE"
exec bash tools/run-community.sh
