#!/usr/bin/env bash
# ==============================================================================
# Safe Interactive Cleanup Script (accidental-data-loss-prevention compliant)
# ==============================================================================
set -euo pipefail

_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-${(%):-%x}}")" && pwd)"
# shellcheck disable=SC1091
source "${_SCRIPT_DIR}/common.sh"

verify_gcloud_auth

echo "⚠️  WARNING: You are about to tear down GECX Webinar Demo resources in project '${PROJECT_ID}'."
echo "   Choose cleanup scope:"
echo "     1) Delete Cloud Run services ONLY (${STOREFRONT_SERVICE:-gecx-plant-store}, ${AGENT_DESKTOP_SERVICE:-gecx-agent-desktop})"
echo "     2) Delete the ENTIRE GCP Project '${PROJECT_ID}' (IRREVERSIBLE)"
echo "     3) Cancel"
read -r -p "Select [1/2/3]: " choice

case "${choice}" in
  1)
    gcloud run services delete "${STOREFRONT_SERVICE:-gecx-plant-store}" --project="${PROJECT_ID}" --region="${REGION:-us-central1}" --quiet || true
    gcloud run services delete "${AGENT_DESKTOP_SERVICE:-gecx-agent-desktop}" --project="${PROJECT_ID}" --region="${REGION:-us-central1}" --quiet || true
    echo "✅ Cloud Run services deleted."
    ;;
  2)
    read -r -p "Type the exact project ID (${PROJECT_ID}) to confirm deletion: " confirm_id
    if [[ "${confirm_id}" == "${PROJECT_ID}" ]]; then
      gcloud projects delete "${PROJECT_ID}" --quiet
      echo "✅ Project '${PROJECT_ID}' scheduled for deletion."
    else
      echo "❌ Confirmation mismatch. Aborted."
    fi
    ;;
  *)
    echo "Cancelled."
    ;;
esac
