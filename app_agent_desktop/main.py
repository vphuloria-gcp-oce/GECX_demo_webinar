"""App 2: Contact Center Representative Desktop (Google Cloud Agent Assist + CX Insights)."""

from __future__ import annotations

import datetime as dt
import pathlib
import sys
import threading
import uuid
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from starlette.requests import Request

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.gecx_client import (  # noqa: E402
    AgentAssistClient,
    CXInsightsClient,
    GECXConfig,
    HandoverStore,
)

app = FastAPI(title="Cymbal Contact Center — Agent Assist Desktop")
templates = Jinja2Templates(directory=str(pathlib.Path(__file__).resolve().parent / "templates"))

cfg = GECXConfig()
store = HandoverStore(cfg)
aa_client = AgentAssistClient(cfg)
insights_client = CXInsightsClient(cfg)

# Ensures overlapping desktop polls start Agent Assist once per instance.
_assist_start_lock = threading.Lock()


class ReplyRequest(BaseModel):
    text: str


@app.get("/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "service": "gecx-agent-desktop",
        "project_id": cfg.project_id,
        "conversation_profile_id": cfg.conversation_profile_id,
    }


@app.get("/assets/damaged_calathea_leaf.jpg")
def leaf_photo() -> FileResponse:
    img_path = REPO_ROOT / "data" / "damaged_calathea_leaf.jpg"
    return FileResponse(img_path, media_type="image/jpeg")


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> Any:
    state = store.load()
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "initial_state": state,
            "project_id": cfg.project_id,
            "insights_location": cfg.insights_location,
            "storefront_url": cfg.storefront_url,
            "insights_overview_url": (
                f"https://ccai.cloud.google.com/insights/projects/{cfg.project_id}"
                f"/locations/{cfg.insights_location}/conversations"
            ),
            "gcp_insights_url": (
                f"https://console.cloud.google.com/contact-center-insights/conversations"
                f"?project={cfg.project_id}"
            ),
        },
    )


def _apply_assist(state: dict[str, Any], result: dict[str, Any]) -> None:
    """Copy an Agent Assist result (panel + legacy keys) onto the shared handover state."""
    state["aa_panel"] = result["panel"]
    state["aa_summary"] = result["summary"]
    state["aa_active_intent"] = result["active_intent"]
    state["aa_suggestions"] = result["suggestions"]


def _panel_only(state: dict[str, Any]) -> dict[str, Any]:
    """Build the panel without touching the Dialogflow conversation."""
    panel = aa_client.build_assist_panel(
        state.get("messages", []), state.get("customer_profile", {})
    )
    return {"panel": panel, **aa_client.panel_to_legacy(panel)}


@app.get("/api/handover/state")
def get_handover_state() -> dict[str, Any]:
    """Return shared state; on the first poll after escalation, start Agent Assist.

    The desktop polls this every ~2 seconds while Agent Assist start-up takes 10-15 seconds,
    so only one request per instance does the start-up, and its result is merged into freshly
    loaded state instead of overwriting messages that arrived in the meantime.
    """
    state = store.load()
    escalated = state.get("status") == "ESCALATED"
    needs_init = escalated and not state.get("aa_initialized")
    needs_panel = escalated and not needs_init and not state.get("aa_panel")
    if not (needs_init or needs_panel) or not _assist_start_lock.acquire(blocking=False):
        return state

    try:
        updates: dict[str, Any] = {}
        if needs_init:
            try:
                result = aa_client.initialize_handover(
                    messages=state.get("messages", []),
                    customer_profile=state.get("customer_profile", {}),
                )
                updates["aa_conversation_name"] = result["conversation_name"]
                updates["aa_participants"] = result["participants"]
            except Exception:
                # Dialogflow conversation setup failed; the widgets can still be built from the transcript.
                result = _panel_only(state)
            updates["aa_initialized"] = True
        else:
            # Session escalated by an older build that did not store the three-widget panel.
            result = _panel_only(state)

        fresh = store.load()
        if fresh.get("session_id") != state.get("session_id") or fresh.get("status") != "ESCALATED":
            return fresh  # session was reset or resolved while Agent Assist was starting
        fresh.update(updates)
        if len(fresh.get("messages", [])) == len(state.get("messages", [])):
            _apply_assist(fresh, result)
        # Otherwise a newer message arrived; its handler (or the next poll) builds the fresher panel.
        return store.save(fresh)
    finally:
        _assist_start_lock.release()


@app.post("/api/agent/refresh_summary")
def refresh_summary() -> dict[str, Any]:
    state = store.load()
    if not state.get("messages"):
        return state
    result = _panel_only(state)
    fresh = store.load()
    if fresh.get("session_id") == state.get("session_id") and len(fresh.get("messages", [])) == len(state["messages"]):
        _apply_assist(fresh, result)
        fresh = store.save(fresh)
    return fresh


@app.post("/api/agent/reply")
def send_agent_reply(req: ReplyRequest) -> dict[str, Any]:
    state = store.load()
    if state.get("status") != "ESCALATED":
        raise HTTPException(status_code=400, detail="No active escalated conversation.")

    msg = {
        "id": f"m-{uuid.uuid4().hex[:8]}",
        "sender": "HUMAN_AGENT",
        "text": req.text.strip(),
        "has_image": False,
        "tool_calls": [],
        "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    state["messages"].append(msg)
    # Save first so the customer sees the reply right away; the generator call below takes several seconds.
    store.save(state)
    message_count = len(state["messages"])

    result = aa_client.record_turn_and_suggest(
        conv_name=state.get("aa_conversation_name", ""),
        participants=state.get("aa_participants", {}),
        sender="HUMAN_AGENT",
        text=req.text.strip(),
        messages=state["messages"],
        customer_profile=state.get("customer_profile", {}),
    )

    # Reload so a customer message that arrived during the generator call is not overwritten.
    # If one did arrive, its own handler builds the fresher panel, so leave the widgets to it.
    state = store.load()
    if len(state.get("messages", [])) == message_count:
        _apply_assist(state, result)
        state = store.save(state)
    return state


@app.post("/api/agent/complete")
def complete_and_send_to_insights() -> dict[str, Any]:
    state = store.load()
    if not state.get("messages"):
        raise HTTPException(status_code=400, detail="No conversation messages to export.")

    try:
        insights_res = insights_client.upload_and_analyze(
            session_id=state["session_id"],
            messages=state["messages"],
            customer_profile=state.get("customer_profile", {}),
            aa_conversation_name=state.get("aa_conversation_name", ""),
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"CX Insights export failed: {exc}") from exc

    state["status"] = "RESOLVED"
    state["insights_result"] = insights_res
    state["messages"].append(
        {
            "id": f"m-{uuid.uuid4().hex[:8]}",
            "sender": "SYSTEM",
            "text": (
                f"✅ Conversation resolved & exported to Google Cloud CX Insights "
                f"(ID: {insights_res['conversation_id']}). AI Sentiment & Summarization running!"
            ),
            "has_image": False,
            "tool_calls": [],
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
    )
    return store.save(state)
