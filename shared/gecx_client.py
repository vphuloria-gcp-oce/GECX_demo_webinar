"""Shared Google Cloud GECX Client Library (V2 — Dynamic Contextual Handoff).

Implements thread-safe 2LO process singletons (`threading.RLock`) connecting:
  1. CX Agent Studio (ces.googleapis.com) — Multi-agent Plant Store, Personalization,
     Multimodal Leaf Diagnosis, Widget, Guardrail & Callback support
  2. Google Cloud Agent Assist (dialogflow.googleapis.com + Vertex AI Gemini contextual
     grounding) — Zero-Drop Handover, Live Summarization, and Dynamic Per-Turn
     Contextual Info & Reply Cards grounded on `data/plant_store_policies.md`
  3. Google Cloud CX Insights (contactcenterinsights.googleapis.com) — Live Export & Analysis
  4. Stateless Handover Bridge (Cloud Storage JSON object with local fallback)
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import logging
import os
import pathlib
import re
import subprocess
import threading
import time
import uuid
from typing import Any

# Prevent corporate Context-Aware mTLS / ECP proxy & macOS GCE metadata hangs locally only
# (Never override mTLS transport inside Cloud Run / Agent Identity containers — see Iter 13)
if not os.environ.get("K_SERVICE"):
    os.environ.setdefault("GOOGLE_API_USE_CLIENT_CERTIFICATE", "false")
    os.environ.setdefault("GOOGLE_API_USE_MTLS_ENDPOINT", "never")
    os.environ.setdefault("CLOUDSDK_CONTEXT_AWARE_USE_CLIENT_CERTIFICATE", "false")
    os.environ.setdefault("CLOUDSDK_CONTEXT_AWARE_USE_ECP_HTTP_PROXY", "false")
    os.environ.setdefault("CLOUDSDK_CONTEXT_AWARE_USE_MTLS_FOR_GRPC", "false")
    os.environ.setdefault("NO_GCE_CHECK", "true")

import certifi
import google.auth
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.cloud import storage
import requests

logger = logging.getLogger("gecx_client")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"

# ------------------------------------------------------------------------------
# 2LO Process Singletons (Guarded by Reentrant Lock `threading.RLock`)
# ------------------------------------------------------------------------------
_LOCK = threading.RLock()
_ADC_CREDS: Any = None
_STORAGE_CLIENT: storage.Client | None = None
_HTTP_SESSION: requests.Session | None = None
_POLICIES_TEXT: str | None = None


def get_http_session() -> requests.Session:
    """Return a shared requests.Session configured with resilient CA bundle."""
    global _HTTP_SESSION
    with _LOCK:
        if _HTTP_SESSION is None:
            session = requests.Session()
            ca_path = certifi.where()
            if os.path.exists(ca_path):
                session.verify = ca_path
            _HTTP_SESSION = session
        return _HTTP_SESSION


def get_bearer_token() -> str:
    """Acquire a Google Cloud OAuth2 bearer token using env/ADC singleton first."""
    env_tok = os.environ.get("CLOUDSDK_AUTH_ACCESS_TOKEN", "").strip()
    if env_tok and not os.environ.get("K_SERVICE"):
        return env_tok

    global _ADC_CREDS
    with _LOCK:
        try:
            if _ADC_CREDS is None:
                _ADC_CREDS, _ = google.auth.default(
                    scopes=["https://www.googleapis.com/auth/cloud-platform"]
                )
            if not _ADC_CREDS.valid or _ADC_CREDS.expired or not _ADC_CREDS.token:
                _ADC_CREDS.refresh(GoogleAuthRequest(session=get_http_session()))
            if _ADC_CREDS.token:
                return str(_ADC_CREDS.token)
        except Exception as exc:
            logger.warning("ADC default token refresh fallback triggered: %s", exc)

    for cmd in (
        ["gcloud", "auth", "application-default", "print-access-token"],
        ["gcloud", "auth", "print-access-token"],
    ):
        try:
            out = subprocess.check_output(cmd, text=True, stderr=subprocess.DEVNULL).strip()
            if out:
                return out
        except Exception:
            continue
    raise RuntimeError("Unable to acquire Google Cloud access token via ADC or gcloud.")


def get_storage_client(project_id: str) -> storage.Client:
    """Return a process-singleton Cloud Storage client."""
    global _STORAGE_CLIENT
    with _LOCK:
        if _STORAGE_CLIENT is None:
            _STORAGE_CLIENT = storage.Client(project=project_id)
        return _STORAGE_CLIENT


def load_policies_markdown() -> str:
    global _POLICIES_TEXT
    with _LOCK:
        if _POLICIES_TEXT is None:
            _POLICIES_TEXT = (DATA_DIR / "plant_store_policies.md").read_text()
        return _POLICIES_TEXT


def _extract_json_object(raw: str) -> str:
    """Return the outermost {...} span of a model response, dropping any markdown fences around it."""
    start, end = raw.find("{"), raw.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object in generator response")
    return raw[start : end + 1]


def _as_str_list(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [str(v).strip() for v in value if str(v).strip()]


def _clip_plain(text: str, limit: int = 120) -> str:
    """Flatten Markdown and whitespace, then truncate for use inside a one-line quote."""
    flat = re.sub(r"\s+", " ", re.sub(r"[*_`#>]", "", text or "")).strip()
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


_STOPWORDS = {"that", "this", "with", "from", "have", "your", "could", "would", "there", "their", "about", "instead"}


def _keywords(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", (text or "").lower()) if w not in _STOPWORDS}


def _match_policy_facts(question: str, max_facts: int = 4) -> tuple[str, list[str]]:
    """Pick the policy-file lines that share the most keywords with the customer question."""
    sections: list[dict[str, Any]] = []
    for line in load_policies_markdown().splitlines():
        if line.startswith("## "):
            sections.append({"title": line[3:].strip(), "facts": []})
        elif sections:
            match = re.match(r"^(?:[-*]|\d+\.)\s+(.*)$", line.strip())
            if match and not match.group(1).rstrip("*").rstrip().endswith(":"):
                sections[-1]["facts"].append(match.group(1).strip())
    if not sections:
        return "Cymbal Plant Store policies", []

    asked = _keywords(question)

    def section_score(sec: dict[str, Any]) -> int:
        return len(asked & _keywords(sec["title"] + " " + " ".join(sec["facts"])))

    ranked = sorted(sections, key=section_score, reverse=True)
    top = [ranked[0]]
    if len(ranked) > 1 and section_score(ranked[0]) and section_score(ranked[1]) >= 0.6 * section_score(ranked[0]):
        top.append(ranked[1])

    candidates = [fact for sec in top for fact in sec["facts"]]
    best = sorted(candidates, key=lambda fact: len(asked & _keywords(fact)), reverse=True)[:max_facts]
    facts = [fact for fact in candidates if fact in best]
    return " + ".join(sec["title"] for sec in top), facts


# ------------------------------------------------------------------------------
# Configuration & Reusable Story Assets Loader
# ------------------------------------------------------------------------------
class GECXConfig:
    def __init__(self) -> None:
        self.project_id = os.environ.get("GCP_PROJECT_ID") or os.environ.get("PROJECT_ID", "")
        self.region = os.environ.get("REGION", "us-central1")
        self.ces_location = os.environ.get("CES_LOCATION", "us")
        self.ces_app_id = os.environ.get("CES_APP_ID", "")
        self.agent_assist_location = os.environ.get("AGENT_ASSIST_LOCATION", "global")
        self.conversation_profile_id = os.environ.get("CONVERSATION_PROFILE_ID", "")
        self.insights_location = os.environ.get("INSIGHTS_LOCATION", "us-central1")
        self.bucket_name = os.environ.get("BUCKET_NAME", "")
        self.agent_desktop_url = os.environ.get("AGENT_DESKTOP_URL", "")
        self.storefront_url = os.environ.get("STOREFRONT_URL", "")


def load_customers() -> dict[str, dict[str, Any]]:
    path = DATA_DIR / "customers.json"
    return json.loads(path.read_text())


def load_damaged_leaf_bytes() -> bytes:
    path = DATA_DIR / "damaged_calathea_leaf.jpg"
    return path.read_bytes()


# ------------------------------------------------------------------------------
# Stateless GCS JSON Handover Bridge (Zero-Database Synchronization)
# ------------------------------------------------------------------------------
class HandoverStore:
    """Synchronizes active demo conversation state between App 1 and App 2 via GCS."""

    BLOB_PATH = "live/active_handover.json"

    def __init__(self, cfg: GECXConfig) -> None:
        self.cfg = cfg
        self.local_path = REPO_ROOT / ".local_state" / "active_handover.json"

    def _default_state(self, customer_id: str = "maya_lin") -> dict[str, Any]:
        customers = load_customers()
        profile = customers.get(customer_id) or next(iter(customers.values()))
        return {
            "session_id": f"webinar-{uuid.uuid4().hex[:8]}",
            "ces_session_id": f"ces-{uuid.uuid4().hex[:10]}",
            "status": "BOT_ACTIVE",  # BOT_ACTIVE | ESCALATED | RESOLVED
            "customer_id": profile["customer_id"],
            "customer_profile": profile,
            "attached_photo": False,
            "escalation_reason": "",
            "aa_initialized": False,
            "aa_conversation_name": "",
            "aa_participants": {},
            "aa_summary": None,
            "aa_suggestions": [],
            "aa_active_intent": "",
            "aa_panel": None,
            "insights_result": None,
            "messages": [],
            "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        }

    def load(self) -> dict[str, Any]:
        if self.cfg.bucket_name and self.cfg.project_id:
            try:
                client = get_storage_client(self.cfg.project_id)
                bucket = client.bucket(self.cfg.bucket_name)
                blob = bucket.blob(self.BLOB_PATH)
                if blob.exists():
                    return json.loads(blob.download_as_text())
            except Exception as exc:
                logger.warning("GCS state read fallback: %s", exc)

        if self.local_path.exists():
            return json.loads(self.local_path.read_text())
        return self._default_state()

    def save(self, state: dict[str, Any]) -> dict[str, Any]:
        state["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
        payload = json.dumps(state, indent=2)
        if self.cfg.bucket_name and self.cfg.project_id:
            try:
                client = get_storage_client(self.cfg.project_id)
                bucket = client.bucket(self.cfg.bucket_name)
                blob = bucket.blob(self.BLOB_PATH)
                blob.cache_control = "no-store"
                blob.upload_from_string(payload, content_type="application/json")
                return state
            except Exception as exc:
                logger.warning("GCS state write fallback: %s", exc)

        self.local_path.parent.mkdir(parents=True, exist_ok=True)
        self.local_path.write_text(payload)
        return state

    def reset(self, customer_id: str = "maya_lin") -> dict[str, Any]:
        fresh = self._default_state(customer_id=customer_id)
        return self.save(fresh)


# ------------------------------------------------------------------------------
# 1. CX Agent Studio Client (ces.googleapis.com)
# ------------------------------------------------------------------------------
class CESClient:
    """Client for Google Cloud CX Agent Studio (Customer Engagement Suite API)."""

    def __init__(self, cfg: GECXConfig) -> None:
        self.cfg = cfg

    def run_turn(
        self,
        session_id: str,
        customer_id: str,
        text: str,
        attach_leaf_photo: bool = False,
    ) -> dict[str, Any]:
        """Execute a live turn against CX Agent Studio runSession."""
        token = get_bearer_token()
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "x-goog-user-project": self.cfg.project_id,
        }

        app_path = (
            f"projects/{self.cfg.project_id}/locations/{self.cfg.ces_location}"
            f"/apps/{self.cfg.ces_app_id}"
        )
        session_path = f"{app_path}/sessions/{session_id}"

        inputs: list[dict[str, Any]] = [
            {"variables": {"customer_id": customer_id}},
        ]
        if attach_leaf_photo:
            img_b64 = base64.b64encode(load_damaged_leaf_bytes()).decode("ascii")
            inputs.append(
                {
                    "image": {
                        "mimeType": "image/jpeg",
                        "altText": "Customer photo of Calathea Orbifolia with brown cold-damaged leaf margins in white ceramic pot",
                        "data": img_b64,
                    }
                }
            )
        if text:
            inputs.append({"text": text})

        body = {
            "config": {
                "timeZone": "America/Los_Angeles",
            },
            "inputs": inputs,
        }

        last_err = ""
        for api_ver in ("v1beta", "v1"):
            url = f"https://ces.googleapis.com/{api_ver}/{session_path}:runSession"
            resp = get_http_session().post(url, headers=headers, json=body, timeout=45)
            if resp.status_code == 200:
                return self._parse_response(resp.json())
            last_err = f"HTTP {resp.status_code}: {resp.text[:500]}"

        raise RuntimeError(f"CES runSession failed: {last_err}")

    @staticmethod
    def _parse_response(data: dict[str, Any]) -> dict[str, Any]:
        texts: list[str] = []
        tool_calls: list[str] = []
        widget_payload: dict[str, Any] | None = None
        escalated = False

        for out in data.get("outputs", []):
            if "text" in out and out["text"]:
                texts.append(out["text"])
            if "payload" in out and out["payload"]:
                widget_payload = out["payload"]
            if "toolCalls" in out:
                for tc in out["toolCalls"].get("toolCalls", []):
                    tname = tc.get("tool") or tc.get("displayName") or tc.get("id") or "tool"
                    clean_t = str(tname).split("/")[-1]
                    if clean_t not in tool_calls:
                        tool_calls.append(clean_t)
            if "toolCall" in out:
                tc = out["toolCall"]
                tname = tc.get("tool") or tc.get("displayName") or "tool"
                clean_t = str(tname).split("/")[-1]
                if clean_t not in tool_calls:
                    tool_calls.append(clean_t)
            if "diagnosticInfo" in out:
                diag_str = json.dumps(out["diagnosticInfo"])
                if "end_session" in diag_str or "session_escalated" in diag_str:
                    escalated = True
            if "sessionEnded" in out or "endSession" in out:
                escalated = True

        raw_dump = json.dumps(data)
        for known_tool in (
            "get_customer_profile",
            "lookup_plant_catalog",
            "escalate_to_specialist",
            "order-summary-widget",
            "order_summary_widget",
        ):
            if known_tool in raw_dump and known_tool.replace("-", "_") not in tool_calls:
                tool_calls.append(known_tool.replace("-", "_"))
        if "escalate_to_specialist" in tool_calls or "[ESCALATE_TO_HUMAN]" in raw_dump:
            escalated = True

        combined_text = "\n\n".join(texts).replace("[ESCALATE_TO_HUMAN]", "").strip()
        if not combined_text and escalated:
            combined_text = (
                "I've documented your cold-damaged Calathea Orbifolia and ceramic planter request, "
                "and I'm connecting you right now to a live Plant Care Specialist with your full conversation history!"
            )

        return {
            "reply": combined_text,
            "tool_calls": tool_calls,
            "widget": widget_payload,
            "escalated": escalated,
            "raw": data,
        }


# ------------------------------------------------------------------------------
# 2. Dialogflow Agent Assist + Dynamic Contextual Copilot Client
# ------------------------------------------------------------------------------
class AgentAssistClient:
    """Orchestrates Zero-Drop Handover, Dialogflow Summarization, and Dynamic Contextual Guidance."""

    def __init__(self, cfg: GECXConfig) -> None:
        self.cfg = cfg

    def _base_url(self) -> str:
        loc = self.cfg.agent_assist_location
        if loc == "global":
            return "https://dialogflow.googleapis.com/v2beta1"
        return f"https://{loc}-dialogflow.googleapis.com/v2beta1"

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {get_bearer_token()}",
            "Content-Type": "application/json",
            "x-goog-user-project": self.cfg.project_id,
        }

    def initialize_handover(
        self,
        messages: list[dict[str, Any]],
        customer_profile: dict[str, Any],
    ) -> dict[str, Any]:
        """Create Dialogflow Conversation, replay prior CES turns, and generate Dynamic Context Cards."""
        base = self._base_url()
        headers = self._headers()
        parent = f"projects/{self.cfg.project_id}/locations/{self.cfg.agent_assist_location}"
        profile_name = (
            self.cfg.conversation_profile_id
            if self.cfg.conversation_profile_id.startswith("projects/")
            else f"{parent}/conversationProfiles/{self.cfg.conversation_profile_id}"
        )

        # 1. Create Dialogflow Conversation
        conv_resp = get_http_session().post(
            f"{base}/{parent}/conversations",
            headers=headers,
            json={"conversationProfile": profile_name},
            timeout=25,
        )
        conv_resp.raise_for_status()
        conv_name = conv_resp.json()["name"]

        # 2. Create Participants (END_USER & HUMAN_AGENT)
        participants: dict[str, str] = {}
        for role in ("END_USER", "HUMAN_AGENT"):
            p_resp = get_http_session().post(
                f"{base}/{conv_name}/participants",
                headers=headers,
                json={"role": role},
                timeout=20,
            )
            p_resp.raise_for_status()
            participants[role] = p_resp.json()["name"]

        # 3. Replay all prior Customer + CES Bot messages into Dialogflow via analyzeContent
        df_suggestions: list[dict[str, Any]] = []
        for msg in messages:
            sender = msg.get("sender", "")
            text = (msg.get("text") or "").strip()
            if not text or sender == "SYSTEM":
                continue
            target_p = participants["END_USER"] if sender == "CUSTOMER" else participants["HUMAN_AGENT"]
            prefix = "[CX Agent Studio Bot]: " if sender == "BOT" else ""
            ac_resp = get_http_session().post(
                f"{base}/{target_p}:analyzeContent",
                headers=headers,
                json={
                    "textInput": {
                        "text": f"{prefix}{text}",
                        "languageCode": "en-US",
                    }
                },
                timeout=25,
            )
            if ac_resp.status_code == 200:
                extracted = self._extract_df_suggestions(ac_resp.json())
                if extracted:
                    df_suggestions = extracted

        # 4. Build the three specialist widgets (summary so far, knowledge base context, suggested reply)
        panel = self.build_assist_panel(messages, customer_profile, df_suggestions)

        return {
            "conversation_name": conv_name,
            "participants": participants,
            "panel": panel,
            **self.panel_to_legacy(panel),
        }

    def record_turn_and_suggest(
        self,
        conv_name: str,
        participants: dict[str, str],
        sender: str,
        text: str,
        messages: list[dict[str, Any]],
        customer_profile: dict[str, Any],
    ) -> dict[str, Any]:
        """Log a live post-handover turn in Dialogflow, then rebuild the three Agent Assist widgets."""
        role_key = "END_USER" if sender == "CUSTOMER" else "HUMAN_AGENT"
        participant_name = participants.get(role_key, "")
        df_suggestions: list[dict[str, Any]] = []

        if conv_name and participant_name and text.strip():
            try:
                ac_resp = get_http_session().post(
                    f"{self._base_url()}/{participant_name}:analyzeContent",
                    headers=self._headers(),
                    json={"textInput": {"text": text.strip(), "languageCode": "en-US"}},
                    timeout=25,
                )
                if ac_resp.status_code == 200:
                    df_suggestions = self._extract_df_suggestions(ac_resp.json())
            except Exception as exc:
                logger.warning("analyzeContent turn logging skipped: %s", exc)

        panel = self.build_assist_panel(messages, customer_profile, df_suggestions)
        return {"panel": panel, **self.panel_to_legacy(panel)}

    def build_assist_panel(
        self,
        messages: list[dict[str, Any]],
        customer_profile: dict[str, Any],
        df_suggestions: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Build the three specialist widgets from one Agent Assist generator call.

        Returns the conversation summary so far, the knowledge base facts that answer the
        latest customer message, and a Markdown reply the specialist can send. Falls back
        to a transcript-and-policy-file panel (labelled as such) if the generator is unavailable.
        """
        convo = [
            m for m in messages if m.get("sender") != "SYSTEM" and (m.get("text") or "").strip()
        ]
        customer_turns = [m["text"].strip() for m in convo if m.get("sender") == "CUSTOMER"]
        latest_customer_ask = customer_turns[-1] if customer_turns else ""
        has_human_reply = any(m.get("sender") == "HUMAN_AGENT" for m in convo)
        last_sender = convo[-1].get("sender", "") if convo else ""
        first_name = (customer_profile.get("name") or "there").split()[0]
        kb_articles = [
            {"title": c.get("title", ""), "snippet": c.get("snippet", "")}
            for c in (df_suggestions or [])
            if c.get("type") == "Knowledge Base Match" and c.get("snippet")
        ][:1]

        if not has_human_reply:
            state_line = (
                "John has not replied to the customer yet. The suggested reply must open with "
                f"'Hi {first_name}, this is John Doe from Cymbal Customer Care!' and confirm he already has "
                "the full chat and any photo, so the customer does not need to repeat anything."
            )
        elif last_sender == "CUSTOMER":
            state_line = (
                "John has already introduced himself earlier in the chat. Do not re-introduce him. "
                "The suggested reply must answer the latest customer message."
            )
        else:
            state_line = (
                "John has already answered the latest customer message. Keep kb_facts on the same topic, and make "
                "suggested_reply a short check-in of at most two sentences that confirms the next step."
            )

        prompt = (
            "You are Google Cloud Agent Assist on the Cymbal Plant Store Contact Center Specialist Desktop.\n"
            "The human specialist is John Doe (Cymbal Customer Care). CymAI is the AI assistant that handled the chat "
            "before the handover. Use ONLY the customer profile, knowledge base and transcript below.\n\n"
            f"CUSTOMER PROFILE:\n{json.dumps(customer_profile, indent=2)}\n\n"
            f"KNOWLEDGE BASE:\n{load_policies_markdown()}\n\n"
            "CONVERSATION TRANSCRIPT:\n${parameter:transcript}\n\n"
            f"LATEST CUSTOMER MESSAGE:\n{latest_customer_ask}\n\n"
            f"CURRENT STATE:\n{state_line}\n\n"
            "Return ONLY raw valid JSON (no markdown fences) with exactly these keys:\n"
            "{\n"
            '  "active_intent": "5 to 10 word label for what the customer wants right now",\n'
            '  "summary_points": ["3 to 5 bullets, at most 22 words each, in chronological order: what the customer '
            "asked, what CymAI did, what John has already approved or answered, and the question that is still open. "
            'Never describe something John has already done as pending."],\n'
            '  "kb_section": "Number and title of the knowledge base section(s) that answer the latest customer message",\n'
            '  "kb_facts": ["3 to 5 facts, at most 24 words each, taken from the knowledge base, that John needs to '
            "answer the latest customer message. Use the exact prices, credits and limits, and wrap each key figure "
            'in **double asterisks**."],\n'
            '  "suggested_reply": "The reply John can send, written in Markdown and under 110 words: one greeting line, '
            "a blank line, 2 to 4 bullets starting with '- ' that use **bold** for key terms, a blank line, then one "
            'closing question or next step."\n'
            "}"
        )

        speaker_names = {
            "CUSTOMER": "Customer",
            "BOT": "CymAI (AI assistant)",
            "HUMAN_AGENT": "John Doe (human specialist)",
        }
        msg_entries = [
            {
                "role": "END_USER" if m.get("sender") == "CUSTOMER" else "HUMAN_AGENT",
                "text": f"[{speaker_names.get(m.get('sender', ''), 'Agent')}]: {m['text'].strip()}",
                "languageCode": "en-US",
            }
            for m in convo[-20:]
        ]

        parent = f"projects/{self.cfg.project_id}/locations/{self.cfg.agent_assist_location}"
        # In testing the generator intermittently returned a response with no JSON object in it,
        # so make two attempts before using the offline fallback.
        for attempt in (1, 2):
            raw = ""
            try:
                resp = get_http_session().post(
                    f"{self._base_url()}/{parent}/statelessSuggestion:generate",
                    headers=self._headers(),
                    json={
                        "generator": {
                            "freeFormContext": {"text": prompt},
                            "publishedModel": "gemini-2.5-flash",
                            "inferenceParameter": {"maxOutputTokens": 4096, "temperature": 0.2},
                            "triggerEvent": "MANUAL_CALL",
                        },
                        "conversationContext": {"messageEntries": msg_entries},
                        "triggerEvents": ["MANUAL_CALL"],
                    },
                    timeout=30,
                )
                if resp.status_code != 200:
                    logger.warning(
                        "statelessSuggestion:generate attempt %s returned %s: %s",
                        attempt,
                        resp.status_code,
                        resp.text[:240],
                    )
                    continue
                raw = (
                    resp.json()
                    .get("generatorSuggestion", {})
                    .get("freeFormSuggestion", {})
                    .get("response", "")
                )
                parsed = json.loads(_extract_json_object(raw))
                points = _as_str_list(parsed.get("summary_points"))
                facts = _as_str_list(parsed.get("kb_facts"))
                reply = str(parsed.get("suggested_reply") or "").strip()
                if points and facts and reply:
                    return {
                        "source": "live",
                        "source_label": "Agent Assist generator (gemini-2.5-flash)",
                        "active_intent": str(parsed.get("active_intent") or "").strip(),
                        "summary_points": points[:5],
                        "kb_section": " + ".join(
                            _as_str_list(str(parsed.get("kb_section") or "Cymbal Plant Store policies").splitlines())
                        ),
                        "kb_facts": facts[:5],
                        "kb_articles": kb_articles,
                        "suggested_reply": reply,
                    }
                logger.warning(
                    "Agent Assist generator attempt %s returned an incomplete panel: %s", attempt, raw[:240]
                )
            except Exception as exc:
                logger.warning(
                    "Agent Assist panel generator attempt %s failed: %s (response chars=%s, starts=%r)",
                    attempt,
                    exc,
                    len(raw),
                    raw[:160],
                )

        return self._fallback_panel(convo, customer_profile, kb_articles)

    @staticmethod
    def _fallback_panel(
        convo: list[dict[str, Any]],
        customer_profile: dict[str, Any],
        kb_articles: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Panel built without the generator: quotes from the transcript plus matching policy-file lines."""
        customer_turns = [m["text"] for m in convo if m.get("sender") == "CUSTOMER"]
        human_turns = [m["text"] for m in convo if m.get("sender") == "HUMAN_AGENT"]
        has_bot = any(m.get("sender") == "BOT" for m in convo)
        latest_ask = customer_turns[-1] if customer_turns else ""
        first_name = (customer_profile.get("name") or "there").split()[0]

        points: list[str] = []
        if customer_turns:
            points.append(f'Customer first asked: "{_clip_plain(customer_turns[0])}"')
        if has_bot:
            points.append("CymAI (AI assistant) handled the opening turns and handed the chat to a human specialist.")
        if human_turns:
            points.append(f'John last replied: "{_clip_plain(human_turns[-1])}"')
        if len(customer_turns) > 1:
            points.append(f'Latest customer message: "{_clip_plain(latest_ask)}"')

        section_title, facts = _match_policy_facts(latest_ask)
        greeting = (
            f"Thanks for checking, {first_name}!"
            if human_turns
            else f"Hi {first_name}, this is John Doe from Cymbal Customer Care! I have your full chat right here."
        )
        reply_lines = [greeting, ""] + [f"- {fact}" for fact in facts[:3]] + ["", "Would you like me to go ahead with that?"]

        return {
            "source": "fallback",
            "source_label": "Offline fallback (transcript + policy file, no generator)",
            "active_intent": _clip_plain(latest_ask, 70),
            "summary_points": points,
            "kb_section": section_title,
            "kb_facts": facts,
            "kb_articles": kb_articles,
            "suggested_reply": "\n".join(reply_lines),
        }

    @staticmethod
    def panel_to_legacy(panel: dict[str, Any]) -> dict[str, Any]:
        """Map the panel onto the older summary / active_intent / suggestions state keys."""
        return {
            "summary": {
                "source": panel["source_label"],
                "sections": {},
                "text": "\n".join(f"- {p}" for p in panel["summary_points"]),
            },
            "active_intent": panel["active_intent"],
            "suggestions": [
                {
                    "type": panel["source_label"],
                    "title": panel["kb_section"],
                    "snippet": " • ".join(panel["kb_facts"]),
                    "suggested_reply": panel["suggested_reply"],
                }
            ],
        }

    @staticmethod
    def _extract_df_suggestions(ac_json: dict[str, Any]) -> list[dict[str, Any]]:
        cards: list[dict[str, Any]] = []
        for res in ac_json.get("humanAgentSuggestionResults", []):
            gen_resp = res.get("generateSuggestionsResponse", {})
            for gen_item in gen_resp.get("generatorSuggestionAnswers", []):
                gen_sug = gen_item.get("generatorSuggestion", {})
                freeform = gen_sug.get("freeFormSuggestion", {}).get("response", "")
                if freeform:
                    cards.append(
                        {
                            "type": "Dialogflow Generator",
                            "title": "Generator Copilot Note",
                            "snippet": freeform,
                            "suggested_reply": "",
                        }
                    )
            art_resp = res.get("suggestArticlesResponse", {})
            for art in art_resp.get("articleAnswers", []):
                snippets = " ".join(art.get("snippets", []))
                if snippets:
                    cards.append(
                        {
                            "type": "Knowledge Base Match",
                            "title": art.get("title") or "Cymbal Policy Reference",
                            "snippet": snippets[:280],
                            "suggested_reply": "",
                        }
                    )
        return cards


# ------------------------------------------------------------------------------
# 3. Conversational Insights Client (contactcenterinsights.googleapis.com)
# ------------------------------------------------------------------------------
class CXInsightsClient:
    """Uploads completed conversations to Google Cloud Conversational Insights and runs AI Analysis."""

    def __init__(self, cfg: GECXConfig) -> None:
        self.cfg = cfg

    def upload_and_analyze(
        self,
        session_id: str,
        messages: list[dict[str, Any]],
        customer_profile: dict[str, Any],
        aa_conversation_name: str = "",
    ) -> dict[str, Any]:
        """Write CHAT JSON to GCS, invoke conversations:upload, and start AI Analysis."""
        if aa_conversation_name:
            try:
                loc = self.cfg.agent_assist_location
                df_base = (
                    "https://dialogflow.googleapis.com/v2beta1"
                    if loc == "global"
                    else f"https://{loc}-dialogflow.googleapis.com/v2beta1"
                )
                get_http_session().post(
                    f"{df_base}/{aa_conversation_name}:complete",
                    headers={
                        "Authorization": f"Bearer {get_bearer_token()}",
                        "Content-Type": "application/json",
                        "x-goog-user-project": self.cfg.project_id,
                    },
                    json={},
                    timeout=15,
                )
            except Exception as exc:
                logger.warning("Non-fatal complete call warning: %s", exc)

        now_dt = dt.datetime.now(dt.timezone.utc)
        start_dt = now_dt - dt.timedelta(seconds=max(len(messages) * 10, 30))
        ts_usec = int(start_dt.timestamp() * 1_000_000)
        entries = []
        for msg in messages:
            sender = msg.get("sender", "")
            text = (msg.get("text") or "").strip()
            if not text or sender == "SYSTEM":
                continue
            role = "CUSTOMER" if sender == "CUSTOMER" else "AGENT"
            entries.append(
                {
                    "role": role,
                    "user_id": 1 if role == "CUSTOMER" else 2,
                    "text": text,
                    "start_timestamp_usec": ts_usec,
                }
            )
            ts_usec += 10_000_000

        conv_id = f"live-{session_id}-{int(time.time())}"
        blob_name = f"transcripts/{conv_id}.json"
        gcs_uri = f"gs://{self.cfg.bucket_name}/{blob_name}"

        storage_client = get_storage_client(self.cfg.project_id)
        bucket = storage_client.bucket(self.cfg.bucket_name)
        bucket.blob(blob_name).upload_from_string(
            json.dumps({"entries": entries}, indent=2), content_type="application/json"
        )

        loc = self.cfg.insights_location
        parent = f"projects/{self.cfg.project_id}/locations/{loc}"
        base_url = "https://contactcenterinsights.googleapis.com/v1"
        headers = {
            "Authorization": f"Bearer {get_bearer_token()}",
            "Content-Type": "application/json",
            "x-goog-user-project": self.cfg.project_id,
        }

        upload_body = {
            "conversationId": conv_id,
            "conversation": {
                "medium": "CHAT",
                "languageCode": "en-US",
                "agentId": "cymbal-specialist-01",
                "startTime": start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "labels": {
                    "source": "gecx_live_webinar",
                    "customer_tier": customer_profile.get("loyalty_tier", "gold").lower().replace(" ", "_"),
                    "handover": "zero_drop_ces_to_human",
                },
                "dataSource": {
                    "gcsSource": {
                        "transcriptUri": gcs_uri,
                    }
                },
            },
        }

        up_resp = get_http_session().post(
            f"{base_url}/{parent}/conversations:upload",
            headers=headers,
            json=upload_body,
            timeout=30,
        )
        up_resp.raise_for_status()
        op_name = up_resp.json().get("name", "")

        conv_resource_name = f"{parent}/conversations/{conv_id}"
        if op_name:
            for _ in range(25):
                time.sleep(1.5)
                op_r = get_http_session().get(f"{base_url}/{op_name}", headers=headers, timeout=15)
                if op_r.status_code == 200 and op_r.json().get("done"):
                    op_payload = op_r.json()
                    if "error" in op_payload:
                        raise RuntimeError(f"CCAI Insights upload LRO failed: {op_payload['error']}")
                    resp_obj = op_payload.get("response", {})
                    if resp_obj.get("name"):
                        conv_resource_name = resp_obj["name"]
                    break

        analysis_name = ""
        an_resp = get_http_session().post(
            f"{base_url}/{conv_resource_name}/analyses",
            headers=headers,
            json={
                "annotatorSelector": {
                    "runSentimentAnnotator": True,
                    "runSummarizationAnnotator": True,
                    "runEntityAnnotator": True,
                    "runIntentAnnotator": True,
                }
            },
            timeout=25,
        )
        if an_resp.status_code == 200:
            analysis_name = an_resp.json().get("name", "")

        ccai_console_url = (
            f"https://ccai.cloud.google.com/insights/projects/{self.cfg.project_id}"
            f"/locations/{loc}/conversations/{conv_id}"
        )
        gcp_console_url = (
            f"https://console.cloud.google.com/contact-center-insights/conversations"
            f"?project={self.cfg.project_id}"
        )

        return {
            "conversation_id": conv_id,
            "conversation_name": conv_resource_name,
            "gcs_uri": gcs_uri,
            "analysis_operation": analysis_name,
            "ccai_console_url": ccai_console_url,
            "gcp_console_url": gcp_console_url,
        }
