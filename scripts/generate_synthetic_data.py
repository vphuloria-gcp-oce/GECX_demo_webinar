#!/usr/bin/env python3
"""Deterministic story-driven synthetic conversation generator for CX Insights.

Follows the `customer-demo-packager` Story-Driven Synthetic Data standard:
- Compact & scannable volume: 25 multi-turn Plant Store conversations.
- Three distinct, contrasting call-driver storylines for CX Insights dashboards:
  1. Cold-Weather Transit Leaf Damage (10 chats) — Negative opening sentiment
     shifting strongly positive when human specialists apply the VIP Cold-Shock
     Replacement + Ceramic Planter Retention override.
  2. Pet-Safe Low-Light Plant Consultations (9 chats) — High positive sentiment
     around cat/dog non-toxic plant recommendations (Calathea, Parlor Palm,
     Cast Iron Plant).
  3. Ceramic Planter Drainage & Acclimation Care (6 chats) — Neutral-to-positive
     educational support on silicone drainage plugs and filtered watering.
"""

from __future__ import annotations

import json
import pathlib

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
OUTPUT_PATH = REPO_ROOT / "data" / "seed_transcripts.json"


def _make_entries(turns: list[tuple[str, str]]) -> list[dict]:
    """Convert [(role, text), ...] into CCAI Insights CHAT JSON format."""
    entries = []
    ts_usec = 1_000_000
    for role, text in turns:
        entries.append(
            {
                "role": role,
                "user_id": 1 if role == "CUSTOMER" else 2,
                "text": text,
                "start_timestamp_usec": ts_usec,
            }
        )
        ts_usec += 12_000_000  # 12 seconds per turn
    return entries


