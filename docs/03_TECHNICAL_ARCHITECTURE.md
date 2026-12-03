# 🧠 Technical Architecture & "One-Brain" Zero-Loss Handoff Deep Dive

This document explains the engineering architecture behind the **GECX Combined Demo**—covering how **CX Agent Studio (CXAS)**, **Google Cloud Agent Assist**, and **CX Insights** share context seamlessly without losing customer state, and how dynamic contextual coaching adapts in real time.

> Looking for the step-by-step presenter click script? Open **[`02_DEMO_GUIDE.md`](02_DEMO_GUIDE.md)** (or your auto-generated **`02_DEMO_GUIDE.live.md`**).

---

## 1. End-to-End System Topology & Data Flow

```mermaid
sequenceDiagram
  autonumber
  participant Shopper as Stage 2: Plant Store App<br/>(Cloud Run: gecx-plant-store)
  participant CES as Stage 1: CX Agent Studio<br/>(ces.googleapis.com/v1beta)
  participant State as Stateless Context Bus<br/>(GCS: live/active_handover.json)
  participant Desktop as Stage 4: Call Center App<br/>(Cloud Run: gecx-agent-desktop)
  participant AA as Stage 3: Agent Assist + Generator<br/>(dialogflow.googleapis.com/v2beta1)
  participant Insights as Stage 5: CX Insights<br/>(contactcenterinsights.googleapis.com)

  Shopper->>CES: POST :runSession (variables={customer_id}, text)
  CES->>CES: Run before_agent_callback -> Call get_customer_profile() + lookup_plant_catalog()
  CES-->>Shopper: Personalized pet-safe recommendations + Order #ORD-8842 status
  Shopper->>CES: POST :runSession (image=damaged_calathea_leaf.jpg, text=VIP pot request)
  CES->>CES: Visual cold-shock diagnosis -> Call escalate_to_specialist()
  CES-->>Shopper: Warm handover confirmation + tool telemetry
  Shopper->>State: Persist ESCALATED state (CRM profile + full bot transcript + photo flag)
  Desktop->>State: Poll detects ESCALATED -> Initialize Zero-Drop Handover
  Desktop->>AA: Create Conversation -> Replay prior bot/user turns (:analyzeContent)
  Desktop->>AA: :suggestConversationSummary + statelessSuggestion:generate (gemini-2.5-flash)
  AA-->>Desktop: Handover Summary + Initial VIP Cold-Shock Override Card
  Shopper->>State: Customer sends follow-up question (e.g. Heat pack cat safety / Cast Iron swap)
  Shopper->>AA: POST statelessSuggestion:generate (${parameter:transcript_last_utterance})
  AA-->>State: Update aa_active_intent + Dynamic Swap/Safety Facts + New Draft Reply
  Desktop->>State: Auto-poll renders updated Contextual Card & sends 1-click Specialist Reply
  Desktop->>Insights: Serialize {"entries": [...]} -> conversations:upload + analyses.create
```

> **Note on Google Cloud API Hostnames**: **100% of virtual agents** in this solution run natively on next-generation **CX Agent Studio (`ces.googleapis.com/v1beta`)**—zero legacy Dialogflow CX or Dialogflow ES bots/flows are used. Where `dialogflow.googleapis.com/v2beta1` appears above, it is strictly Google Cloud's underlying REST API hostname that backs **Human Agent Assist** (`agentassist.cloud.google.com`) resources (`ConversationProfiles`, `Participants`, `Summarization`, and `Generators`).

---

## 2. Stage 1 Internals: CX Agent Studio (`ces.googleapis.com`)

Configured idempotently by [`deploy/02_setup_gecx_backends.py`](../deploy/02_setup_gecx_backends.py), the CES application (`cymbal-plant-store`) demonstrates six enterprise agent-building primitives:

