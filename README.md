# 🌿 Gemini Enterprise for Customer Experience (GECX) — Combined Webinar Demo

A lightweight, Git-portable, zero-database reference demo showcasing **all three Google Cloud GECX pillars** working together in a single 5-minute **"Cymbal Plant Store"** storyline:

1. **CX Agent Studio (`ces.googleapis.com`)** — Built on the Plant Store multi-agent pattern with session-variable **Personalization** (`get_customer_profile` inline Python tool remembering customer tier, past plant orders, and pet-safety rules) + **Multimodal Plant Diagnosis** (1-click cold-damaged *Calathea* leaf photo).
2. **Agent Assist (`dialogflow.googleapis.com`)** — **Zero-Drop Handover** into a standalone Contact Center Specialist Desktop with full prior bot transcript, live **AI Handover Summary** (`suggestConversationSummary`), and **VIP Policy Playbook / Knowledge Assist** suggestions.
3. **CX Insights (`contactcenterinsights.googleapis.com`)** — One-click export of completed bot+human transcripts into **Google Cloud Conversational Insights**, paired with **25 pre-seeded story-driven Plant Store conversations** for Sentiment, Summarization, and Call-Driver analytics.

![GECX Demo Architecture](assets/architecture_diagram.jpg)

---

## 📚 Dual-Audience Documentation (`customer-demo-packager` Standard)

| Audience | Document | What's Inside |
| :--- | :--- | :--- |
| **Presenters & Beginners** *(Step-by-step live walkthrough)* | **[`docs/02_DEMO_GUIDE.md`](docs/02_DEMO_GUIDE.md)** *(Git Template)*<br/>`docs/02_DEMO_GUIDE.live.md` *(Auto-generated local copy, gitignored)* | Crisp, zero-fluff **Stages 1–5 Demo Guide**: exact *Where to Go / What to Do / What to Notice* steps + annotated screenshots. Running `./deploy/deploy_all.sh` auto-fills your `.live.md` copy! |
| **Architects & Engineers** *(Under-the-hood mechanics)* | **[`docs/03_TECHNICAL_ARCHITECTURE.md`](docs/03_TECHNICAL_ARCHITECTURE.md)** | Deep dive into CXAS tools/widgets/guardrails/callbacks/evals, the **"One Brain" Zero-Loss Context Handoff**, Dynamic Contextual Agent Assist, and CX Insights pipelines. |
| **Builders & Cloners** *(Recreating in your own GCP project)* | **[`docs/01_ANTIGRAVITY_BUILDER_GUIDE.md`](docs/01_ANTIGRAVITY_BUILDER_GUIDE.md)** &amp; **[`DEPLOYMENT.md`](DEPLOYMENT.md)** | Inputs checklist, **1-shot copy-paste Antigravity prompt**, 3-command CLI quickstart, and cleanup (`99_cleanup.sh`). |

---

## 🖥️ Two Standalone Cloud Run Applications + Native CX Insights Console

### 1. App 1: Cymbal Plant Store Website (`gecx-plant-store`)
Customer-facing botanical e-commerce storefront connected live to **CX Agent Studio**:
- **Shopping Website + Side Popup & Expandable Concierge**: Browse pet-safe vs. toxic indoor plants, switch shoppers (*Maya Lin*, *Liam Patel*, *Elena Rostova*), and click `⤢ Expand` to open the full 2-column concierge view (Profile + Past Orders on left, Chat + Loading Spinner on right).
- **Quick Webinar Chips**: 1-click personalized plant + order check, 1-click **Attach Damaged Leaf Photo**, and post-escalation **Dynamic Follow-Up** chip.

![App 1 Storefront Annotated Preview](docs/screenshots/03_storefront_v2_annotated.png)

### 2. App 2: Call Center Specialist Desktop (`gecx-agent-desktop`)
Human representative console powered by **Google Cloud Agent Assist**:
- **Zero-Drop Context**: Automatically receives Maya's profile, order `#ORD-8842`, leaf photo, and prior bot messages the instant escalation occurs.
- **Dynamic Contextual Copilot**: Displays a live **`🎯 Detected Customer Ask`** banner, dynamically re-grounds policy facts & store-credit math whenever the customer sends a new message, and exports wrapped-up chats to **CX Insights**.

![App 2 Agent Desktop Annotated Preview](docs/screenshots/04_agent_desktop_v2_annotated.png)

---

## ⚡ 3-Command Quickstart

```bash
# 1. Configure your target GCP Project ID & Billing Account
cp deploy/config.env.example deploy/config.env
# (Edit deploy/config.env — gitignored so your IDs stay private)

# 2. Provision GCP APIs, CES Plant Store, Agent Assist, Cloud Run Apps & 25 CX Insights Chats
./deploy/deploy_all.sh

# 3. Run the 5-stage live end-to-end verification suite
.venv/bin/python scripts/verify_demo.py
```

---

## 🗂️ Repository Layout

```text
GECX_demo_webinar/
├── README.md                                 # Overview, architecture & UI previews
├── DEPLOYMENT.md                             # Modular deployment & cleanup reference
├── docs/
│   ├── 01_ANTIGRAVITY_BUILDER_GUIDE.md       # Builder recreation guide + Antigravity prompt
│   ├── 02_DEMO_GUIDE.md                      # Step-by-step Stages 1-5 live demo guide
│   ├── 03_TECHNICAL_ARCHITECTURE.md          # Deep dive into CES, Agent Assist & Insights
│   └── screenshots/                          # Annotated UI previews
├── ces_bundle/
│   └── cymbal_plant_store.zip                # Portable, project-agnostic CES Plant Store bundle
├── data/
│   ├── customers.json                        # 3 reusable customer personas (Maya, Liam, Elena)
│   ├── plant_store_policies.md               # VIP Cold-Shock & Pet-Safe Policy KB
│   ├── damaged_calathea_leaf.jpg             # Sample cold-damaged Calathea leaf photo
│   └── seed_transcripts.json                 # 25 story-driven chats for CX Insights
├── shared/gecx_client.py                     # 2LO singleton clients (CES, Agent Assist, Insights, GCS)
├── app_storefront/                           # App 1: FastAPI + Vanilla HTML/CSS Storefront
├── app_agent_desktop/                        # App 2: FastAPI + Vanilla HTML/CSS Agent Desktop
├── scripts/
│   ├── generate_synthetic_data.py            # Deterministic transcript generator
│   ├── check_repo_portability.py             # Pre-push secret & hardcoding scanner
│   └── verify_demo.py                        # 5-stage live cloud smoke test
└── deploy/                                   # Modular idempotent setup, deploy & cleanup scripts
```
