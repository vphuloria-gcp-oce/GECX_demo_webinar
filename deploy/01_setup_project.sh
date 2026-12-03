#!/usr/bin/env bash
# ==============================================================================
# Step 1: GCP Sandbox Project Creation, APIs, Org Policies, GCS & Service IAM
# ==============================================================================
set -euo pipefail

_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-${(%):-%x}}")" && pwd)"
# shellcheck disable=SC1091
source "${_SCRIPT_DIR}/common.sh"

verify_gcloud_auth

if [[ -z "${PROJECT_ID:-}" || "${PROJECT_ID}" == "your-gecx-webinar-project-id" ]]; then
  echo "❌ ERROR: Set PROJECT_ID in deploy/config.env first."
  exit 1
fi

echo "🚀 [Step 1] Preparing Google Cloud Project: ${PROJECT_ID}"

# 1. Create project if CREATE_NEW_PROJECT=true and project doesn't exist yet
if gcloud projects describe "${PROJECT_ID}" >/dev/null 2>&1; then
  echo "   ✔ Project '${PROJECT_ID}' already exists."
else
  if [[ "${CREATE_NEW_PROJECT:-true}" == "true" ]]; then
    echo "   ➕ Creating new GCP project '${PROJECT_ID}'..."
    CREATE_ARGS=("${PROJECT_ID}" "--name=GECX Webinar Demo")
    if [[ -n "${FOLDER_ID:-}" ]]; then
      CREATE_ARGS+=("--folder=${FOLDER_ID}")
    elif [[ -n "${ORG_ID:-}" ]]; then
      CREATE_ARGS+=("--organization=${ORG_ID}")
    fi
    gcloud projects create "${CREATE_ARGS[@]}"
  else
    echo "❌ ERROR: Project '${PROJECT_ID}' not found and CREATE_NEW_PROJECT=false."
    exit 1
  fi
fi

# 2. Link Billing Account (auto-detect if omitted and exactly 1 open billing account exists)
if [[ -z "${BILLING_ACCOUNT_ID:-}" || "${BILLING_ACCOUNT_ID}" == "XXXXXX-XXXXXX-XXXXXX" ]]; then
  OPEN_ACCOUNTS="$(gcloud billing accounts list --filter="open=true" --format="value(name)" 2>/dev/null || true)"
  ACC_COUNT="$(printf "%s\n" "${OPEN_ACCOUNTS}" | sed '/^$/d' | wc -l | tr -d ' ')"
  if [[ "${ACC_COUNT}" == "1" ]]; then
    BILLING_ACCOUNT_ID="$(printf "%s\n" "${OPEN_ACCOUNTS}" | sed '/^$/d' | head -n 1)"
    save_config_var "BILLING_ACCOUNT_ID" "${BILLING_ACCOUNT_ID}"
    echo "   💳 Auto-detected open billing account: ${BILLING_ACCOUNT_ID}"
  elif [[ "${ACC_COUNT}" -gt 1 && "${CREATE_NEW_PROJECT:-true}" == "true" ]]; then
    echo "   ⚠️  Multiple open billing accounts found; set BILLING_ACCOUNT_ID in deploy/config.env:"
    printf "%s\n" "${OPEN_ACCOUNTS}" | sed 's/^/      - /'
  fi
fi

if [[ -n "${BILLING_ACCOUNT_ID:-}" && "${BILLING_ACCOUNT_ID}" != "XXXXXX-XXXXXX-XXXXXX" ]]; then
  echo "   💳 Linking billing account ${BILLING_ACCOUNT_ID}..."
  gcloud billing projects link "${PROJECT_ID}" --billing-account="${BILLING_ACCOUNT_ID}" >/dev/null
fi

unset CLOUDSDK_BILLING_QUOTA_PROJECT || true
gcloud config set project "${PROJECT_ID}" >/dev/null 2>&1 || true

# 3. Enable required GECX + Serverless APIs (retry once if brand-new project IAM is propagating)
echo "   🔌 Enabling GECX (CES, Agent Assist, Conversational Insights) & Cloud Run APIs..."
for attempt in 1 2 3; do
  if gcloud services enable \
    serviceusage.googleapis.com \
    ces.googleapis.com \
    dialogflow.googleapis.com \
    contactcenterinsights.googleapis.com \
    aiplatform.googleapis.com \
    run.googleapis.com \
    cloudbuild.googleapis.com \
    artifactregistry.googleapis.com \
    storage.googleapis.com \
    orgpolicy.googleapis.com \
    cloudresourcemanager.googleapis.com \
    iam.googleapis.com \
    --project="${PROJECT_ID}"; then
    break
  fi
  echo "   ⏳ Waiting 8s for new project IAM propagation (attempt ${attempt}/3)..."
  sleep 8
done

export CLOUDSDK_BILLING_QUOTA_PROJECT="${PROJECT_ID}"

