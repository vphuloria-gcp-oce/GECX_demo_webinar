# 🛠️ Document 1: Antigravity Builder & Recreation Guide

Use this guide if you cloned this repository and want to recreate, customize, and host the entire **GECX Combined Demo** (CX Agent Studio + Agent Assist + CX Insights) in your own Google Cloud environment—either by pasting **one prompt into Antigravity** or running 3 terminal commands.

---

## 1. What You Need Before Starting (Inputs Checklist)

| Input Variable | Required? | How to Find It / Notes |
| :--- | :---: | :--- |
| **`PROJECT_ID`** | **Yes** | Choose a new globally unique ID (e.g. `gecx-webinar-<initials>-01`) or an existing GCP project ID. |
| **`BILLING_ACCOUNT_ID`** | **If creating project** | Run `gcloud billing accounts list` to copy your open Billing Account ID. |
| **`ORG_ID` / `FOLDER_ID`** | Optional | Run `gcloud organizations list` if deploying in a corporate/sandbox org; leave empty for standalone accounts. |
| **`REGION`** | Optional | Defaults to `us-central1` (`CES_LOCATION` defaults to `us`). |

### Pre-Flight Authentication
Run these two commands in your terminal under your target GCP identity:
```bash
gcloud auth login
gcloud auth application-default login
```

---

## 2. Copy-Pasteable Antigravity Recreation Prompt

Fill in `<YOUR_PROJECT_ID>` (and `<YOUR_BILLING_ACCOUNT_ID>` if creating a new project) and paste this prompt directly into **Antigravity**:

```text
Please deploy and verify this GECX_demo_webinar repository in my Google Cloud environment:
- PROJECT_ID: <YOUR_PROJECT_ID>
- CREATE_NEW_PROJECT: true
- BILLING_ACCOUNT_ID: <YOUR_BILLING_ACCOUNT_ID>
- REGION: us-central1
- ALLOW_UNAUTHENTICATED: true

Follow deploy/config.env.example and execute ./deploy/deploy_all.sh to:
1. Create/configure the GCP project, enable CES, Dialogflow Agent Assist, CX Insights, and Cloud Run APIs, relax org policies if needed, and create the GCS bucket.
2. Provision the Cymbal Plant Store app in CX Agent Studio (with the get_customer_profile Python tool + customer_id variable) and the Agent Assist ConversationProfile + VIP Policy KnowledgeBase.
3. Deploy both Cloud Run apps (gecx-plant-store and gecx-agent-desktop) with public access and cross-linked URLs.
4. Seed the 25 Plant Store transcripts into Google Cloud Conversational Insights, auto-generate my pre-filled `docs/02_DEMO_GUIDE.live.md` Demo Guide, and run scripts/verify_demo.py to verify all 5 end-to-end stages.
Return a summary table with clickable links to App 1, App 2, CX Agent Studio Console, CX Insights Console, `docs/02_DEMO_GUIDE.live.md`, and `docs/03_TECHNICAL_ARCHITECTURE.md`.
```

---

## 3. Manual 3-Command CLI Quickstart (Alternative)

If running directly from your terminal without an AI coding assistant:

```bash
cp deploy/config.env.example deploy/config.env
# Edit deploy/config.env with your PROJECT_ID and BILLING_ACCOUNT_ID
./deploy/deploy_all.sh
.venv/bin/python scripts/verify_demo.py
```
*(Note: `./deploy/deploy_all.sh` automatically runs `scripts/render_presenter_guide.py` to create your gitignored, ready-to-click `docs/02_DEMO_GUIDE.live.md` with all your live Cloud Run and Console URLs filled in!)*

---

## 4. What Happens Under the Hood

```mermaid
sequenceDiagram
  autonumber
  participant Shopper as App 1: gecx-plant-store<br/>(Cloud Run)
  participant CES as CX Agent Studio<br/>(ces.googleapis.com)
  participant GCS as Stateless Bridge & Store<br/>(Cloud Storage)
  participant Desktop as App 2: gecx-agent-desktop<br/>(Cloud Run)
  participant AA as Agent Assist<br/>(dialogflow.googleapis.com)
  participant Insights as CX Insights<br/>(contactcenterinsights.googleapis.com)

  Shopper->>CES: POST :runSession (variables={customer_id}, text)
  CES->>CES: Executes Python tool get_customer_profile("maya_lin")
  CES-->>Shopper: Personalized greeting (Maya, Gold Tier, Cat "Mochi", #ORD-8842)
  Shopper->>CES: POST :runSession (image=damaged_calathea_leaf.jpg, VIP pot request)
  CES->>CES: Visual cold-shock diagnosis + escalate_to_specialist()
  CES-->>Shopper: Warm handover confirmation
  Shopper->>GCS: Save ESCALATED state + full transcript + photo flag
  Desktop->>GCS: Poll detects ESCALATED session (Zero-Drop Handover)
  Desktop->>AA: Create Conversation + Replay bot turns (:analyzeContent)
  Desktop->>AA: POST suggestions:suggestConversationSummary
  AA-->>Desktop: Live Handover Summary + VIP Cold-Shock Policy Reply
  Desktop->>GCS: Send 1-click Specialist Reply (relayed live to App 1)
  Desktop->>Insights: Upload CHAT JSON to GCS -> conversations:upload + analyses.create
  Insights-->>Desktop: Conversation ID + Direct CX Insights Console Deep Link
```

### Automated Cloud Operations Breakdown
1. **`deploy/01_setup_project.sh`**:
   - Enables `ces.googleapis.com`, `dialogflow.googleapis.com`, `contactcenterinsights.googleapis.com`, `aiplatform.googleapis.com`, `run.googleapis.com`, `cloudbuild.googleapis.com`, `artifactregistry.googleapis.com`, and `storage.googleapis.com`.
   - Relaxes `iam.allowedPolicyMemberDomains` and `run.allowedIngress` on organization-governed sandboxes so webinar presenters never hit OAuth login walls when switching browser windows.
   - Creates `gs://<PROJECT_ID>-gecx-data` and grants least-privilege runtime roles (`roles/ces.admin`, `roles/dialogflow.admin`, `roles/contactcenterinsights.editor`, `roles/storage.objectAdmin`) to the Cloud Run service account plus `roles/storage.objectViewer` to the CCAI Insights service agent.
2. **`deploy/02_setup_gecx_backends.py`**:
   - Creates the **Cymbal Plant Store** application in CX Agent Studio (`locations/us`), declares the `{customer_id}` session variable, registers 3 synchronous Python tools (`get_customer_profile`, `lookup_plant_catalog`, `escalate_to_specialist`), wires the Root Concierge + Multimodal Diagnostics sub-agent, and exports a clean backup to `ces_bundle/cymbal_plant_store.zip`.
   - Creates the **Cymbal Plant Store VIP Policies** `KnowledgeBase` + `ConversationProfile` in Dialogflow Agent Assist with `CONVERSATION_SUMMARIZATION` and `ARTICLE_SUGGESTION`.
3. **`deploy/03_deploy_cloudrun.sh`**:
   - Containerizes and deploys `gecx-agent-desktop` and `gecx-plant-store` as independent, scale-to-zero Cloud Run microservices and cross-links their live URLs.
4. **`deploy/04_seed_insights.py`**:
   - Uploads 25 story-driven Plant Store conversations (`Cold-Weather Transit Leaf Damage`, `Pet-Safe Consultations`, and `Planter Drainage Care`) and triggers AI Sentiment, Summarization, Entity, and Intent annotations in CX Insights.