### A. Multi-Branch Agent Hierarchy
- **Root Coordinator (`Cymbal Plant Store Concierge`)**: Owns session entry, personalization lookup, and routing.
- **Child Sub-Agent 1 (`Plant Care and Multimodal Diagnostics`)**: Handles visual botany inspection (differentiating cold-weather transit margin browning from root rot) and enforces the **$50 self-service vs. VIP ceramic planter escalation rule**.
- **Child Sub-Agent 2 (`Commercial Plant Leasing`)**: Demonstrates horizontal domain extensibility (handling B2B office plant subscriptions and lobby living walls without bloating the residential concierge prompt).

### B. Session Variable + Inline Python Tool Personalization
- **Variable Declaration**: `customer_id` (`STRING`) is declared in `App.variableDeclarations`. CES ignores undeclared client variables by design so untrusted web payloads cannot inject arbitrary prompt state.
- **Tool Execution (`get_customer_profile`)**: Rather than requiring an external SQL/CRM cluster for demo portability, the CES synchronous Python runtime looks up `maya_lin`, `liam_patel`, or `elena_rostova` directly. In enterprise production, this swaps 1-for-1 with a CES **OpenAPI Tool** or **MCP Server** hitting Salesforce, Shopify, or AlloyDB.
- **Deterministic Safety (`lookup_plant_catalog`)**: Filters `"pet_safe": True` in code so calcium-oxalate plants (*Monstera Deliciosa*, *ZZ Plant*) are deterministically excluded whenever a shopper's profile notes an indoor pet.

### C. Widget, Guardrail & Callback Mechanics
1. **Widget (`order_summary_widget`)**: Uses CES `WidgetTool` (`widgetType: "ORDER_SUMMARY"`) with structured parameters (`order_id`, `item_name`, `status`). The root agent is instructed to always emit a complete natural-language response alongside any widget payload so both rich widget renderers and plain-text channels degrade gracefully.
2. **Guardrail (`Retail Scope and Pet Veterinary Safety`)**: Uses `GuardrailContentFilter` (`WORD_BOUNDARY_STRING_MATCH`) scoped specifically to veterinary medication dosing and competitor promo abuse—avoiding false positives when discussing ASPCA plant toxicity.
3. **Before-Agent Callback (`before_agent_callback(callback_context)`)**: Executes prior to model invocation on `Cymbal Plant Store Concierge`. If an engineer tests in the CXAS **Preview Agent** without manually opening *Session settings* to type `customer_id`, the callback injects `"maya_lin"` automatically.

### D. Native Evaluations (`Golden` + `Scenario`) & Operational Monitoring
- **Golden Evaluations**: Replay deterministic turns asserting both **Tool Invocation Correctness** (`get_customer_profile`, `escalate_to_specialist`) and **Semantic Response Similarity**.
- **Scenario Evaluations**: Run an LLM-simulated shopper with a persona goal (*cat owner asking if Monstera is safe*) evaluated against natural-language rubrics.
- **Monitor Telemetry**: Populated via `runSession` executions across all three customer personas so operational metrics (*Total sessions*, *Turns per session*, *Deflection rate*, and *Subagent breakdown*) appear immediately in the Console.

---

## 3. "One Brain" Zero-Loss Context Handoff (`App 1` &rarr; `App 2`)

Why do traditional chatbot-to-human escalations frustrate customers? Because the bot channel and the contact center desktop operate as **two disconnected brains**—dropping session variables, uploaded media, and bot diagnostic conclusions at the moment of transfer.

In this architecture (`shared/gecx_client.py`):

1. **Unified Session Envelope (`HandoverStore`)**:
   - Both Cloud Run services (`gecx-plant-store` and `gecx-agent-desktop`) share a strongly consistent JSON state envelope in Cloud Storage (`gs://<BUCKET>/live/active_handover.json`, `Cache-Control: no-store`).
   - In production CCaaS deployments (Genesys, Twilio Flex, NICE, or Google CCAI Platform), this exact envelope travels as **SIP UUI / Participant Custom Attributes**. Using GCS eliminates database/Redis setup while keeping both Cloud Run containers 100% stateless.
