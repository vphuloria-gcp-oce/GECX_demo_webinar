# 🎬 GECX 5-Stage Demo Guide

| Stage | Environment | Direct Link |
| :--- | :--- | :--- |
| **Stage 1** | **CX Agent Studio (Internal Dev Platform)** | **https://ces.cloud.google.com/projects/{{PROJECT_ID}}/locations/{{CES_LOCATION}}/apps/{{CES_APP_ID}}** |
| **Stage 2** | **Cymbal Plant Store Website (User-Facing App)** | **{{STOREFRONT_URL}}** |
| **Stage 3** | **Agent Assist Console (Internal AI Config)** | **https://agentassist.cloud.google.com/projects/{{PROJECT_ID}}/locations/{{AGENT_ASSIST_LOCATION}}/conversation-profiles** |
| **Stage 4** | **Call Center Specialist Desktop (Live Agent App)** | **{{AGENT_DESKTOP_URL}}** |
| **Stage 5** | **CX Insights Dashboard (Operations Analytics)** | **https://ccai.cloud.google.com/insights/projects/{{PROJECT_ID}}/locations/{{INSIGHTS_LOCATION}}/conversations** *(or [Cloud Console View](https://console.cloud.google.com/contact-center-insights/conversations?project={{PROJECT_ID}}))* |

---

## 🛠️ Stage 1: Internal Dev-Facing Platform — CX Agent Studio (CXAS)

Tour how developers build, personalize, safeguard, test, evaluate, and monitor the multi-agent application before exposing it to shoppers.

### 1A. Build Canvas: Agents, Personalization, Widget, Guardrail & Callback

| Step | Where to Go | What to Do | What to Notice |
| :---: | :--- | :--- | :--- |
| **1.1** | [CXAS Build Canvas](https://ces.cloud.google.com/projects/{{PROJECT_ID}}/locations/{{CES_LOCATION}}/apps/{{CES_APP_ID}}) (`🛠 Build` tab) | *No action needed — inspect canvas* | Root agent **`Cymbal Plant Store Concierge`** branches into **2 sub-agents**: **`Plant Care and Multimodal Diagnostics`** (used in our live demo) and **`Commercial Plant Leasing`** (demonstrating multi-branch specialist routing). |
| **1.2** | Right-hand toolbar &rarr; `{}` **Variables** | Click **`customer_id`** | Declared `STRING` session variable passed from any frontend channel to identify the signed-in shopper. |
| **1.3** | Main card **`Cymbal Plant Store Concierge`** &rarr; **Tools** | Click **`get_customer_profile`** | Inline Python tool returning shopper tier, past orders (`#ORD-8842`), and custom notes (Maya's indoor cat **Mochi** — strictly ASPCA pet-safe plants). Also note `lookup_plant_catalog` and `escalate_to_specialist`. |
| **1.4** | Main card &rarr; **Widgets**, **Guardrails**, **Callbacks** | Click each badge on the main agent card | • **Widgets (`order_summary_widget`)**: Configured `ORDER_SUMMARY` UI widget.<br>• **Guardrails (`Retail Scope and Pet Veterinary Safety`)**: Blocks veterinary dosing advice & unauthorized promo hacks.<br>• **Callbacks (`Callbacks (1)`)**: `beforeAgentCallback` auto-defaulting `customer_id="maya_lin"` when testing in Preview. |

![Stage 1A: CXAS Build Canvas & Preview Agent](screenshots/01_cxas_build_annotated.png)

### 1B. Preview Agent, Evaluations & Monitoring

| Step | Where to Go | What to Do | What to Notice |
| :---: | :--- | :--- | :--- |
| **1.5** | Left pane **`Preview agent`** on the `🛠 Build` tab | Type: `Hi! What low-light plant is safe for my living room, and how is my recent order?` *(or test sub-agent routing: `Do you offer office plant leasing?`)* | Thanks to the `beforeAgentCallback`, Preview automatically knows you are **Maya Lin**, calls `get_customer_profile()`, filters out toxic plants for her cat **Mochi**, and cites order **`#ORD-8842`**. |
| **1.6** | Top nav pill &rarr; **`☑ Evaluate`** | Inspect the test cases table & click **`View run history`** | Shows both **Golden** (`Maya Lin — Personalized Pet-Safe Recommendation`, `VIP >$50 Ceramic Planter Escalation`) and **Scenario** (`Cat Owner Asking About Toxic Monstera`) evaluations plus completed run scores. |
| **1.7** | Top nav pill &rarr; **`📈 Monitor`** | *No action needed — inspect charts* | Displays populated **`Total sessions`**, **`Turns per session`**, **`Deflection rate`**, **`Resolution rate`**, and **`Subagent`** breakdown from pre-run multi-persona traffic. |

![Stage 1B: CXAS Evaluate & Monitor Views](screenshots/02_cxas_eval_monitor_annotated.png)

---

## 🌿 Stage 2: Transition from Internal CXAS Platform &rarr; User-Facing Plant Store Website

Now step into the end-customer's shoes: the exact CXAS agent we just inspected is live inside the **Cymbal Plant Store** e-commerce website.

| Step | Where to Go | What to Do | What to Notice |
| :---: | :--- | :--- | :--- |
| **2.1** | Open **App 1**: [Cymbal Plant Store]({{STOREFRONT_URL}}) | Browse the storefront & check **`Signed in as:`** in the top bar | Realistic plant shopping grid (showing ASPCA Pet-Safe vs. Toxic tags); **`Maya Lin (Gold Member)`** is signed in (click `↻ Reset Chat` if needed). Look at the green leaf **tab favicon**. |
| **2.2** | Bottom-right chat popup **`Cymbal Botanical Concierge`** | Click **`⤢ Expand`** in the chat popup header | Side chat smoothly expands across the page into a 2-column concierge workspace: **Left** = Maya's Profile + Past Orders (`#ORD-8842`); **Right** = Live Chat + quick prompt chips. |
| **2.3** | Expanded chat &rarr; Quick Chip **`1️⃣`** | Click **`1️⃣ Personalized Plant Recommendation + Order Check`** | 1) Animated **`Botanical Concierge is thinking...` spinner** appears while CXAS reasons.<br>2) **`🤖 CymAI — AI Assistant`** greets **Maya** (*"Hi! This is CymAI, your AI assistant."*), protects her cat **Mochi** with 100% pet-safe picks (*Cast Iron Plant*, *Parlor Palm*), checks `#ORD-8842`, and displays green `⚙ get_customer_profile()` + `⚙ lookup_plant_catalog()` badges. |

