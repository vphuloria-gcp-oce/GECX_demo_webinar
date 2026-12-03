"""App 1: Cymbal Plant Store Shopping Website & Expandable CXAS Chat Concierge."""

from __future__ import annotations

import datetime as dt
import pathlib
import sys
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
    CESClient,
    GECXConfig,
    HandoverStore,
    load_customers,
)

app = FastAPI(title="Cymbal Plant Store — GECX Storefront")
templates = Jinja2Templates(directory=str(pathlib.Path(__file__).resolve().parent / "templates"))

cfg = GECXConfig()
store = HandoverStore(cfg)
ces_client = CESClient(cfg)
aa_client = AgentAssistClient(cfg)


class ChatRequest(BaseModel):
    text: str
    customer_id: str = "maya_lin"
    attach_leaf_photo: bool = False


class ResetRequest(BaseModel):
    customer_id: str = "maya_lin"


@app.get("/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "service": "gecx-plant-store",
        "project_id": cfg.project_id,
        "ces_app_id": cfg.ces_app_id,
    }


@app.get("/assets/damaged_calathea_leaf.jpg")
def leaf_photo() -> FileResponse:
    img_path = REPO_ROOT / "data" / "damaged_calathea_leaf.jpg"
    return FileResponse(img_path, media_type="image/jpeg")


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> Any:
    customers = load_customers()
    state = store.load()
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "customers": customers,
            "initial_state": state,
            "project_id": cfg.project_id,
            "ces_app_id": cfg.ces_app_id,
            "ces_location": cfg.ces_location,
            "agent_desktop_url": cfg.agent_desktop_url,
        },
    )


@app.get("/api/state")
def get_state() -> dict[str, Any]:
    return store.load()


@app.post("/api/reset")
def reset_session(req: ResetRequest) -> dict[str, Any]:
    return store.reset(customer_id=req.customer_id)


@app.post("/api/chat")
def send_chat(req: ChatRequest) -> dict[str, Any]:
    state = store.load()
    customers = load_customers()

    if not state.get("messages") and req.customer_id in customers:
        state["customer_id"] = req.customer_id
        state["customer_profile"] = customers[req.customer_id]

    if state.get("status") == "RESOLVED":
        state = store.reset(customer_id=req.customer_id)

    now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
    user_msg = {
        "id": f"m-{uuid.uuid4().hex[:8]}",
        "sender": "CUSTOMER",
        "text": req.text.strip(),
        "has_image": bool(req.attach_leaf_photo),
        "tool_calls": [],
        "timestamp": now_iso,
    }
    state["messages"].append(user_msg)
    if req.attach_leaf_photo:
        state["attached_photo"] = True

    if state.get("status") == "BOT_ACTIVE":
        try:
            ces_res = ces_client.run_turn(
                session_id=state["ces_session_id"],
                customer_id=state["customer_id"],
                text=req.text.strip(),
                attach_leaf_photo=req.attach_leaf_photo,
            )
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        reply_text = ces_res["reply"]
        is_first_bot_turn = not any(m.get("sender") == "BOT" for m in state["messages"])
        if is_first_bot_turn and "cymai" not in reply_text.lower():
            reply_text = f"Hi! This is CymAI, your AI assistant.\n\n{reply_text}"

        bot_msg = {
            "id": f"m-{uuid.uuid4().hex[:8]}",
            "sender": "BOT",
            "text": reply_text,
            "has_image": False,
            "tool_calls": ces_res["tool_calls"],
            "widget": ces_res.get("widget"),
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
        state["messages"].append(bot_msg)

        if ces_res["escalated"]:
            state["status"] = "ESCALATED"
            state["escalation_reason"] = (
                "VIP Order > $50 Cold-Shock Replacement + Ceramic Planter Retention Override"
            )
            state["messages"].append(
                {
                    "id": f"m-{uuid.uuid4().hex[:8]}",
                    "sender": "SYSTEM",
                    "text": (
                        "⚡ Zero-Drop Handover initiated — Full chat context, customer profile, "
                        "and leaf photo transferred to John Doe, Cymbal Customer Care (Google Cloud Agent Assist)."
                    ),
                    "has_image": False,
                    "tool_calls": [],
                    "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
                }
            )
        return store.save(state)

    # Already ESCALATED -> relay live message & rebuild the specialist's Agent Assist widgets.
    # Save first so the specialist sees the message right away; the generator call takes several seconds.
    store.save(state)
    message_count = len(state["messages"])

    aa_update = aa_client.record_turn_and_suggest(
        conv_name=state.get("aa_conversation_name", ""),
        participants=state.get("aa_participants", {}),
        sender="CUSTOMER",
        text=req.text.strip(),
        messages=state["messages"],
        customer_profile=state["customer_profile"],
    )

    # Reload so a specialist reply sent during the generator call is not overwritten.
    state = store.load()
    if len(state.get("messages", [])) == message_count:
        state["aa_panel"] = aa_update["panel"]
        state["aa_summary"] = aa_update["summary"]
        state["aa_active_intent"] = aa_update["active_intent"]
        state["aa_suggestions"] = aa_update["suggestions"]
        state = store.save(state)
    return state