def build_seed_dataset() -> list[dict]:
    conversations: list[dict] = []

    # Storyline A: Cold-Weather Transit Leaf Damage (10 conversations)
    cold_cases = [
        ("conv-cold-01", "Calathea Orbifolia", "ORD-8801", "Seattle", "AGENT_RESOLVED"),
        ("conv-cold-02", "Calathea Medallion", "ORD-8805", "Chicago", "AGENT_RESOLVED"),
        ("conv-cold-03", "Maranta Red Prayer Plant", "ORD-8812", "Boston", "AGENT_RESOLVED"),
        ("conv-cold-04", "Alocasia Polly", "ORD-8819", "Minneapolis", "AGENT_RESOLVED"),
        ("conv-cold-05", "Calathea Orbifolia", "ORD-8823", "Denver", "AGENT_RESOLVED"),
        ("conv-cold-06", "Stromanthe Triostar", "ORD-8829", "Detroit", "AGENT_RESOLVED"),
        ("conv-cold-07", "Calathea Rattlesnake", "ORD-8831", "Toronto", "BOT_CONTAINED"),
        ("conv-cold-08", "Calathea Orbifolia", "ORD-8834", "Portland", "AGENT_RESOLVED"),
        ("conv-cold-09", "Fern Crispy Wave", "ORD-8838", "Buffalo", "BOT_CONTAINED"),
        ("conv-cold-10", "Calathea Makoyana", "ORD-8840", "Madison", "AGENT_RESOLVED"),
    ]
    for cid, plant, order_id, city, outcome in cold_cases:
        if outcome == "AGENT_RESOLVED":
            turns = [
                ("CUSTOMER", f"Hi, my {plant} from order {order_id} just arrived in {city} and the outer leaves are brown and curling! I paid $68 with the white ceramic planter and I am really disappointed."),
                ("AGENT", f"I am so sorry your {plant} suffered cold-weather transit shock on its way to {city}! Because your order includes our Matte White Ceramic Planter, let me connect you directly with a Plant Care Specialist for a VIP replacement override."),
                ("CUSTOMER", "Do I have to pack up and mail back this heavy ceramic pot just to get a healthy plant?"),
                ("AGENT", f"Not at all! I see your full chat and order {order_id} right here. Under our VIP Cold-Shock Arrival Guarantee, I have shipped a brand-new {plant} with a 72-hour thermal heat pack at zero cost, you may keep the original white ceramic planter, and I added a $15 Plant Care Credit to your account."),
                ("CUSTOMER", "Oh wow, thank you so much! Keeping the ceramic pot and adding a heat pack makes this super easy. I really appreciate the fast help!"),
                ("AGENT", "You are very welcome! Pro tip: trim just the crispy brown leaf margins on your first plant—the healthy roots often sprout bonus leaves in a few weeks. Have a wonderful day!"),
            ]
        else:
            turns = [
                ("CUSTOMER", f"Hello, my {plant} ({order_id}) arrived in {city} with two slightly yellow outer leaves from the cold truck. It was a $38 nursery pot."),
                ("AGENT", f"I'm sorry about the chilly transit to {city}! Since your {plant} is under our $50 self-service guarantee, I just processed a free insulated replacement shipment with a 72-hour heat pack—no return needed!"),
                ("CUSTOMER", "That was effortless, thank you Cymbal Plant Store!"),
            ]
        conversations.append(
            {
                "conversation_id": cid,
                "story_segment": "Cold-Weather Transit Leaf Damage",
                "agent_id": "cymbal-specialist-01" if outcome == "AGENT_RESOLVED" else "cymbal-ces-bot",
                "labels": {"category": "cold_damage", "city": city.lower(), "outcome": outcome.lower()},
                "entries": _make_entries(turns),
            }
        )

    # Storyline B: Pet-Safe Low-Light Consultations (9 conversations)
    pet_cases = [
        ("conv-pet-01", "cat", "Mochi", "Calathea Orbifolia", "Parlor Palm"),
        ("conv-pet-02", "kitten", "Luna", "Cast Iron Plant", "Spider Plant"),
        ("conv-pet-03", "golden retriever", "Biscuit", "Money Tree", "Parlor Palm"),
        ("conv-pet-04", "two indoor cats", "Nori and Tofu", "Calathea Rattlesnake", "Boston Fern"),
        ("conv-pet-05", "curious puppy", "Ollie", "Spider Plant", "Cast Iron Plant"),
        ("conv-pet-06", "senior cat", "Cleo", "Parlor Palm", "Calathea Orbifolia"),
        ("conv-pet-07", "rescue cat", "Pepper", "Money Tree", "Spider Plant"),
        ("conv-pet-08", "dachshund", "Bruno", "Cast Iron Plant", "Calathea Medallion"),
        ("conv-pet-09", "ragdoll cat", "Waffles", "Calathea Orbifolia", "Money Tree"),
    ]
    for cid, pet_type, pet_name, rec1, rec2 in pet_cases:
        turns = [
            ("CUSTOMER", f"Hi! I want a lush indoor plant for my shaded living room, and I have a {pet_type} named {pet_name} who loves chewing leaves. Is a Monstera or ZZ plant safe?"),
            ("AGENT", f"Great catch asking first! Both Monstera and ZZ Plants are toxic if chewed by {pet_name}. Based on your shaded living room and pet-safety profile, I recommend our 100% ASPCA non-toxic {rec1} or {rec2}."),
            ("CUSTOMER", f"I had no idea ZZ plants were toxic! Let's go with the {rec1}. Is it hard to care for?"),
            ("AGENT", f"The {rec1} thrives in medium-to-low indirect light and just likes filtered water when the top inch of soil feels lightly damp—completely safe for {pet_name}! Would you like it in our 6-inch Matte White Ceramic Planter?"),
            ("CUSTOMER", "Yes please! Love that you remembered pet safety right away."),
        ]
        conversations.append(
            {
                "conversation_id": cid,
                "story_segment": "Pet-Safe Low-Light Consultations",
                "agent_id": "cymbal-ces-bot",
                "labels": {"category": "pet_safe_consultation", "outcome": "bot_contained"},
                "entries": _make_entries(turns),
            }
        )

    # Storyline C: Ceramic Planter Drainage & Acclimation Care (6 conversations)
    care_cases = [
        ("conv-care-01", "Fiddle Leaf Fig", "ORD-9015"),
        ("conv-care-02", "Low-Light Office Trio", "ORD-9104"),
        ("conv-care-03", "Parlor Palm", "ORD-7410"),
        ("conv-care-04", "Money Tree", "ORD-9120"),
        ("conv-care-05", "Cast Iron Plant", "ORD-9144"),
        ("conv-care-06", "Spider Plant", "ORD-9158"),
    ]
    for cid, plant, order_id in care_cases:
        turns = [
            ("CUSTOMER", f"Quick question about my {plant} from order {order_id}: does the 6-inch matte white ceramic planter have a drainage hole at the bottom?"),
            ("AGENT", f"Yes! Every Cymbal 6-inch Matte White Ceramic Planter includes a bottom drainage hole fitted with a removable silicone plug. Take the plug out when watering over a sink, let excess water drain for 10 minutes, and pop the plug back in to protect your furniture."),
            ("CUSTOMER", "Oh I see the little silicone plug underneath now! How often should I water during winter?"),
            ("AGENT", f"During winter indoor heating months, check the top 1 to 2 inches of coco-coir soil every 7–10 days before watering your {plant}, and keep it away from hot air vents."),
            ("CUSTOMER", "Super clear and helpful, thanks!"),
        ]
        conversations.append(
            {
                "conversation_id": cid,
                "story_segment": "Planter Drainage & Care",
                "agent_id": "cymbal-ces-bot",
                "labels": {"category": "planter_care", "outcome": "bot_contained"},
                "entries": _make_entries(turns),
            }
        )

    return conversations


def main() -> None:
    dataset = build_seed_dataset()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(dataset, indent=2) + "\n")
    print(f"✅ Generated {len(dataset)} story-driven Plant Store transcripts -> {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