### 🚨 Stage 2 Final Step — Escalation to Human Specialist

| Step | Where to Go | What to Do | What to Notice |
| :---: | :--- | :--- | :--- |
| **2.4** | Expanded chat &rarr; Amber Chip **`📎 2️⃣`** | Click **`📎 2️⃣ Attach Damaged Leaf Photo + Request Escalation / Replacement`** | 1) Sends the smartphone photo of Maya's cold-damaged *Calathea Orbifolia* in its white ceramic pot.<br>2) **CymAI** visually diagnoses **Cold-Weather Transit Shock**, sees `#ORD-8842` is **$68** (>$50 bot limit) with a ceramic pot retention request, fires `⚙ escalate_to_specialist()`, and displays **`⚡ Zero-Drop Handover initiated`** (`● Live Specialist Connected`). |

![Stage 2: User-Facing Plant Store Website & Expandable Concierge](screenshots/03_storefront_v2_annotated.png)

---

## ⚙️ Stage 3: Internal Contact Center AI Config — Google Cloud Agent Assist Console

Before answering Maya as a human representative, peek briefly at the Google Cloud Agent Assist configuration powering the contact center copilot.

| Step | Where to Go | What to Do | What to Notice |
| :---: | :--- | :--- | :--- |
| **3.1** | [Agent Assist Conversation Profiles](https://agentassist.cloud.google.com/projects/{{PROJECT_ID}}/locations/{{AGENT_ASSIST_LOCATION}}/conversation-profiles) | Click **`Cymbal Plant Store Specialist Assist`** (`{{CONVERSATION_PROFILE_ID}}`) | *No edits needed* — shows live `Conversation summarization` bound to the active contact center profile. |
| **3.2** | Left nav &rarr; **Knowledge bases** & **Generators** | Inspect **`Cymbal Plant Store VIP Policies`** (`{{KNOWLEDGE_BASE_ID}}`) & **`Cymbal Dynamic VIP Policy Copilot`** | *No edits needed* — shows the uploaded 5-section policy guide (*VIP Cold-Shock Override*, *72h Heat Pack Pet Safety*, *Species Swap Store Credit Math*, *Address Redirect*) and LLM Generator. |

![Stage 3: Agent Assist Conversation Profile & Knowledge Base](screenshots/05_agent_assist_annotated.png)

---

## 🎧 Stage 4: Live Customer Call Center Desktop — Zero-Drop Handover & Dynamic Context

Switch to the human specialist's screen (**John Doe, Cymbal Customer Care**) to see how every detail from Stage 2 flowed over automatically—and how approvals and new customer questions dynamically update both the guidance cards and the handover summary in real time.

| Step | Where to Go | What to Do | What to Notice |
| :---: | :--- | :--- | :--- |
| **4.1** | Open **App 2**: [Call Center Specialist Desktop]({{AGENT_DESKTOP_URL}}) | *No action needed — inspect all 3 columns* (note the blue headset **tab favicon**) | • **Left (`Customer Context`)**: `● Live Escalation`, Maya's Gold profile, cat **Mochi** alert, `#ORD-8842`, and the **attached damaged leaf photo**.<br>• **Center (`Unified Stream`)**: Complete prior **`🤖 CymAI — AI Assistant`** conversation, rendered with Markdown formatting.<br>• **Right (`Dynamic Agent Assist`)**: three scrollable widgets: **`📝 Conversation summary so far`** (3 to 5 bullets), **`📚 Knowledge base context for this question`** (what the customer is asking, the matched policy section, and the facts that answer it), and **`💬 Suggested reply`** (formatted reply plus the insert button). A `Live` tag means the widgets came from the Agent Assist generator; `Offline fallback` means they were built from the transcript and policy file. |
| **4.2** | **App 2** Right Column &rarr; **`✨ Insert reply into composer`** | Click **`✨ Insert reply into composer`**, then click **`Send Specialist Reply`** | The reply opens with *"Hi Maya, this is John Doe from Cymbal Customer Care!"* and is sent under the **`👨‍💼 John Doe — Cymbal Customer Care (Human Specialist)`** label. The message appears straight away; about 10 seconds later the summary widget lists the replacement, planter retention and **$15** credit as things John has already confirmed. |
| **4.3** | Briefly return to **App 1 ([Storefront]({{STOREFRONT_URL}}))** | See John's formatted reply in Maya's chat, then click **`💬 Follow-Up for Specialist: Is the 72h heat pack safe for Mochi, or can I swap for a Cast Iron Plant?`** *(or type any custom question)* and flip back to **App 2** | Maya's question lands in the center stream, and about 10 seconds later all three widgets refresh: the summary adds the new question, the knowledge base widget switches to **Sections 2 and 3** (heat pack ingredients, **$68 &rarr; $46** Cast Iron swap, **$37** total credit), and a new reply is drafted. Insert and send it. |
| **4.4** | **App 1**, then **App 2** | Click the second chip **`💬 Follow-Up 2 for Specialist: Take the Cast Iron swap. Ship to my office, or hold until it warms up?`**, flip back to **App 2**, insert and send the reply | The knowledge base widget switches to **Section 4** (alternate address at **$0** surcharge, or a **Weather-Hold** of up to **14 days**), and the summary now reads as the full story: damage report, approval, swap, shipping choice. |
| **4.5** | **App 2** Bottom Bar &rarr; **`✓ Resolve & Send to CX Insights`** | Click **`✓ Resolve & Send to CX Insights`** | Green **`✅ Exported to Google Cloud CX Insights!`** card appears in the right pane with a direct deep link to the newly uploaded & analyzed conversation. |

![Stage 4: Call Center Specialist Desktop & Dynamic Agent Assist](screenshots/04_agent_desktop_v2_annotated.png)

---

## 📊 Stage 5: Operations Analytics — Google Cloud CX Insights Dashboard

Close the loop from the supervisor and operations leader perspective inside Google Cloud Conversational Insights.

| Step | Where to Go | What to Do | What to Notice |
| :---: | :--- | :--- | :--- |
| **5.1** | Click **`Open Conversation in CX Insights ↗`** on App 2 *(or open [CX Insights Console](https://ccai.cloud.google.com/insights/projects/{{PROJECT_ID}}/locations/{{INSIGHTS_LOCATION}}/conversations))* | Inspect Maya's live exported conversation (`live-webinar-...`) | Shows the combined **CymAI + John Doe (Human Specialist)** transcript, turn-by-turn **Customer Sentiment** (shifting from negative on the cold-damaged arrival to positive after the VIP resolution), and **AI Wrap-Up Summary**. |
| **5.2** | Left nav &rarr; **Conversations** list | Browse the **25+ pre-seeded Plant Store conversations** (`conv-cold-*`, `conv-pet-*`, `conv-care-*`) | All conversations carry current UTC timestamps so they appear immediately in the default 7-day filter, highlighting portfolio-wide call drivers (*Cold-Weather Transit Damage* across Northern cities vs. *Pet-Safe Consultations*). |
