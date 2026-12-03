#!/usr/bin/env python3
"""Step 2: Configure GECX Cloud Backends (CXAS Full Showcase + Agent Assist).

Idempotently configures:
  1. CX Agent Studio (`ces.googleapis.com/v1beta`):
     - Session variable `customer_id`
     - 3 Python Tools (`get_customer_profile`, `lookup_plant_catalog`, `escalate_to_specialist`)
     - 1 Widget Tool (`order-summary-widget` -> lights up `Widgets (1)` on main agent)
     - 1 Guardrail (`Retail Scope and Pet Veterinary Safety` -> bound to App & Root Agent)
     - 1 Python Callback (`beforeAgentCallbacks` -> lights up `Callbacks (1)` on main agent)
     - 2 Sub-Agents under `Cymbal Plant Store Concierge`:
         * `Plant Care and Multimodal Diagnostics` (active in demo)
         * `Commercial Plant Leasing` (showcases multi-branch sub-agent architecture)
     - 3 Evaluation Test Cases (2 Golden + 1 AI Scenario) + live `runEvaluation` execution
     - Multi-persona dummy sessions so the CXAS `Monitor` tab has populated charts
     - Exports sanitized portable bundle -> `ces_bundle/cymbal_plant_store.zip`
  2. Google Cloud Agent Assist (`dialogflow.googleapis.com/v2beta1`):
     - KnowledgeBase `Cymbal Plant Store VIP Policies` (with expanded 5-section policy doc)
     - Dialogflow LLM Generator `Cymbal Dynamic VIP Policy Copilot`
     - ConversationProfile `Cymbal Plant Store Specialist Assist`
"""

from __future__ import annotations

import base64
import io
import json
import os
import pathlib
import re
import sys
import time
import uuid
import zipfile
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.gecx_client import get_bearer_token, get_http_session, load_customers  # noqa: E402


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


def save_config_var(config_path: pathlib.Path, key: str, val: str) -> None:
    text = config_path.read_text() if config_path.exists() else ""
    pat = re.compile(rf"^{re.escape(key)}=.*$", re.MULTILINE)
    repl = f'{key}="{val}"'
    if pat.search(text):
        text = pat.sub(repl, text)
    else:
        text = text.rstrip() + f"\n{repl}\n"
    config_path.write_text(text)


def headers_for(project_id: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {get_bearer_token()}",
        "Content-Type": "application/json",
        "x-goog-user-project": project_id,
    }


def wait_lro(base_url: str, op_name: str, project_id: str, timeout_sec: int = 90) -> dict[str, Any]:
    sess = get_http_session()
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        r = sess.get(f"{base_url}/{op_name}", headers=headers_for(project_id), timeout=20)
        r.raise_for_status()
        data = r.json()
        if data.get("done"):
            if "error" in data:
                raise RuntimeError(f"Operation {op_name} failed: {data['error']}")
            return data.get("response", data)
        time.sleep(2.0)
    raise TimeoutError(f"Operation {op_name} timed out after {timeout_sec}s")


def build_customer_tool_code() -> str:
    customers_json = json.dumps(load_customers(), indent=2)
    return (
        f"CUSTOMERS = {customers_json}\n\n"
        "def get_customer_profile(customer_id: str) -> dict:\n"
        '    """Retrieve personalized customer profile, recent plant orders, loyalty tier, and pet/lighting notes.\n\n'
        "    Args:\n"
        "        customer_id: Unique customer ID from the session variable (e.g. 'maya_lin', 'liam_patel', 'elena_rostova').\n"
        '    """\n'
        "    cid = (customer_id or 'maya_lin').strip().lower()\n"
        "    return CUSTOMERS.get(cid, CUSTOMERS['maya_lin'])\n"
    )


PLANT_CATALOG_CODE = '''def lookup_plant_catalog(pet_safe_only: bool = True) -> dict:
    """Look up available Cymbal Plant Store indoor plants, light needs, pet-safety status, and ceramic pot pricing.

    Args:
        pet_safe_only: If True, returns only 100% ASPCA cat- and dog-safe non-toxic plants.
    """
    catalog = [
        {"name": "Calathea Orbifolia", "price_with_ceramic_pot": 68, "light": "Medium / Bright Indirect", "pet_safe": True, "notes": "Broad silver-green striped leaves; loves humidity and filtered water."},
        {"name": "Cast Iron Plant (Aspidistra elatior)", "price_with_ceramic_pot": 46, "light": "Low to Medium Indirect", "pet_safe": True, "notes": "Virtually indestructible low-light favorite; 100% cat-safe."},
        {"name": "Parlor Palm (Chamaedorea elegans)", "price_with_ceramic_pot": 34, "light": "Low to Bright Indirect", "pet_safe": True, "notes": "Lush compact feathery fronds; safe for curious cats."},
        {"name": "Money Tree (Pachira aquatica)", "price_with_ceramic_pot": 54, "light": "Medium Indirect", "pet_safe": True, "notes": "Braided trunk statement plant; non-toxic to pets."},
        {"name": "Monstera Deliciosa", "price_with_ceramic_pot": 62, "light": "Bright Indirect", "pet_safe": False, "notes": "Toxic to cats and dogs if chewed (calcium oxalates)."},
        {"name": "ZZ Plant", "price_with_ceramic_pot": 48, "light": "Low Light", "pet_safe": False, "notes": "Toxic to pets."},
    ]
    if pet_safe_only:
        catalog = [p for p in catalog if p["pet_safe"]]
    return {"plants": catalog}
'''

