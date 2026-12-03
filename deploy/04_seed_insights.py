#!/usr/bin/env python3
"""Step 4: Pre-Seed Google Cloud Conversational Insights (CX Insights).

Uploads the 25 deterministic Plant Store transcripts from `data/seed_transcripts.json`
to Cloud Storage (`gs://<BUCKET>/seed_transcripts/*.json`), imports them idempotently
into Conversational Insights (`conversations:upload`), and triggers AI Analysis
(Sentiment, Summarization, Entities & Intents) so the Console dashboard and
Ask Insights are immediately rich for live webinar demos.
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import json
import os
import pathlib
import sys
import time
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared.gecx_client import (  # noqa: E402
    get_bearer_token,
    get_http_session,
    get_storage_client,
)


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


def _is_stale_start_time(start_time_str: str) -> bool:
    if not start_time_str:
        return True
    try:
        parsed = dt.datetime.fromisoformat(start_time_str.replace("Z", "+00:00"))
        age = dt.datetime.now(dt.timezone.utc) - parsed
        return age > dt.timedelta(days=6)
    except Exception:
        return True


def seed_one_conversation(
    idx: int,
    item: dict[str, Any],
    project_id: str,
    location: str,
    bucket_name: str,
) -> tuple[str, str]:
    conv_id = item["conversation_id"]
    sess = get_http_session()
    base_url = "https://contactcenterinsights.googleapis.com/v1"
    parent = f"projects/{project_id}/locations/{location}"
    conv_name = f"{parent}/conversations/{conv_id}"

    headers = {
        "Authorization": f"Bearer {get_bearer_token()}",
        "Content-Type": "application/json",
        "x-goog-user-project": project_id,
    }

    # Stagger conversations across the last ~4 days so they appear in CX Insights' default 7-day view.
    # The console filters on conversation start time, not import time.
    start_dt = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=2 + idx * 4)
    start_iso = start_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    # 1. Check if conversation already exists and has a recent startTime
    need_upload = True
    existing = sess.get(f"{base_url}/{conv_name}", headers=headers, timeout=15)
    if existing.status_code == 200:
        need_upload = False
        existing_start = existing.json().get("startTime", "")
        if _is_stale_start_time(existing_start):
            # Correct a stale start time (e.g. 1970-01-01) in place. Nothing is deleted.
            patched = sess.patch(
                f"{base_url}/{conv_name}",
                params={"updateMask": "start_time"},
                headers=headers,
                json={"name": conv_name, "startTime": start_iso},
                timeout=20,
            )
            if patched.status_code != 200:
                return conv_id, f"UPLOAD_ERR start_time patch {patched.status_code}: {patched.text[:160]}"

    if need_upload:
        base_usec = int(start_dt.timestamp() * 1_000_000)
        shifted_entries = []
        for entry in item["entries"]:
            e_copy = dict(entry)
            rel_usec = int(e_copy.get("start_timestamp_usec", 1_000_000)) - 1_000_000
            e_copy["start_timestamp_usec"] = base_usec + max(rel_usec, 0)
            shifted_entries.append(e_copy)

        blob_name = f"seed_transcripts/{conv_id}.json"
        storage_client = get_storage_client(project_id)
        bucket = storage_client.bucket(bucket_name)
        bucket.blob(blob_name).upload_from_string(
            json.dumps({"entries": shifted_entries}, indent=2), content_type="application/json"
        )

        body = {
            "conversationId": conv_id,
            "conversation": {
                "medium": "CHAT",
                "languageCode": "en-US",
                "agentId": item.get("agent_id", "cymbal-ces-bot"),
                "startTime": start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "labels": item.get("labels", {}),
                "dataSource": {
                    "gcsSource": {
                        "transcriptUri": f"gs://{bucket_name}/{blob_name}",
                    }
                },
            },
        }
        up = sess.post(f"{base_url}/{parent}/conversations:upload", headers=headers, json=body, timeout=30)
        if up.status_code != 200:
            return conv_id, f"UPLOAD_ERR {up.status_code}: {up.text[:160]}"
        op_name = up.json().get("name", "")
        for _ in range(30):
            time.sleep(1.5)
            op_r = sess.get(f"{base_url}/{op_name}", headers=headers, timeout=15)
            if op_r.status_code == 200 and op_r.json().get("done"):
                if "error" in op_r.json():
                    return conv_id, f"UPLOAD_ERR LRO: {op_r.json()['error'].get('message')}"
                break

    # 2. Ensure at least one AI Analysis exists on the conversation
    an_list = sess.get(f"{base_url}/{conv_name}/analyses", headers=headers, timeout=15)
    if an_list.status_code == 200 and an_list.json().get("analyses"):
        return conv_id, "ALREADY_ANALYZED"

    an_create = sess.post(
        f"{base_url}/{conv_name}/analyses",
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
    if an_create.status_code == 200:
        return conv_id, "ANALYSIS_STARTED"
    return conv_id, f"ANALYSIS_NOT_STARTED (HTTP {an_create.status_code})"


def main() -> None:
    cfg = load_env_file(REPO_ROOT / "deploy" / "config.env")
    project_id = os.environ.get("PROJECT_ID") or cfg.get("PROJECT_ID", "")
    location = os.environ.get("INSIGHTS_LOCATION") or cfg.get("INSIGHTS_LOCATION", "us-central1")
    bucket_name = os.environ.get("BUCKET_NAME") or cfg.get("BUCKET_NAME", f"{project_id}-gecx-data")

    seed_path = REPO_ROOT / "data" / "seed_transcripts.json"
    if not seed_path.exists():
        raise FileNotFoundError(f"Missing {seed_path}. Run scripts/generate_synthetic_data.py first.")

    items = json.loads(seed_path.read_text())
    print(f"📊 [Step 4] Seeding {len(items)} Plant Store conversations into CX Insights ({project_id}/{location})...")

    ok_count = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        futures = [
            pool.submit(seed_one_conversation, idx, item, project_id, location, bucket_name)
            for idx, item in enumerate(items)
        ]
        for fut in concurrent.futures.as_completed(futures):
            cid, status = fut.result()
            print(f"   • {cid}: {status}")
            if not status.startswith("UPLOAD_ERR"):
                ok_count += 1

    print(
        f"✅ [Step 4 Complete] {ok_count}/{len(items)} conversations seeded & analyzing in CX Insights!\n"
        f"   🔗 Console URL: https://ccai.cloud.google.com/insights/projects/{project_id}/locations/{location}/conversations"
    )


if __name__ == "__main__":
    main()
