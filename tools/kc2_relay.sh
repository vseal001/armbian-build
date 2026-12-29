#!/bin/bash
# Download a GitHub Actions release asset to this workspace and serve it over cnb.run.
# Usage: tools/kc2_relay.sh <release-tag>
set -euo pipefail

TAG="${1:?usage: kc2_relay.sh <release-tag>}"
: "${GITHUB_TOKEN:?GITHUB_TOKEN required}"
: "${CNB_VSCODE_PROXY_URI:?CNB_VSCODE_PROXY_URI required}"
GH_PROXY="${GH_PROXY:-https://proxyallsite.truking.top}"

ROOT="${KC2_IMAGE_DIR:-/workspace/kc2-images}"
PORT="${KC2_RELAY_PORT:-18090}"
mkdir -p "$ROOT"

ASSET=$(curl -fsSL -H "Authorization: Bearer $GITHUB_TOKEN" \
  "https://api.github.com/repos/vseal001/armbian-build/releases/tags/$TAG" |
  python3 -c 'import json,sys; assets=json.load(sys.stdin)["assets"]; print(next(a["name"] for a in assets if a["name"].endswith(".img.xz")))')

DST="$ROOT/kc2-latest.img.xz"
DL_URL="${GH_PROXY}/https://github.com/vseal001/armbian-build/releases/download/$TAG/$ASSET"
curl -fL --retry 3 -o "$DST" "$DL_URL"
sha256sum "$DST"
echo "DOWNLOAD_URL=$DL_URL"

if ! curl -fsS --max-time 3 "http://127.0.0.1:$PORT/" > /dev/null; then
  nohup python3 tools/kc2_range_server.py --root "$ROOT" --port "$PORT" \
    > /tmp/kc2-range.log 2>&1 &
fi

URL="${CNB_VSCODE_PROXY_URI/\{\{port\}\}/$PORT}/kc2-latest.img.xz"
echo "RELAY_URL=$URL"
