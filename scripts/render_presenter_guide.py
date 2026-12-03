#!/usr/bin/env python3
"""Renders the localized, ready-to-click Demo Guide from deploy/config.env.

Reads the Git-tracked placeholder template:
  docs/02_DEMO_GUIDE.md
and writes the user-specific, gitignored live copy:
  docs/02_DEMO_GUIDE.live.md

Automatically invoked by `deploy/deploy_all.sh` so every engineer who clones the
repository and deploys it receives a pre-filled Demo Guide on their machine.
"""

from __future__ import annotations

import os
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
TEMPLATE_PATH = REPO_ROOT / "docs" / "02_DEMO_GUIDE.md"
LIVE_PATH = REPO_ROOT / "docs" / "02_DEMO_GUIDE.live.md"
CONFIG_PATH = REPO_ROOT / "deploy" / "config.env"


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


def main() -> int:
    if not TEMPLATE_PATH.exists():
        print(f"❌ Missing template file: {TEMPLATE_PATH}")
        return 1

    cfg = load_env_file(CONFIG_PATH)

    def val(key: str, default: str = "") -> str:
        return os.environ.get(key) or cfg.get(key) or default

    project_id = val("PROJECT_ID", "YOUR_PROJECT_ID")
    replacements = {
        "{{PROJECT_ID}}": project_id,
        "{{REGION}}": val("REGION", "us-central1"),
        "{{CES_LOCATION}}": val("CES_LOCATION", "us"),
        "{{CES_APP_ID}}": val("CES_APP_ID", "cymbal-plant-store"),
        "{{AGENT_ASSIST_LOCATION}}": val("AGENT_ASSIST_LOCATION", "global"),
        "{{CONVERSATION_PROFILE_ID}}": val("CONVERSATION_PROFILE_ID", "YOUR_CONVERSATION_PROFILE_ID"),
        "{{KNOWLEDGE_BASE_ID}}": val("KNOWLEDGE_BASE_ID", "YOUR_KNOWLEDGE_BASE_ID"),
        "{{GENERATOR_ID}}": val("GENERATOR_ID", "cymbal-dynamic-vip-copilot"),
        "{{INSIGHTS_LOCATION}}": val("INSIGHTS_LOCATION", "us-central1"),
        "{{BUCKET_NAME}}": val("BUCKET_NAME", f"{project_id}-gecx-data"),
        "{{STOREFRONT_SERVICE}}": val("STOREFRONT_SERVICE", "gecx-plant-store"),
        "{{AGENT_DESKTOP_SERVICE}}": val("AGENT_DESKTOP_SERVICE", "gecx-agent-desktop"),
        "{{STOREFRONT_URL}}": val("STOREFRONT_URL", "https://your-storefront-url.a.run.app").rstrip("/"),
        "{{AGENT_DESKTOP_URL}}": val("AGENT_DESKTOP_URL", "https://your-agent-desktop-url.a.run.app").rstrip("/"),
    }

    rendered = TEMPLATE_PATH.read_text()
    for placeholder, actual in replacements.items():
        rendered = rendered.replace(placeholder, actual)

    banner = (
        f"> [!IMPORTANT]\n"
        f"> **LOCAL LIVE DEMO GUIDE (`{project_id}`) — GITIGNORED**\n"
        f"> Pre-populated with your live Cloud Run and Google Cloud Console URLs from `deploy/config.env`. "
        f"For deep technical architecture & handoff internals, see [`03_TECHNICAL_ARCHITECTURE.md`](03_TECHNICAL_ARCHITECTURE.md).\n\n"
    )

    LIVE_PATH.write_text(banner + rendered)
    print(f"✅ Generated localized Demo Guide -> {LIVE_PATH.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