# 4. Relax restrictive Organization Policies (Argolis-safe, gracefully skipped if standalone)
if [[ "${ALLOW_UNAUTHENTICATED:-true}" == "true" ]]; then
  echo "   🔓 Checking Organization Policies for public Cloud Run demo access..."
  DETECTED_ORG_ID="${ORG_ID:-}"
  if [[ -z "${DETECTED_ORG_ID}" ]]; then
    DETECTED_ORG_ID="$(gcloud projects get-ancestors "${PROJECT_ID}" --format="value(id,type)" 2>/dev/null | awk '$2=="organization" {print $1}' | head -n 1 || true)"
  fi

  if [[ -n "${DETECTED_ORG_ID}" ]]; then
    ACTIVE_EMAIL="$(python3 - <<'PY'
import json, os, ssl, subprocess, urllib.request
tok = os.environ.get("CLOUDSDK_AUTH_ACCESS_TOKEN") or subprocess.check_output(["gcloud", "auth", "print-access-token"], text=True).strip()
ctx = ssl._create_unverified_context()
with urllib.request.urlopen(f"https://oauth2.googleapis.com/tokeninfo?access_token={tok}", context=ctx) as r:
    print(json.loads(r.read()).get("email", ""))
PY
)"
    if [[ -n "${ACTIVE_EMAIL}" ]]; then
      gcloud organizations add-iam-policy-binding "${DETECTED_ORG_ID}" \
        --member="user:${ACTIVE_EMAIL}" \
        --role="roles/orgpolicy.policyAdmin" --quiet >/dev/null 2>&1 || true
    fi

    TMP_POL="$(mktemp -d)"
    cat > "${TMP_POL}/domain_policy.yaml" <<EOF
name: projects/${PROJECT_ID}/policies/iam.allowedPolicyMemberDomains
spec:
  rules:
  - allowAll: true
EOF
    gcloud org-policies set-policy "${TMP_POL}/domain_policy.yaml" --project="${PROJECT_ID}" >/dev/null 2>&1 || true

    cat > "${TMP_POL}/ingress_policy.yaml" <<EOF
name: projects/${PROJECT_ID}/policies/run.allowedIngress
spec:
  rules:
  - allowAll: true
EOF
    gcloud org-policies set-policy "${TMP_POL}/ingress_policy.yaml" --project="${PROJECT_ID}" >/dev/null 2>&1 || true
    rm -rf "${TMP_POL}"
    echo "   ✔ Organization policies relaxed on ${PROJECT_ID} (allowAll for Cloud Run)."
  fi
fi

# 5. Create Cloud Storage Bucket for transcripts & stateless handover bridge
BUCKET_NAME="${BUCKET_NAME:-${PROJECT_ID}-gecx-data}"
save_config_var "BUCKET_NAME" "${BUCKET_NAME}"

if gcloud storage buckets describe "gs://${BUCKET_NAME}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  echo "   ✔ Bucket gs://${BUCKET_NAME} already exists."
else
  echo "   🪣 Creating bucket gs://${BUCKET_NAME} in ${REGION:-us-central1}..."
  gcloud storage buckets create "gs://${BUCKET_NAME}" \
    --project="${PROJECT_ID}" \
    --location="${REGION:-us-central1}" \
    --uniform-bucket-level-access
fi

# 6. Provision Service Identities & Grant Runtime IAM Roles to Default Compute SA
echo "   🔐 Configuring runtime IAM roles for Cloud Run & GECX services..."
PROJECT_NUMBER="$(gcloud projects describe "${PROJECT_ID}" --format="value(projectNumber)")"
COMPUTE_SA="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"

# Trigger service identity creation for Dialogflow, CES & Contact Center Insights
gcloud beta services identity create --service=dialogflow.googleapis.com --project="${PROJECT_ID}" >/dev/null 2>&1 || true
gcloud beta services identity create --service=contactcenterinsights.googleapis.com --project="${PROJECT_ID}" >/dev/null 2>&1 || true
gcloud beta services identity create --service=ces.googleapis.com --project="${PROJECT_ID}" >/dev/null 2>&1 || true

for ROLE in \
  "roles/serviceusage.serviceUsageConsumer" \
  "roles/storage.objectAdmin" \
  "roles/artifactregistry.writer" \
  "roles/cloudbuild.builds.builder" \
  "roles/dialogflow.admin" \
  "roles/contactcenterinsights.editor" \
  "roles/aiplatform.user" \
  "roles/ces.admin" \
  "roles/logging.logWriter"; do
  gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
    --member="serviceAccount:${COMPUTE_SA}" \
    --role="${ROLE}" \
    --condition=None \
    --quiet >/dev/null 2>&1 || true
done

# Grant CCAI Insights service agent read access to GCS transcripts
CCAI_SA="service-${PROJECT_NUMBER}@gcp-sa-contactcenterinsights.iam.gserviceaccount.com"
gcloud storage buckets add-iam-policy-binding "gs://${BUCKET_NAME}" \
  --member="serviceAccount:${CCAI_SA}" \
  --role="roles/storage.objectViewer" >/dev/null 2>&1 || true

echo "✅ [Step 1 Complete] Project ${PROJECT_ID} (${PROJECT_NUMBER}) & gs://${BUCKET_NAME} ready!"