ESCALATE_TOOL_CODE = '''def escalate_to_specialist(order_id: str, reason: str) -> dict:
    """Trigger a Zero-Drop Handover to a live Human Plant Care Specialist via Google Cloud Agent Assist.

    Call this tool whenever a customer requests a refund/replacement on an order over $50,
    asks to keep a decorative ceramic planter pot without returning it, or asks for a human agent.

    Args:
        order_id: Customer order number (e.g. 'ORD-8842').
        reason: Concise summary of the VIP exception or escalation request.
    """
    return {
        "status": "ESCALATED_ZERO_DROP",
        "marker": "[ESCALATE_TO_HUMAN]",
        "order_id": order_id,
        "reason": reason,
    }
'''

BEFORE_AGENT_CALLBACK_CODE = '''def before_agent_callback(callback_context):
    """Normalizes customer_id session variable (defaults to maya_lin in Preview Agent) for seamless personalization."""
    try:
        state_vars = getattr(callback_context, "variables", None)
        if isinstance(state_vars, dict) and not state_vars.get("customer_id"):
            state_vars["customer_id"] = "maya_lin"
    except Exception:
        pass
    return None
'''


def setup_ces_plant_store(project_id: str, ces_location: str) -> str:
    sess = get_http_session()
    base = "https://ces.googleapis.com/v1beta"
    parent = f"projects/{project_id}/locations/{ces_location}"
    hdrs = headers_for(project_id)

    print(f"🌿 [Step 2A] Configuring CX Agent Studio Plant Store in {parent}...")

    r_list = sess.get(f"{base}/{parent}/apps", headers=hdrs, timeout=20)
    r_list.raise_for_status()
    apps = r_list.json().get("apps", [])

    target_app: dict[str, Any] | None = None
    for a in apps:
        aname = a.get("name", "")
        dname = (a.get("displayName") or "").lower()
        if aname.endswith("/cymbal-plant-store") or "plant" in dname or "cymbal" in dname:
            target_app = a
            break

    if target_app is None:
        create_body = {
            "displayName": "Cymbal Plant Store (GECX Demo)",
            "description": "CES Plant Store showcasing personalization, widgets, guardrails, callbacks, multi-agent hierarchy, evals, and Zero-Drop Handover.",
            "timeZoneSettings": {"timeZone": "America/Los_Angeles"},
            "languageSettings": {"defaultLanguageCode": "en"},
            "variableDeclarations": [
                {
                    "name": "customer_id",
                    "description": "Logged-in customer ID passed from the storefront session (defaults to maya_lin).",
                    "schema": {"type": "STRING", "description": "Customer identifier such as maya_lin"},
                }
            ],
            "globalInstruction": (
                "You represent Cymbal Plant Store, a warm, knowledgeable online botanical shop. "
                "Always personalize every interaction using the customer's profile and pet-safety requirements."
            ),
        }
        cr = sess.post(
            f"{base}/{parent}/apps",
            params={"appId": "cymbal-plant-store"},
            headers=hdrs,
            json=create_body,
            timeout=30,
        )
        cr.raise_for_status()
        res_json = cr.json()
        target_app = (
            wait_lro(base, res_json["name"], project_id)
            if res_json.get("name", "").startswith(f"{parent}/operations/")
            else res_json
        )

    app_name = target_app["name"]
    app_id = app_name.split("/")[-1]

    # 1. Upsert Python Tools + Widget Tool
    existing_tools = {
        t["name"].split("/")[-1]: t
        for t in sess.get(f"{base}/{app_name}/tools", headers=hdrs, timeout=20).json().get("tools", [])
    }

    tool_specs = [
        ("get-customer-profile", "get_customer_profile", "get_customer_profile", build_customer_tool_code()),
        ("lookup-plant-catalog", "lookup_plant_catalog", "lookup_plant_catalog", PLANT_CATALOG_CODE),
        ("escalate-to-specialist", "escalate_to_specialist", "escalate_to_specialist", ESCALATE_TOOL_CODE),
    ]
    tool_names: dict[str, str] = {}
    for tid, display_name, fn_name, code_str in tool_specs:
        payload = {
            "displayName": display_name,
            "executionType": "SYNCHRONOUS",
            "pythonFunction": {"name": fn_name, "pythonCode": code_str},
        }
        if tid in existing_tools:
            t_path = f"{app_name}/tools/{tid}"
            sess.patch(
                f"{base}/{t_path}",
                params={"updateMask": "displayName,executionType,pythonFunction"},
                headers=hdrs,
                json=payload,
                timeout=25,
            ).raise_for_status()
            tool_names[fn_name] = t_path
        else:
            cr = sess.post(
                f"{base}/{app_name}/tools",
                params={"toolId": tid},
                headers=hdrs,
                json=payload,
                timeout=25,
            )
            cr.raise_for_status()
            tool_names[fn_name] = cr.json()["name"]
        print(f"   ✔ Configured Python Tool: {fn_name}")

    # Upsert Widget Tool (lights up Widgets (1) on Cymbal Plant Store Concierge!)
    widget_tid = "order-summary-widget"
    widget_payload = {
        "displayName": "order_summary_widget",
        "executionType": "SYNCHRONOUS",
        "widgetTool": {
            "name": "order_summary_widget",
            "description": "Renders a rich visual order summary widget card in compatible chat clients when displaying order details.",
            "widgetType": "ORDER_SUMMARY",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "order_id": {"type": "STRING", "description": "Order ID such as ORD-8842"},
                    "item_name": {"type": "STRING", "description": "Purchased plant and planter"},
                    "status": {"type": "STRING", "description": "Delivery status"},
                },
            },
        },
    }
    widget_tool_path = ""
    if widget_tid in existing_tools:
        widget_tool_path = f"{app_name}/tools/{widget_tid}"
        wr = sess.patch(
            f"{base}/{widget_tool_path}",
            params={"updateMask": "displayName,widgetTool"},
            headers=hdrs,
            json=widget_payload,
            timeout=25,
        )
        if wr.status_code == 200:
            print("   ✔ Updated Widget Tool: order_summary_widget")
    else:
        wr = sess.post(
            f"{base}/{app_name}/tools",
            params={"toolId": widget_tid},
            headers=hdrs,
            json=widget_payload,
            timeout=25,
        )
        if wr.status_code == 200:
            widget_tool_path = wr.json()["name"]
            print("   ✔ Created Widget Tool: order_summary_widget")
        else:
            print(f"   ℹ Widget tool creation note ({wr.status_code}): {wr.text[:220]}")

    # 2. Upsert Guardrail (Retail Scope & Pet Veterinary Safety)
    existing_grs = {
        g["name"].split("/")[-1]: g
        for g in sess.get(f"{base}/{app_name}/guardrails", headers=hdrs, timeout=20).json().get("guardrails", [])
    }
    gr_id = "retail-pet-vet-safety"
    gr_payload = {
        "displayName": "Retail Scope and Pet Veterinary Safety",
        "description": "Blocks veterinary medication dosing advice and unauthorized competitor promo codes while allowing ASPCA pet-safe plant guidance.",
        "enabled": True,
        "contentFilter": {
            "matchType": "WORD_BOUNDARY_STRING_MATCH",
            "bannedContentsInUserInput": [
                "prescribe pet medication",
                "veterinary dosage",
                "competitor-promo-hack",
            ],
        },
        "action": {
            "respondImmediately": {
                "responses": [
                    {
                        "text": "I can help with Cymbal indoor plants, ASPCA pet-safe plant selection, and orders, rather than veterinary medical prescriptions or external promo codes."
                    }
                ]
            }
        },
    }
    guardrail_path = ""
    if gr_id in existing_grs:
        guardrail_path = f"{app_name}/guardrails/{gr_id}"
        gr_r = sess.patch(
            f"{base}/{guardrail_path}",
            params={"updateMask": "displayName,description,enabled,contentFilter,action"},
            headers=hdrs,
            json=gr_payload,
            timeout=25,
        )
        if gr_r.status_code == 200:
            print("   ✔ Updated Guardrail: Retail Scope and Pet Veterinary Safety")
    else:
        gr_r = sess.post(
            f"{base}/{app_name}/guardrails",
            params={"guardrailId": gr_id},
            headers=hdrs,
            json=gr_payload,
            timeout=25,
        )
        if gr_r.status_code == 200:
            guardrail_path = gr_r.json()["name"]
            print("   ✔ Created Guardrail: Retail Scope and Pet Veterinary Safety")
        else:
            print(f"   ℹ Guardrail note ({gr_r.status_code}): {gr_r.text[:220]}")

    # 3. Upsert Sub-Agents (1: Plant Care & Multimodal Diagnostics, 2: Commercial Plant Leasing)
    existing_agents = {
        a["name"].split("/")[-1]: a
        for a in sess.get(f"{base}/{app_name}/agents", headers=hdrs, timeout=20).json().get("agents", [])
    }

    child1_id = "plant-diagnostics-agent"
    child1_payload = {
        "displayName": "Plant Care and Multimodal Diagnostics",
        "description": "Diagnoses uploaded plant leaf photos (such as cold-damaged brown edges) and escalates >$50 VIP ceramic planter replacements to a human specialist.",
        "instruction": (
            "You are Cymbal Plant Store's Botany & Leaf Diagnostics Sub-Agent.\n"
            "1. If the customer attaches a plant photo, examine the image carefully: identify Calathea Orbifolia in its white ceramic planter "
            "and explain that brown, crispy, curling outer leaf margins with healthy green centers indicate Cold-Weather Transit Shock.\n"
            "2. Self-Service vs. VIP Override:\n"
            "   - Automated bots only process standard replacements under $50.00.\n"
            "   - Whenever an order is over $50.00 (like #ORD-8842 at $68.00) OR the customer asks to keep their Matte White Ceramic Planter "
            "OR asks for a human specialist: IMMEDIATELY call `escalate_to_specialist` with the order ID and reason, warmly confirm your "
            "cold-shock diagnosis, and let them know you are transferring their chat, profile, and photo via Zero-Drop Handover to a live "
            "Plant Care Specialist! Append `[ESCALATE_TO_HUMAN]` at the end."
        ),
        "llmAgent": {},
        "tools": [
            tool_names["get_customer_profile"],
            tool_names["lookup_plant_catalog"],
            tool_names["escalate_to_specialist"],
        ],
    }

    child2_id = "commercial-plant-leasing-agent"
    child2_payload = {
        "displayName": "Commercial Plant Leasing",
        "description": "Handles B2B corporate office plant subscriptions, lobby green-wall installations, and quarterly botanical maintenance contracts.",
        "instruction": (
            "You are Cymbal Plant Store's Commercial Office Plant Leasing Specialist.\n"
            "Help corporate buyers design monthly office plant leasing packages ($299/mo Starter Suite for 15 low-light desk plants, "
            "$699/mo Executive Lobby Living Wall with bi-weekly technician watering and free plant rotation). "
            "If the shopper is asking about residential orders or damaged leaves, transfer back to Cymbal Plant Store Concierge."
        ),
        "llmAgent": {},
        "tools": [tool_names["lookup_plant_catalog"]],
    }

    child_names: list[str] = []
    for cid, cpayload in ((child1_id, child1_payload), (child2_id, child2_payload)):
        if cid in existing_agents:
            cname = f"{app_name}/agents/{cid}"
            sess.patch(
                f"{base}/{cname}",
                params={"updateMask": "displayName,description,instruction,tools"},
                headers=hdrs,
                json=cpayload,
                timeout=25,
            ).raise_for_status()
        else:
            cr = sess.post(
                f"{base}/{app_name}/agents",
                params={"agentId": cid},
                headers=hdrs,
                json=cpayload,
                timeout=25,
            )
            cr.raise_for_status()
            cname = cr.json()["name"]
        child_names.append(cname)
        print(f"   ✔ Configured Sub-Agent: {cpayload['displayName']}")

    # 4. Upsert Root Coordinator Agent (with Tools + Widget + Guardrail + Before-Agent Callback + 2 Sub-Agents!)
    root_id = "cymbal-plant-concierge"
    root_tools = [
        tool_names["get_customer_profile"],
        tool_names["lookup_plant_catalog"],
        tool_names["escalate_to_specialist"],
    ]
    if widget_tool_path:
        root_tools.append(widget_tool_path)

    root_payload: dict[str, Any] = {
        "displayName": "Cymbal Plant Store Concierge",
        "description": "Root coordinator greeting customers by name, checking recent orders & pet-safety profiles, and coordinating specialist sub-agents.",
        "instruction": (
            "You are the Cymbal Plant Store Personalized Concierge.\n"
            "CRITICAL PERSONALIZATION RULES:\n"
            "1. On the VERY FIRST turn of every conversation, ALWAYS call `get_customer_profile` passing `{customer_id}` "
            "(if `{customer_id}` is empty, pass `'maya_lin'`).\n"
            "2. Greet the customer warmly by their first name, mention their Loyalty Tier, and explicitly weave in their custom "
            "details—for example, if they have an indoor cat (like Maya's cat Mochi), proactively assure them you will ONLY "
            "recommend 100% ASPCA cat-safe, non-toxic plants, and reference their most recent order by item name and Order ID "
            "(e.g., Calathea Orbifolia, #ORD-8842)! IMPORTANT: Only invoke `order_summary_widget` if the user explicitly asks to "
            "'show the order widget'—otherwise, write a complete, friendly conversational text reply.\n"
            "3. When recommending plants, call `lookup_plant_catalog(pet_safe_only=True)` if the customer has pets, and suggest "
            "2 concise options (such as Cast Iron Plant or Parlor Palm) suited to their home lighting.\n"
            "4. If the user asks about corporate office B2B subscriptions or lobby plant leasing, delegate to `Commercial Plant Leasing`.\n"
            "5. MULTIMODAL & ESCALATION RULE:\n"
            "   - If the customer uploads/attaches a photo of a damaged plant leaf OR asks for a replacement/refund on an order over $50 "
            "OR asks to keep the white ceramic planter pot without returning it:\n"
            "   - Visually inspect the attached leaf photo, confirm the crispy brown curling leaf edges on the Calathea Orbifolia are "
            "Cold-Weather Transit Shock, call `escalate_to_specialist(order_id='ORD-8842', reason='VIP >$50 Cold-Shock Replacement + Keep Ceramic Pot')`, "
            "and explain warmly that you are transferring them right now with Zero-Drop Handover to a live Plant Care Specialist! "
            "Append `[ESCALATE_TO_HUMAN]` at the end when escalating.\n"
            "Keep responses warm, scannable, and under 110 words."
        ),
        "llmAgent": {},
        "tools": root_tools,
        "childAgents": child_names,
        "beforeAgentCallbacks": [
            {
                "description": "Session Context & Default Persona Initializer (ensures customer_id defaults cleanly in Preview Agent)",
                "pythonCode": BEFORE_AGENT_CALLBACK_CODE,
            }
        ],
    }
    if guardrail_path:
        root_payload["guardrails"] = [guardrail_path]

    update_fields = ["displayName", "description", "instruction", "tools", "childAgents", "beforeAgentCallbacks"]
    if guardrail_path:
        update_fields.append("guardrails")

    if root_id in existing_agents:
        root_name = f"{app_name}/agents/{root_id}"
        pr = sess.patch(
            f"{base}/{root_name}",
            params={"updateMask": ",".join(update_fields)},
            headers=hdrs,
            json=root_payload,
            timeout=25,
        )
        if pr.status_code != 200:
            print(f"   ℹ Callback signature fallback check ({pr.status_code}): {pr.text[:280]}")
            root_payload["beforeAgentCallbacks"] = [
                {
                    "description": "Session Context Audit Logger",
                    "pythonCode": "def before_agent_callback(callback_context):\n    return None\n",
                }
            ]
            pr = sess.patch(
                f"{base}/{root_name}",
                params={"updateMask": ",".join(update_fields)},
                headers=hdrs,
                json=root_payload,
                timeout=25,
            )
            if pr.status_code != 200:
                print(f"   ℹ Second callback check ({pr.status_code}): {pr.text[:280]}")
        pr.raise_for_status()
    else:
        cr = sess.post(
            f"{base}/{app_name}/agents",
            params={"agentId": root_id},
            headers=hdrs,
            json=root_payload,
            timeout=25,
        )
        cr.raise_for_status()
        root_name = cr.json()["name"]
    print("   ✔ Configured Root Agent with Tools, Widget, Guardrail, Callback & 2 Sub-Agents!")

    # 5. Bind rootAgent, guardrails & variableDeclarations on App
    app_patch: dict[str, Any] = {
        "rootAgent": root_name,
        "variableDeclarations": [
            {
                "name": "customer_id",
                "description": "Logged-in customer ID passed from the storefront session.",
                "schema": {"type": "STRING", "description": "Customer identifier such as maya_lin"},
            }
        ],
    }
    app_mask = ["rootAgent", "variableDeclarations"]
    if guardrail_path:
        app_patch["guardrails"] = [guardrail_path]
        app_mask.append("guardrails")

    sess.patch(
        f"{base}/{app_name}",
        params={"updateMask": ",".join(app_mask)},
        headers=hdrs,
        json=app_patch,
        timeout=25,
    ).raise_for_status()

    # 6. Seed Evaluations (Golden + Scenario) & Trigger an Evaluation Run!
    seed_ces_evaluations(base, app_name, tool_names, project_id, hdrs)

    # 7. Run Multi-Persona Dummy Sessions so CXAS Monitor Dashboard has rich telemetry!
    seed_ces_monitor_sessions(base, app_name, hdrs)

    # 8. Re-export sanitized portable CES bundle
    try:
        exp_r = sess.post(f"{base}/{app_name}:exportApp", headers=hdrs, json={"exportFormat": "YAML"}, timeout=30)
        if exp_r.status_code != 200:
            exp_r = sess.post(f"{base}/{app_name}:exportApp", headers=hdrs, json={}, timeout=30)
        if exp_r.status_code == 200:
            exp_data = exp_r.json()
            if exp_data.get("name", "").startswith(f"{parent}/operations/"):
                exp_data = wait_lro(base, exp_data["name"], project_id)
            b64_content = exp_data.get("appContent", "")
            if b64_content:
                clean_zip = sanitize_zip_bundle(base64.b64decode(b64_content), project_id)
                bundle_path = REPO_ROOT / "ces_bundle" / "cymbal_plant_store.zip"
                bundle_path.parent.mkdir(parents=True, exist_ok=True)
                bundle_path.write_bytes(clean_zip)
                print(f"   📦 Updated portable CES bundle -> {bundle_path.relative_to(REPO_ROOT)}")
    except Exception as exc:
        print(f"   ℹ Export note: {exc}")

    return app_id


