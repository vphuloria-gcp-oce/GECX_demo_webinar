#!/usr/bin/env bash
# ==============================================================================
# Step 3: Deploy Both Standalone Web Apps to Google Cloud Run (us-central1)
#   1. App 1: gecx-plant-store (Customer Storefront -> CX Agent Studio)
#   2. App 2: gecx-agent-desktop (Specialist Console -> Agent Assist & CX Insights)
# ==============================================================================
set -euo pipefail

_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-${(%):-%x}}")" && pwd)"
# shellcheck disable=SC1091
source "${_SCRIPT_DIR}/common.sh"

verify_gcloud_auth

REGION="${REGION:-us-central1}"
STOREFRONT_SERVICE="${STOREFRONT_SERVICE:-gecx-plant-store}"
AGENT_DESKTOP_SERVICE="${AGENT_DESKTOP_SERVICE:-gecx-agent-desktop}"
BUCKET_NAME="${BUCKET_NAME:-${PROJECT_ID}-gecx-data}"

build_and_deploy() {
  local svc_name="$1"
  local dockerfile_name="$2"
  local extra_env="$3"

  echo "☁️  Deploying Cloud Run service '${svc_name}' (${dockerfile_name})..."
  local tmp_stage
  tmp_stage="$(mktemp -d)"
  cp "${REPO_ROOT}/requirements.txt" "${tmp_stage}/requirements.txt"
  cp "${REPO_ROOT}/${dockerfile_name}" "${tmp_stage}/Dockerfile"
  cp -R "${REPO_ROOT}/data" "${tmp_stage}/data"
  cp -R "${REPO_ROOT}/shared" "${tmp_stage}/shared"
  if [[ "${dockerfile_name}" == "Dockerfile.storefront" ]]; then
    cp -R "${REPO_ROOT}/app_storefront" "${tmp_stage}/app_storefront"
  else
    cp -R "${REPO_ROOT}/app_agent_desktop" "${tmp_stage}/app_agent_desktop"
  fi

  gcloud run deploy "${svc_name}" \
    --source="${tmp_stage}" \
    --project="${PROJECT_ID}" \
    --region="${REGION}" \
    --platform=managed \
    --memory=512Mi \
    --cpu=1 \
    --min-instances=0 \
    --max-instances=4 \
    --set-env-vars="^@^GCP_PROJECT_ID=${PROJECT_ID}@REGION=${REGION}@CES_LOCATION=${CES_LOCATION:-us}@CES_APP_ID=${CES_APP_ID:-}@AGENT_ASSIST_LOCATION=${AGENT_ASSIST_LOCATION:-global}@CONVERSATION_PROFILE_ID=${CONVERSATION_PROFILE_ID:-}@INSIGHTS_LOCATION=${INSIGHTS_LOCATION:-us-central1}@BUCKET_NAME=${BUCKET_NAME}${extra_env}" \
    --quiet

  rm -rf "${tmp_stage}"

  if [[ "${ALLOW_UNAUTHENTICATED:-true}" == "true" ]]; then
    for attempt in 1 2 3; do
      if gcloud run services add-iam-policy-binding "${svc_name}" \
        --project="${PROJECT_ID}" \
        --region="${REGION}" \
        --member="allUsers" \
        --role="roles/run.invoker" \
        --quiet >/dev/null 2>&1; then
        echo "   ✔ Public invoker (allUsers) bound on ${svc_name}."
        break
      fi
      echo "   ⏳ Waiting 8s for Org Policy propagation before binding allUsers (attempt ${attempt}/3)..."
      sleep 8
    done
  fi
}

# 1. Deploy Agent Desktop first so we can pass AGENT_DESKTOP_URL into Storefront
build_and_deploy "${AGENT_DESKTOP_SERVICE}" "Dockerfile.agent_desktop" ""
AGENT_DESKTOP_URL="$(gcloud run services describe "${AGENT_DESKTOP_SERVICE}" --project="${PROJECT_ID}" --region="${REGION}" --format="value(status.url)")"
save_config_var "AGENT_DESKTOP_URL" "${AGENT_DESKTOP_URL}"

# 2. Deploy Customer Storefront with AGENT_DESKTOP_URL cross-link
build_and_deploy "${STOREFRONT_SERVICE}" "Dockerfile.storefront" "@AGENT_DESKTOP_URL=${AGENT_DESKTOP_URL}"
STOREFRONT_URL="$(gcloud run services describe "${STOREFRONT_SERVICE}" --project="${PROJECT_ID}" --region="${REGION}" --format="value(status.url)")"
save_config_var "STOREFRONT_URL" "${STOREFRONT_URL}"

# 3. Inject STOREFRONT_URL cross-link into Agent Desktop (fast env-only revision update)
gcloud run services update "${AGENT_DESKTOP_SERVICE}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --update-env-vars="^@^STOREFRONT_URL=${STOREFRONT_URL}" \
  --quiet >/dev/null

echo "✅ [Step 3 Complete] Both Cloud Run services are LIVE:"
echo "   🌿 App 1 (Plant Store):    ${STOREFRONT_URL}"
echo "   🎧 App 2 (Agent Desktop):  ${AGENT_DESKTOP_URL}"
