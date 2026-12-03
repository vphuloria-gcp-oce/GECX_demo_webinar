#!/usr/bin/env bash
# ==============================================================================
# Shared Shell Helper: Zsh/Bash Path Resolution, Corp mTLS Fix & ADC Auth Bridge
# ==============================================================================
set -euo pipefail

_SCRIPT_PATH="${BASH_SOURCE[0]:-${(%):-%x}}"
DEPLOY_DIR="$(cd "$(dirname "${_SCRIPT_PATH}")" && pwd)"
REPO_ROOT="$(cd "${DEPLOY_DIR}/.." && pwd)"
CONFIG_FILE="${DEPLOY_DIR}/config.env"

if [[ -f "${CONFIG_FILE}" ]]; then
  # shellcheck disable=SC1090
  source "${CONFIG_FILE}"
fi

# Disable corporate Context-Aware mTLS / ECP Proxy hangs
export CLOUDSDK_CONTEXT_AWARE_USE_CLIENT_CERTIFICATE=false
export CLOUDSDK_CONTEXT_AWARE_USE_ECP_HTTP_PROXY=false
export CLOUDSDK_CONTEXT_AWARE_USE_MTLS_FOR_GRPC=false
export GOOGLE_API_USE_CLIENT_CERTIFICATE=false
export GOOGLE_API_USE_MTLS_ENDPOINT=never
export CLOUDSDK_CORE_DISABLE_PROMPTS=1
export CLOUDSDK_METRICS_ENVIRONMENT="${CLOUDSDK_METRICS_ENVIRONMENT:+$CLOUDSDK_METRICS_ENVIRONMENT }datacloud.antigravity"

# Automatic ADC-to-gcloud Auth Bridge (prefers valid ADC if CLI login expired)
verify_gcloud_auth() {
  if gcloud auth application-default print-access-token >/dev/null 2>&1; then
    if ! gcloud auth print-access-token >/dev/null 2>&1; then
      export CLOUDSDK_AUTH_ACCESS_TOKEN
      CLOUDSDK_AUTH_ACCESS_TOKEN="$(gcloud auth application-default print-access-token)"
    fi
  elif ! gcloud auth print-access-token >/dev/null 2>&1; then
    echo "❌ ERROR: Neither 'gcloud auth application-default login' nor 'gcloud auth login' has a valid token."
    echo "   Run: gcloud auth login && gcloud auth application-default login"
    exit 1
  fi
}

# Helper to update or append a KEY="VALUE" in deploy/config.env
save_config_var() {
  local key="$1"
  local val="$2"
  if [[ ! -f "${CONFIG_FILE}" ]]; then
    cp "${DEPLOY_DIR}/config.env.example" "${CONFIG_FILE}"
  fi
  python3 - "${CONFIG_FILE}" "${key}" "${val}" <<'PY'
import pathlib, re, sys
path = pathlib.Path(sys.argv[1])
key, val = sys.argv[2], sys.argv[3]
text = path.read_text() if path.exists() else ""
pattern = re.compile(rf"^{re.escape(key)}=.*$", re.MULTILINE)
replacement = f'{key}="{val}"'
if pattern.search(text):
    text = pattern.sub(replacement, text)
else:
    text = text.rstrip() + f"\n{replacement}\n"
path.write_text(text)
PY
}