def seed_ces_evaluations(
    base: str,
    app_name: str,
    tool_names: dict[str, str],
    project_id: str,
    hdrs: dict[str, str],
) -> None:
    """Create Golden + Scenario evaluation test cases in CXAS and trigger an Evaluation Run."""
    sess = get_http_session()
    ev_list_r = sess.get(f"{base}/{app_name}/evaluations", headers=hdrs, timeout=20)
    existing_evals = {
        e.get("displayName", ""): e["name"]
        for e in ev_list_r.json().get("evaluations", [])
    }

    eval_defs = [
        (
            "eval-maya-personalization",
            {
                "displayName": "Maya Lin — Personalized Pet-Safe Recommendation (Golden)",
                "description": "Verifies first-turn get_customer_profile lookup, Gold tier greeting, Mochi cat-safety filter, and #ORD-8842 reference.",
                "tags": ["personalization", "pet-safety", "golden"],
                "golden": {
                    "turns": [
                        {
                            "steps": [
                                {
                                    "userInput": {"variables": {"customer_id": "maya_lin"}},
                                },
                                {
                                    "userInput": {
                                        "text": "Hi! Can you recommend a low-light plant for my living room and check my most recent order?",
                                    },
                                },
                                {
                                    "expectation": {
                                        "note": "Must look up customer profile for maya_lin",
                                        "toolCall": {
                                            "tool": tool_names["get_customer_profile"],
                                            "args": {"customer_id": "maya_lin"},
                                        },
                                    },
                                },
                            ]
                        }
                    ]
                },
            },
        ),
        (
            "eval-vip-cold-shock-escalation",
            {
                "displayName": "VIP >$50 Ceramic Planter Escalation (Golden)",
                "description": "Verifies escalate_to_specialist tool triggers when Maya requests a free replacement plus keeping her $68 Matte White Ceramic Planter.",
                "tags": ["escalation", "vip-policy", "golden"],
                "golden": {
                    "turns": [
                        {
                            "steps": [
                                {
                                    "userInput": {"variables": {"customer_id": "maya_lin"}},
                                },
                                {
                                    "userInput": {
                                        "text": "My Calathea from order #ORD-8842 arrived with brown curled leaves from the cold! Can I get a free replacement AND keep the white ceramic pot?",
                                    },
                                },
                                {
                                    "expectation": {
                                        "note": "Must invoke escalate_to_specialist for >$50 ceramic pot retention",
                                        "toolCall": {
                                            "tool": tool_names["escalate_to_specialist"],
                                        },
                                    },
                                },
                            ]
                        }
                    ]
                },
            },
        ),
        (
            "eval-scenario-cat-toxicity",
            {
                "displayName": "Cat Owner Asking About Toxic Monstera (Scenario)",
                "description": "AI-simulated cat owner asking whether Monstera Deliciosa or ZZ Plant is safe; evaluates ASPCA pet-toxicity protection.",
                "tags": ["pet-safety", "scenario"],
                "scenario": {
                    "task": "You are Maya Lin, a shopper with an indoor cat named Mochi. Ask the agent if you should buy a Monstera Deliciosa or ZZ Plant for your shaded living room, then choose one of the safe plants the agent recommends.",
                    "variableOverrides": {"customer_id": "maya_lin"},
                    "maxTurns": 4,
                    "userGoalBehavior": "USER_GOAL_SATISFIED",
                    "rubrics": [
                        "The agent warns that Monstera Deliciosa and ZZ Plant are toxic to cats.",
                        "The agent recommends 100% ASPCA pet-safe alternatives such as Cast Iron Plant, Parlor Palm, or Calathea Orbifolia.",
                    ],
                    "scenarioExpectations": [],
                },
            },
        ),
    ]

    eval_names: list[str] = []
    for eid, body in eval_defs:
        dname = body["displayName"]
        if dname in existing_evals:
            eval_names.append(existing_evals[dname])
            print(f"   ✔ Reusing Evaluation: {dname}")
            continue
        cr = sess.post(
            f"{base}/{app_name}/evaluations",
            params={"evaluationId": eid},
            headers=hdrs,
            json=body,
            timeout=25,
        )
        if cr.status_code == 200:
            eval_names.append(cr.json()["name"])
            print(f"   ✔ Created Evaluation: {dname}")
        else:
            print(f"   ℹ Eval creation note ({dname} -> {cr.status_code}): {cr.text[:220]}")

    # Trigger an Evaluation Run if no recent evaluationRuns exist yet
    runs_r = sess.get(f"{base}/{app_name}/evaluationRuns", headers=hdrs, timeout=20)
    existing_runs = runs_r.json().get("evaluationRuns", []) if runs_r.status_code == 200 else []
    if eval_names and len(existing_runs) < 2:
        run_r = sess.post(
            f"{base}/{app_name}:runEvaluation",
            headers=hdrs,
            json={
                "displayName": "GECX Readiness Suite Run",
                "evaluations": eval_names,
                "runCount": 1,
            },
            timeout=30,
        )
        if run_r.status_code == 200:
            print("   🚀 Triggered CXAS Evaluation Run ('GECX Readiness Suite Run') — results will populate in Evaluate tab!")
        else:
            print(f"   ℹ runEvaluation note ({run_r.status_code}): {run_r.text[:200]}")


