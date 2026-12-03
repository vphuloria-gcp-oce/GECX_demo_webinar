#!/usr/bin/env bash
# ==============================================================================
# Master End-to-End Orchestrator for GECX Webinar Demo
# Usage:
#   ./deploy/deploy_all.sh              # Runs all steps (1 -> 2 -> 3 -> 4 -> verify)
#   ./deploy/deploy_all.sh --step 2     # Runs only Step 2 (GECX backends)
# ==============================================================================
set -euo pipefail

_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-${(%):-%x}}")" && pwd)"
# shellcheck disable=SC1091
source "${_SCRIPT_DIR}/common.sh"

PY_BIN="${REPO_ROOT}/.venv/bin/python"
if [[ ! -x "${PY_BIN}" ]]; then
  echo "📦 Creating local .venv in ${REPO_ROOT}/.venv..."
  python3 -m venv "${REPO_ROOT}/.venv"
  "${PY_BIN}" -m pip install -q -r "${REPO_ROOT}/requirements.txt"
fi

TARGET_STEP="${1:-all}"
if [[ "${TARGET_STEP}" == "--step" ]]; then
  TARGET_STEP="${2:-all}"
fi

if [[ "${TARGET_STEP}" == "all" || "${TARGET_STEP}" == "1" ]]; then
  "${PY_BIN}" "${REPO_ROOT}/scripts/generate_synthetic_data.py"
  bash "${_SCRIPT_DIR}/01_setup_project.sh"
fi

if [[ "${TARGET_STEP}" == "all" || "${TARGET_STEP}" == "2" ]]; then
  "${PY_BIN}" "${_SCRIPT_DIR}/02_setup_gecx_backends.py"
fi

if [[ "${TARGET_STEP}" == "all" || "${TARGET_STEP}" == "3" ]]; then
  # Reload config.env so CES_APP_ID & CONVERSATION_PROFILE_ID are visible
  # shellcheck disable=SC1090
  source "${CONFIG_FILE}"
  bash "${_SCRIPT_DIR}/03_deploy_cloudrun.sh"
fi

if [[ "${TARGET_STEP}" == "all" || "${TARGET_STEP}" == "4" ]]; then
  "${PY_BIN}" "${_SCRIPT_DIR}/04_seed_insights.py"
fi

if [[ "${TARGET_STEP}" == "all" || "${TARGET_STEP}" == "3" || "${TARGET_STEP}" == "4" || "${TARGET_STEP}" == "docs" ]]; then
  "${PY_BIN}" "${REPO_ROOT}/scripts/render_presenter_guide.py"
fi

if [[ "${TARGET_STEP}" == "all" || "${TARGET_STEP}" == "verify" ]]; then
  "${PY_BIN}" "${REPO_ROOT}/scripts/verify_demo.py"
fi
