#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
echo "[DEPRECADO] 'deploy/agy1/dev-env.sh' foi substituído por 'deploy/agy1/staging-env.sh' (staging) e 'docker/dev.sh' (sandbox). Redirecionando para staging-env.sh..." >&2
exec bash "${SCRIPT_DIR}/staging-env.sh" "$@"
