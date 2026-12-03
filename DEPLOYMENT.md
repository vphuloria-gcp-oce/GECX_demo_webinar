# 🚀 GECX Webinar Demo — Cloud Deployment & Operations Guide

This guide covers modular deployment, troubleshooting, and teardown of the **Gemini Enterprise for Customer Experience (GECX)** combined demo:

1. **CX Agent Studio (`ces.googleapis.com`)** — Plant Store multi-agent app with `{customer_id}` session variable, inline `get_customer_profile()` Python tool, and multimodal leaf-photo diagnosis.
2. **Google Cloud Agent Assist (`dialogflow.googleapis.com`)** — Zero-Drop Handover specialist console with live `CONVERSATION_SUMMARIZATION` and `ARTICLE_SUGGESTION` Knowledge Base.
3. **Google Cloud Conversational Insights (`contactcenterinsights.googleapis.com`)** — Automated live transcript export + 25 story-driven pre-seeded Plant Store conversations.

---

## 1. Prerequisites

- **Google Cloud CLI (`gcloud`)** authenticated with an account holding Project Creator + Billing User (or Owner/Editor on an existing GCP project):
  ```bash
  gcloud auth login
  gcloud auth application-default login
  ```
- **Python 3.11+** (`deploy/deploy_all.sh` automatically creates an isolated `.venv/`).

---

## 2. Configuration (`deploy/config.env`)

Copy the parameterized template (note that `deploy/config.env` is `.gitignore`d so your project IDs and URLs are never committed to Git):

```bash
cp deploy/config.env.example deploy/config.env
```

Edit `deploy/config.env`:

| Variable | Description | Example |
| :--- | :--- | :--- |
| `PROJECT_ID` | Globally unique GCP Project ID to create or reuse | `my-gecx-demo-01` |
| `CREATE_NEW_PROJECT` | `"true"` to create `PROJECT_ID`; `"false"` to use an existing project | `"true"` |
| `BILLING_ACCOUNT_ID` | Billing Account ID (`gcloud billing accounts list`) | `"01ABCD-23EF45-678901"` |
| `ORG_ID` / `FOLDER_ID` | Optional Organization or Folder ID (leave blank for standalone accounts) | `""` |
| `REGION` | Cloud Run & GCS region | `"us-central1"` |
| `CES_LOCATION` | CX Agent Studio multi-region (`us` or `eu`) | `"us"` |
| `ALLOW_UNAUTHENTICATED` | `"true"` to bind `allUsers` on both Cloud Run apps for popup-free live demos | `"true"` |

---

## 3. One-Command vs. Modular Step Execution

### Run Everything End-to-End
```bash
./deploy/deploy_all.sh
```

### Run Individual Pipeline Modules
```bash
./deploy/deploy_all.sh --step 1       # Step 1: Project, APIs, Org Policies, GCS & Service IAM
./deploy/deploy_all.sh --step 2       # Step 2: CX Agent Studio App/Tools + Agent Assist Profile/KB
./deploy/deploy_all.sh --step 3       # Step 3: Build & deploy both Cloud Run web apps
./deploy/deploy_all.sh --step 4       # Step 4: Upload & analyze 25 seed chats in CX Insights
./deploy/deploy_all.sh --step verify  # End-to-End 5-stage live smoke test
```

---

## 4. Importing the Pre-Packaged CES Bundle Manually (Optional)

Every deployment automatically exports a sanitized, project-agnostic CES YAML archive to [`ces_bundle/cymbal_plant_store.zip`](ces_bundle/cymbal_plant_store.zip). You can also import this `.zip` directly inside the **CX Agent Studio Console** (`https://ces.cloud.google.com` &rarr; **Import App**) or via REST (`apps:importApp`).

---

## 5. Post-Demo Cleanup

To delete the two Cloud Run services or tear down the entire sandbox project safely with interactive confirmation:

```bash
./deploy/99_cleanup.sh
```