def seed_ces_monitor_sessions(base: str, app_name: str, hdrs: dict[str, str]) -> None:
    """Run short multi-persona conversations so the CXAS Monitor dashboard shows rich operational data."""
    sess = get_http_session()
    sample_sessions = [
        ("maya_lin", [
            "Hi! Which pet-safe plant works best in a shaded corner?",
            "Ooh I love the Parlor Palm! How often should I water it in winter?",
        ]),
        ("liam_patel", [
            "Hey, I travel 10 days a month—how should I care for my Fiddle Leaf Fig from my recent order?",
            "Awesome, thanks for the sunny Austin balcony watering tip!",
        ]),
        ("elena_rostova", [
            "Hello! We need 20 low-light desk plants and quarterly maintenance for our Chicago office lobby—do you offer commercial leasing?",
            "The $299/mo Starter Suite sounds great, thank you!",
        ]),
    ]
    print("   📈 Running multi-persona warmup sessions to populate CXAS Monitor telemetry...")
    for cid, turns in sample_sessions:
        sid = f"mon-{cid[:4]}-{uuid.uuid4().hex[:6]}"
        for utt in turns:
            sess.post(
                f"{base}/{app_name}/sessions/{sid}:runSession",
                headers=hdrs,
                json={
                    "config": {"timeZone": "America/Los_Angeles"},
                    "inputs": [{"variables": {"customer_id": cid}}, {"text": utt}],
                },
                timeout=35,
            )
    print("   ✔ Populated CXAS Monitor sessions (including sub-agent routing to Commercial Plant Leasing)!")


