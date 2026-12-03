#!/usr/bin/env python3
"""End-to-End Live Cloud Verification Suite for GECX Webinar Demo.

Tests all 5 integration stages across both live Cloud Run services and all 3
Google Cloud GECX APIs (CX Agent Studio, Agent Assist, and CX Insights), then
resets the active session cleanly so the UI is ready for live presentation.
"""

from __future__ import annotations

import json
import os
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.gecx_client import get_bearer_token, get_http_session  # noqa: E402


def load_env_file(path: pathlib.Path) -> dict[str, str]:
    vals: dict[str, str] = {}
    if not path.exists():
        return vals
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        vals[k.strip()] = v.strip().strip('"').strip("'")
    return vals


def assert_true(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(f"FAILED ASSERTION: {msg}")


def main() -> int:
    cfg = load_env_file(REPO_ROOT / "deploy" / "config.env")
    project_id = os.environ.get("PROJECT_ID") or cfg.get("PROJECT_ID", "")
    storefront_url = (os.environ.get("STOREFRONT_URL") or cfg.get("STOREFRONT_URL", "")).rstrip("/")
    agent_url = (os.environ.get("AGENT_DESKTOP_URL") or cfg.get("AGENT_DESKTOP_URL", "")).rstrip("/")
    insights_loc = os.environ.get("INSIGHTS_LOCATION") or cfg.get("INSIGHTS_LOCATION", "us-central1")

    assert_true(bool(storefront_url), "STOREFRONT_URL missing in deploy/config.env")
    assert_true(bool(agent_url), "AGENT_DESKTOP_URL missing in deploy/config.env")

    sess = get_http_session()
    print("🧪 Running End-to-End GECX Live Cloud Verification...")
    print(f"   • Storefront URL:    {storefront_url}")
    print(f"   • Agent Desktop URL: {agent_url}")

    # 1. Health Checks (Unauthenticated public access test)
    r_h1 = sess.get(f"{storefront_url}/health", timeout=20)
    assert_true(r_h1.status_code == 200, f"Storefront /health returned {r_h1.status_code}")
    r_h2 = sess.get(f"{agent_url}/health", timeout=20)
    assert_true(r_h2.status_code == 200, f"Agent Desktop /health returned {r_h2.status_code}")
    print("   ✔ [1/5] Cloud Run Health & Unauthenticated Public Access verified.")

    # Reset session to Maya Lin
    sess.post(f"{storefront_url}/api/reset", json={"customer_id": "maya_lin"}, timeout=20).raise_for_status()

    # 2. Turn 1: CX Agent Studio Personalization (get_customer_profile + pet-safety + order lookup)
    r_t1 = sess.post(
        f"{storefront_url}/api/chat",
        json={
            "customer_id": "maya_lin",
            "text": "Hi! Can you recommend a low-light plant for my living room, and also check on my most recent order?",
            "attach_leaf_photo": False,
        },
        timeout=60,
    )
    assert_true(r_t1.status_code == 200, f"Turn 1 failed: {r_t1.status_code} {r_t1.text[:300]}")
    s1 = r_t1.json()
    bot_reply_1 = s1["messages"][-1]["text"]
    tools_1 = s1["messages"][-1].get("tool_calls", [])
    lower_1 = bot_reply_1.lower()
    assert_true(
        "maya" in lower_1 or "mochi" in lower_1 or "calathea" in lower_1 or "8842" in lower_1,
        f"Expected personalized details in bot reply, got: {bot_reply_1}",
    )
    print(f"   ✔ [2/5] CX Agent Studio Personalization verified (Tools: {tools_1}).")
    print(f"           Bot snippet: {bot_reply_1[:130]}...")

    # 3. Turn 2: Multimodal Leaf Photo + Escalation Trigger
    r_t2 = sess.post(
        f"{storefront_url}/api/chat",
        json={
            "customer_id": "maya_lin",
            "text": (
                "Here is a photo of my Calathea from order #ORD-8842—the leaves arrived brown and curled from the cold! "
                "Can I get a free replacement AND keep the white ceramic planter pot without mailing it back?"
            ),
            "attach_leaf_photo": True,
        },
        timeout=60,
    )
    assert_true(r_t2.status_code == 200, f"Turn 2 failed: {r_t2.status_code} {r_t2.text[:300]}")
    s2 = r_t2.json()
    assert_true(s2.get("attached_photo") is True, "attached_photo flag should be True")
    assert_true(s2.get("status") == "ESCALATED", f"Expected status ESCALATED, got {s2.get('status')}")
    print("   ✔ [3/5] Multimodal Damaged-Leaf Diagnosis & Zero-Drop Handover trigger verified.")

    # 4. App 2: Agent Desktop Zero-Drop Handover + Live Agent Assist + Two-Way Relay
    r_aa = sess.get(f"{agent_url}/api/handover/state", timeout=60)
    assert_true(r_aa.status_code == 200, f"Agent Desktop state failed: {r_aa.status_code}")
    s_aa = r_aa.json()
    assert_true(s_aa.get("aa_initialized") is True, "Agent Assist should be initialized")
    assert_true(bool(s_aa.get("aa_summary")), "Agent Assist Handover Summary missing")
    assert_true(len(s_aa.get("aa_suggestions", [])) >= 1, "Agent Assist Suggestions missing")

    initial_intent = s_aa.get("aa_active_intent", "")

    # 4b. Test V2 Dynamic Contextual Agent Assist: Customer sends follow-up ask in App 1
    r_fup = sess.post(
        f"{storefront_url}/api/chat",
        json={
            "customer_id": "maya_lin",
            "text": (
                "Quick follow-up: is the 72-hour thermal heat pack safe if my cat Mochi sniffs the box, "
                "or could I swap the replacement for a Cast Iron Plant instead?"
            ),
            "attach_leaf_photo": False,
        },
        timeout=60,
    )
    assert_true(r_fup.status_code == 200, f"Follow-up turn failed: {r_fup.status_code}")
    r_aa2 = sess.get(f"{agent_url}/api/handover/state", timeout=30)
    s_aa2 = r_aa2.json()
    dyn_intent = s_aa2.get("aa_active_intent", "")
    dyn_dump = json.dumps(s_aa2.get("aa_suggestions", [])).lower()
    assert_true(
        dyn_intent != initial_intent or "cast iron" in dyn_dump or "heat pack" in dyn_dump,
        f"Expected dynamic Agent Assist card update on follow-up, got intent={dyn_intent}, cards={dyn_dump[:240]}",
    )

    suggested_reply = ""
    for card in s_aa2["aa_suggestions"]:
        if card.get("suggested_reply"):
            suggested_reply = card["suggested_reply"]
            break
    if not suggested_reply:
        suggested_reply = "Hi Maya! The 72-hour heat pack is safe in its sealed pouch, or I can swap to a Cast Iron Plant with $37 total credit!"

    r_rep = sess.post(f"{agent_url}/api/agent/reply", json={"text": suggested_reply}, timeout=30)
    assert_true(r_rep.status_code == 200, f"Agent reply failed: {r_rep.status_code}")

    # Confirm customer storefront sees the human specialist message immediately
    r_poll = sess.get(f"{storefront_url}/api/state", timeout=20)
    poll_msgs = r_poll.json().get("messages", [])
    assert_true(
        any(m.get("sender") == "HUMAN_AGENT" for m in poll_msgs),
        "Human specialist reply did not relay back to App 1 Storefront",
    )
    print(f"   ✔ [4/5] Agent Desktop Zero-Drop Context, Dynamic Card Update ('{dyn_intent}') & Two-Way Relay verified.")

    # 5. Complete & Export to Google Cloud Conversational Insights
    r_comp = sess.post(f"{agent_url}/api/agent/complete", timeout=60)
    assert_true(r_comp.status_code == 200, f"Complete to CX Insights failed: {r_comp.status_code} {r_comp.text[:300]}")
    comp_state = r_comp.json()
    ins = comp_state.get("insights_result", {})
    conv_id = ins.get("conversation_id", "")
    assert_true(bool(conv_id), "Missing exported CX Insights conversation_id")

    # Verify conversation & seed count directly in CCAI Insights API
    hdrs = {
        "Authorization": f"Bearer {get_bearer_token()}",
        "x-goog-user-project": project_id,
    }
    ins_base = f"https://contactcenterinsights.googleapis.com/v1/projects/{project_id}/locations/{insights_loc}"
    r_ins_get = sess.get(f"{ins_base}/conversations/{conv_id}", headers=hdrs, timeout=20)
    assert_true(r_ins_get.status_code == 200, f"Exported conversation not found in Insights: {r_ins_get.status_code}")

    r_ins_list = sess.get(f"{ins_base}/conversations?pageSize=50", headers=hdrs, timeout=20)
    total_convs = len(r_ins_list.json().get("conversations", []))
    assert_true(total_convs >= 20, f"Expected >=20 conversations in CX Insights, found {total_convs}")
    print(f"   ✔ [5/5] CX Insights live conversation upload ({conv_id}) & seed corpus ({total_convs} chats) verified!")

    # Reset active live session so both web apps start clean for the presenter
    sess.post(f"{storefront_url}/api/reset", json={"customer_id": "maya_lin"}, timeout=20)
    print("🎉 ALL 5 END-TO-END GECX VERIFICATION CHECKS PASSED! Session reset cleanly for live demo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
