"""Smoke test of the brand-wide operations against a running service. Synthetic data only.

Usage: python scripts/smoke_brandwide.py http://127.0.0.1:8099 <service-secret>
"""

from __future__ import annotations

import json
import sys
import time
import uuid
from hashlib import sha256

import httpx

BASE, SECRET = sys.argv[1], sys.argv[2]
H = {"X-Service-Secret": SECRET}
BRAND_ID = str(uuid.uuid4())
SNAPSHOT_ID = str(uuid.uuid4())


def run(op: str, payload: dict) -> dict:
    if op == "analyse_answers":
        pins = [
            {"record_type": "answer_revision", "record_id": answer["answer_id"], "revision": 1}
            for answer in payload["answers"]
        ]
    else:
        source_count = {
            "embed_texts": 0,
            "generate_questions": 0,
            "detect_conflicts": 3,
        }.get(op, 1)
        pins = [
            {"record_type": "source_revision", "record_id": str(uuid.uuid4()), "revision": 1}
            for _ in range(source_count)
        ]
    body = {
        "schema_version": 2,
        "request_id": str(uuid.uuid4()),
        "operation_type": f"ingestion.{op}",
        "brand_id": BRAND_ID,
        "snapshot_id": SNAPSHOT_ID,
        "input_hash": "sha256:"
        + sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
        "depends_on": pins,
        "input": payload,
    }
    t0 = time.time()
    r = httpx.post(f"{BASE}/v1/operations", json=body, headers=H, timeout=30)
    r.raise_for_status()
    oid = r.json()["operation_id"]
    while True:
        s = httpx.get(f"{BASE}/v1/operations/{oid}", headers=H, timeout=30).json()
        if s["state"] in ("succeeded", "failed", "cancelled"):
            break
        time.sleep(1)
        if time.time() - t0 > 300:
            return {"status": "timeout", "seconds": 300}
    out: dict = {"status": s["state"], "seconds": round(time.time() - t0, 1)}
    if s["state"] == "succeeded":
        out["output"] = httpx.get(f"{BASE}/v1/operations/{oid}/result", headers=H).json()["output"]
    else:
        out["error"] = s.get("error")
    return out


def show(name: str, res: dict) -> None:
    print(f"\n=== {name}: {res['status']} in {res['seconds']}s")
    print(json.dumps(res.get("output") or res.get("error"), indent=1)[:2200])


show(
    "detect_conflicts",
    run(
        "detect_conflicts",
        {
            "clusters": [
                {
                    "cluster_id": "c1",
                    "statements": [
                        {
                            "id": "s1",
                            "text": "Nile Soap Co. soap bars cost 80 EGP.",
                            "source": "price list",
                            "date": "2026-01-10",
                        },
                        {
                            "id": "s2",
                            "text": "Our soap bars cost 120 EGP each.",
                            "source": "website",
                            "date": "2026-09-02",
                        },
                        {
                            "id": "s3",
                            "text": "We make soap in Cairo.",
                            "source": "about page",
                            "date": None,
                        },
                    ],
                }
            ]
        },
    ),
)
show(
    "generate_questions",
    run(
        "generate_questions",
        {
            "brand_summary": (
                "Nile Soap Co. sells handmade olive oil soap in Cairo to women 25 to 45."
            ),
            "gaps": [
                {
                    "rank": 1,
                    "field_key": "p.offer.oneliner",
                    "why_it_matters": "Needed in every caption.",
                    "known_context": "Handmade olive oil soap",
                },
                {
                    "rank": 2,
                    "field_key": "p.stage",
                    "why_it_matters": "Sets tone and ambition.",
                },
            ],
            "conflicts": [
                {
                    "ids": ["s1", "s2"],
                    "topic": "soap price",
                    "explanation": "80 EGP versus 120 EGP",
                    "suggested_question": "",
                }
            ],
            "already_asked": [],
        },
    ),
)
show(
    "analyse_answers",
    run(
        "analyse_answers",
        {
            "answers": [
                {
                    "answer_id": str(uuid.uuid4()),
                    "field_key": "p.offer.oneliner",
                    "question": "What do you sell in one sentence?",
                    "answer_text": (
                        "We sell the best handmade soap in Egypt. Over 5000 customers love it."
                    ),
                },
                {
                    "answer_id": str(uuid.uuid4()),
                    "field_key": "p.stage",
                    "question": "How established is the brand?",
                    "answer_text": "Soon.",
                },
            ]
        },
    ),
)
show(
    "suggest_answers",
    run(
        "suggest_answers",
        {
            "questions": [
                {
                    "field_key": "p.geo",
                    "question": "Where is the brand based?",
                    "answer_type": "short",
                },
                {
                    "field_key": "p.stage",
                    "question": "What is the company's funding round?",
                    "answer_type": "short",
                },
            ],
            "evidence": [
                {
                    "id": "e1",
                    "text": "The business is based in Cairo.",
                    "quote": "in Cairo",
                    "source": "brand-guide.pdf",
                },
                {
                    "id": "e2",
                    "text": "The business has been operating since 2019.",
                    "quote": "since 2019",
                    "source": "brand-guide.pdf",
                },
            ],
        },
    ),
)