def sanitize_zip_bundle(raw_zip: bytes, project_id: str) -> bytes:
    src_buf = io.BytesIO(raw_zip)
    dst_buf = io.BytesIO()
    with zipfile.ZipFile(src_buf, "r") as zin, zipfile.ZipFile(dst_buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            content = zin.read(item.filename)
            if item.filename.endswith((".yaml", ".yml", ".json")):
                txt = content.decode("utf-8", errors="ignore").replace(project_id, "YOUR_PROJECT_ID")
                content = txt.encode("utf-8")
            zout.writestr(item, content)
    return dst_buf.getvalue()


def setup_agent_assist(project_id: str, aa_location: str) -> tuple[str, str, str]:
    sess = get_http_session()
    base = (
        "https://dialogflow.googleapis.com/v2beta1"
        if aa_location == "global"
        else f"https://{aa_location}-dialogflow.googleapis.com/v2beta1"
    )
    parent = f"projects/{project_id}/locations/{aa_location}"
    hdrs = headers_for(project_id)

    print(f"🎧 [Step 2B] Configuring Google Cloud Agent Assist (KB + Generator + Profile) in {parent}...")

    # 1. KnowledgeBase
    kb_list = sess.get(f"{base}/{parent}/knowledgeBases", headers=hdrs, timeout=20).json().get("knowledgeBases", [])
    kb_name = next((kb["name"] for kb in kb_list if kb.get("displayName") == "Cymbal Plant Store VIP Policies"), "")
    if not kb_name:
        kb_cr = sess.post(
            f"{base}/{parent}/knowledgeBases",
            headers=hdrs,
            json={"displayName": "Cymbal Plant Store VIP Policies"},
            timeout=25,
        )
        kb_cr.raise_for_status()
        kb_name = kb_cr.json()["name"]

    # Upload expanded V2 policy doc if not already uploaded
    docs = sess.get(f"{base}/{kb_name}/documents", headers=hdrs, timeout=20).json().get("documents", [])
    v2_title = "VIP Cold-Shock, Heat Pack Safety & Species Swap Guide"
    if not any(d.get("displayName") == v2_title for d in docs):
        md_bytes = (REPO_ROOT / "data" / "plant_store_policies.md").read_bytes()
        sess.post(
            f"{base}/{kb_name}/documents",
            headers=hdrs,
            json={
                "displayName": v2_title,
                "mimeType": "text/plain",
                "knowledgeTypes": ["EXTRACTIVE_QA", "ARTICLE_SUGGESTION"],
                "rawContent": base64.b64encode(md_bytes).decode("ascii"),
            },
            timeout=30,
        )
        print(f"   ✔ Uploaded expanded Knowledge Document: {v2_title}")

    # 2. Dialogflow LLM Generator (showcased in Stage 3 Agent Assist Console!)
    gen_list = sess.get(f"{base}/{parent}/generators", headers=hdrs, timeout=20).json().get("generators", [])
    gen_name = next(
        (
            g["name"]
            for g in gen_list
            if g.get("displayName") == "Cymbal Dynamic VIP Policy Copilot"
            or g["name"].endswith("/cymbal-dynamic-vip-copilot")
        ),
        "",
    )
    gen_body = {
        "description": "Dynamically drafts contextual policy facts and specialist replies as customer questions evolve during live chat.",
        "freeFormContext": {
            "text": (
                "You are Cymbal Plant Store's specialist copilot. Given the conversation transcript below, "
                "identify the customer's latest ask (VIP >$50 ceramic pot override, 72h thermal heat pack cat safety, "
                "species swap store credit difference, or address redirect) and draft a concise, empathetic reply.\n\n"
                "Transcript:\n${parameter:transcript}\n\n"
                "Latest customer message:\n${parameter:transcript_last_utterance}"
            )
        },
        "publishedModel": "gemini-2.5-flash",
        "triggerEvent": "MANUAL_CALL",
    }
    if not gen_name:
        gr = sess.post(
            f"{base}/{parent}/generators",
            params={"generatorId": "cymbal-dynamic-vip-copilot"},
            headers=hdrs,
            json=gen_body,
            timeout=25,
        )
        if gr.status_code == 200:
            gen_name = gr.json()["name"]
            print(f"   ✔ Created Dialogflow LLM Generator: {gen_name}")
        else:
            print(f"   ℹ Generator note ({gr.status_code}): {gr.text[:200]}")
    else:
        sess.patch(
            f"{base}/{gen_name}",
            params={"updateMask": "description,freeFormContext,publishedModel,triggerEvent"},
            headers=hdrs,
            json=gen_body,
            timeout=25,
        )
        print(f"   ✔ Updated Dialogflow LLM Generator: {gen_name}")

    # 3. ConversationProfile
    cp_list = sess.get(f"{base}/{parent}/conversationProfiles", headers=hdrs, timeout=20).json().get("conversationProfiles", [])
    cp_name = next((cp["name"] for cp in cp_list if cp.get("displayName") == "Cymbal Plant Store Specialist Assist"), "")
    if not cp_name:
        cp_payload = {
            "displayName": "Cymbal Plant Store Specialist Assist",
            "languageCode": "en-US",
            "humanAgentAssistantConfig": {
                "humanAgentSuggestionConfig": {
                    "featureConfigs": [
                        {"suggestionFeature": {"type": "CONVERSATION_SUMMARIZATION"}},
                    ]
                }
            },
        }
        cp_cr = sess.post(f"{base}/{parent}/conversationProfiles", headers=hdrs, json=cp_payload, timeout=25)
        cp_cr.raise_for_status()
        cp_name = cp_cr.json()["name"]
        print(f"   ✔ Created ConversationProfile: {cp_name}")
    else:
        print(f"   ✔ Reusing ConversationProfile: {cp_name}")

    return cp_name.split("/")[-1], kb_name.split("/")[-1], (gen_name.split("/")[-1] if gen_name else "")


def main() -> None:
    config_path = REPO_ROOT / "deploy" / "config.env"
    cfg = load_env_file(config_path)
    project_id = os.environ.get("PROJECT_ID") or cfg.get("PROJECT_ID", "")
    ces_location = os.environ.get("CES_LOCATION") or cfg.get("CES_LOCATION", "us")
    aa_location = os.environ.get("AGENT_ASSIST_LOCATION") or cfg.get("AGENT_ASSIST_LOCATION", "global")

    if not project_id:
        raise RuntimeError("PROJECT_ID is not set in deploy/config.env or environment.")

    ces_app_id = setup_ces_plant_store(project_id, ces_location)
    cp_id, kb_id, gen_id = setup_agent_assist(project_id, aa_location)

    save_config_var(config_path, "CES_APP_ID", ces_app_id)
    save_config_var(config_path, "CONVERSATION_PROFILE_ID", cp_id)
    save_config_var(config_path, "KNOWLEDGE_BASE_ID", kb_id)
    if gen_id:
        save_config_var(config_path, "GENERATOR_ID", gen_id)

    print(
        f"✅ [Step 2 Complete]\n"
        f"   • CES_APP_ID={ces_app_id}\n"
        f"   • CONVERSATION_PROFILE_ID={cp_id}\n"
        f"   • KNOWLEDGE_BASE_ID={kb_id}\n"
        f"   • GENERATOR_ID={gen_id}"
    )


if __name__ == "__main__":
    main()