2. **Dialogflow Transcript Replay (`AgentAssistClient.initialize_handover`)**:
   - When `gecx-agent-desktop` detects `status == "ESCALATED"`, it creates a live Dialogflow `Conversation` (`END_USER` + `HUMAN_AGENT` `Participants`) linked to `ConversationProfile` (`Cymbal Plant Store Specialist Assist`).
   - It immediately **replays every prior customer and CXAS bot message** via `POST .../participants/{id}:analyzeContent` *before* calling `suggestions:suggestConversationSummary`.
   - As a result, Dialogflow's summarization model digests the entire bot interaction—including CXAS's visual cold-shock diagnosis—and presents a structured **Situation / Bot Actions / Action Needed** brief to the human specialist in ~2 seconds.

---

## 4. Dynamic Contextual Agent Assist Engine

Static contact-center battlecards fail the moment a customer asks a nuanced follow-up question mid-conversation (e.g., *"Is the 72-hour heat pack safe if my cat Mochi sniffs the box?"* or *"Can I swap my $68 Calathea for a $46 Cast Iron Plant instead?"*).

Our hybrid pipeline combines **Stage 3 Dialogflow Agent Assist resources** (`ConversationProfile`, `KnowledgeBase`, and `Generator`) with **native Agent Assist LLM generation** (`build_assist_panel` in `shared/gecx_client.py`):

1. **Trigger**: Runs automatically both at initial escalation **and** every time the customer sends a new post-escalation message from `App 1`.
2. **Native Agent Assist Generator (`statelessSuggestion:generate`)**: Invokes `POST https://dialogflow.googleapis.com/v2beta1/projects/{project}/locations/global/statelessSuggestion:generate` (`publishedModel: "gemini-2.5-flash"`, `triggerEvents: ["MANUAL_CALL"]`) injecting `${parameter:transcript}`, `${parameter:transcript_last_utterance}`, customer CRM JSON, and the full 5-section [`data/plant_store_policies.md`](../data/plant_store_policies.md) Knowledge Base—requiring zero separate Vertex AI Model Garden onboarding on fresh sandbox projects.
3. **Structured Output**:
   - `active_intent`: Updates the **`🎯 Live Detected Customer Ask`** banner on the specialist's screen (e.g., *"Heat Pack Cat Safety & Cast Iron Plant Swap Math"*).
   - `contextual_facts`: Extracts the exact matching rules and arithmetic (*0% toxic iron-powder heat pack + $22 swap price difference + $15 VIP Care Credit = $37.00 total credit + keep white ceramic pot*).
   - `suggested_reply`: Produces a warm, 1-click specialist response addressing every part of the customer's latest message.
4. **Topic-Aware Policy Fallback**: If a regional quota hiccup ever occurs, `AgentAssistClient` falls back seamlessly to a topic-aware policy matcher across all 5 policy sections so the specialist UI never renders blank or stale during a live presentation.

---

## 5. Stage 5 Internals: Closing the Feedback Loop in CX Insights

When the specialist clicks **`✓ Resolve & Send to CX Insights`** in `App 2`:
1. `CXInsightsClient.upload_and_analyze()` merges both **CXAS Bot turns** and **Human Specialist turns** into Google Cloud's `JsonConversationInput` wrapper (`{"entries": [{"role": "CUSTOMER"|"AGENT", "user_id": 1|2, "text": "...", "start_timestamp_usec": ...}]}`) in `gs://<BUCKET>/transcripts/live-...json`.
2. Calls `POST https://contactcenterinsights.googleapis.com/v1/projects/{project}/locations/{location}/conversations:upload` with custom labels (`source: gecx_live_webinar`, `handover: zero_drop_ces_to_human`), polls the LRO to verify deserialization succeeded, and triggers `conversations.analyses.create` (`Sentiment`, `Summarization`, `Entity`, and `Intent` annotators).
3. Combined with the **25 deterministic transcripts** seeded by [`deploy/04_seed_insights.py`](../deploy/04_seed_insights.py), supervisors can analyze sentiment recovery trajectories and identify root-cause operational trends (such as winter cold-snap shipping damage) to feed back into Stage 1 CXAS rules.
