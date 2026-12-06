#!/usr/bin/env bash
# Community addition; AGPL-3.0-or-later.
set -euo pipefail
cd "$(dirname "$0")/.."
command -v node >/dev/null || { echo 'Instale Node.js 24 primeiro.' >&2; exit 1; }
node -e 'let [a,b]=process.versions.node.split(".").map(Number); if(a<22||(a===22&&b<19)){console.error("É necessário Node.js 22.19+; recomendamos 24.");process.exit(1)}'
python3 -c 'import websockets' || { echo 'Execute: python3 -m pip install websockets==17.0.1' >&2; exit 1; }
test -d app/provider-layer/node_modules || { echo 'Execute: npm ci --prefix app/provider-layer --omit=dev' >&2; exit 1; }
export VO_STATUS_DIR="${VO_STATUS_DIR:-$PWD/vo-data}"
export VO_PORT="${VO_PORT:-8090}"
export PYTHONUNBUFFERED=1
exec python3 app/server.py
