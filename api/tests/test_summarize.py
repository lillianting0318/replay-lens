import json
import uuid

import pytest
from fastapi.testclient import TestClient

import summarize
from summarize import validate

DIGEST = [
    {"id": 1, "offset_ms": 600, "kind": "click", "text": "Clicked 'Apply'"},
    {"id": 2, "offset_ms": 600, "kind": "rage_click", "text": "Rage click: 4 clicks on 'Apply' within 1 s"},
    {"id": 3, "offset_ms": 2300, "kind": "dead_click", "text": "Dead click on 'Apply': nothing changed"},
    {"id": 4, "offset_ms": 3900, "kind": "idle", "text": "Idle for 14 s", "duration_ms": 14000},
    {"id": 5, "offset_ms": 6900, "kind": "step", "text": "Moved to step 'payment'"},
    {"id": 6, "offset_ms": 18700, "kind": "error",
     "text": "Error after clicking 'Place order': PaymentService: gateway timeout"},
]


def one(text, ts, kind):
    return validate([{"text": text, "ts_ms": ts, "kind": kind}], DIGEST)[0]


def test_grounded_sentence_is_verified():
    r = one("The order failed with a gateway timeout after clicking 'Place order'.", 18700, "error")
    assert r["verified"] and r["evidence_item_ids"] == [6]


def test_small_timestamp_drift_is_ok():
    assert one("The user rage-clicked 'Apply'.", 900, "rage_click")["verified"]


def test_timestamp_with_no_event_is_rejected():
    r = one("The user scrolled down.", 10_000, "click")
    assert not r["verified"] and "no event" in r["reason"]


def test_wrong_kind_at_timestamp_is_rejected():
    r = one("An error appeared.", 2300, "error")
    assert not r["verified"] and "no error" in r["reason"]


def test_claim_word_must_match_evidence():
    # Kind says dead_click (true), but the text also claims an error that did not happen there.
    r = one("Clicking 'Apply' did nothing and caused an error.", 2300, "dead_click")
    assert not r["verified"] and "claims error" in r["reason"]


def test_wrong_element_name_is_rejected():
    r = one("The user clicked 'Checkout' repeatedly in frustration.", 600, "rage_click")
    assert not r["verified"] and "'Checkout'" in r["reason"]


def test_contraction_is_not_a_quote():
    assert one("'Apply' didn't respond to the click.", 2300, "dead_click")["verified"]


def test_unknown_kind_and_bad_timestamp():
    assert not one("Something happened.", 600, "magic")["verified"]
    assert not validate([{"text": "x", "ts_ms": "soon", "kind": "click"}], DIGEST)[0]["verified"]


def test_summary_is_cached(tmp_path):
    calls = []

    def fake_llm(digest):
        calls.append(1)
        return [{"text": "The payment failed.", "ts_ms": 18700, "kind": "error"},
                {"text": "The user was idle.", "ts_ms": 12000, "kind": "idle"}]

    r1 = summarize.summarize(tmp_path, DIGEST, llm=fake_llm)
    r2 = summarize.summarize(tmp_path, DIGEST, llm=fake_llm)
    assert len(calls) == 1 and r1 == r2
    assert r1["stats"] == {"total": 2, "verified": 1, "rejected": 1}
    summarize.summarize(tmp_path, DIGEST, refresh=True, llm=fake_llm)
    assert len(calls) == 2


def test_endpoint_without_api_key_returns_503(tmp_path, monkeypatch):
    import gzip
    import storage
    monkeypatch.setattr(storage, "DATA_DIR", tmp_path)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(summarize, "_api_key", lambda: None)
    from main import app
    client = TestClient(app)
    sid = str(uuid.uuid4())
    events = [{"type": 2, "timestamp": 1000, "data": {"node": {"type": 0, "id": 1, "childNodes": []}}}]
    body = gzip.compress(json.dumps({"session_id": sid, "seq": 1, "events": events}).encode())
    client.post(f"/sessions/{sid}/chunks?encoding=gzip", content=body)
    r = client.get(f"/sessions/{sid}/summary")
    assert r.status_code == 503 and "GROQ_API_KEY" in r.json()["detail"]
