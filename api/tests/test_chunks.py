import gzip
import json
import uuid

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    import storage
    monkeypatch.setattr(storage, "DATA_DIR", tmp_path)  # each test gets an empty data dir
    from main import app
    return TestClient(app)


def make_events(start_ts: int, n: int = 3, full_snapshot: bool = False, error: bool = False):
    events = [{"type": 3, "timestamp": start_ts + i, "data": {"source": 2}} for i in range(n)]
    if full_snapshot:
        events.insert(0, {"type": 2, "timestamp": start_ts, "data": {}})
    if error:
        events.append({"type": 6, "timestamp": start_ts + n,
                       "data": {"plugin": "rrweb/console@1", "payload": {"level": "error"}}})
    return events


def upload(client, sid, seq, events, encoding="gzip"):
    body = json.dumps({"session_id": sid, "seq": seq, "events": events}).encode()
    if encoding == "gzip":
        body = gzip.compress(body)
    return client.post(f"/sessions/{sid}/chunks?encoding={encoding}", content=body)


def test_store_and_manifest(client):
    sid = str(uuid.uuid4())
    assert upload(client, sid, 1, make_events(1000, full_snapshot=True)).status_code == 201
    assert upload(client, sid, 2, make_events(2000, error=True)).status_code == 201
    m = client.get(f"/sessions/{sid}/manifest").json()
    assert [c["seq"] for c in m["chunks"]] == [1, 2]
    assert m["chunks"][0]["has_full_snapshot"] is True
    assert m["error_count"] == 1
    assert m["started_at"] == 1000 and m["missing_seqs"] == []


def test_duplicate_chunk_is_ignored(client):
    sid = str(uuid.uuid4())
    upload(client, sid, 1, make_events(1000))
    r = upload(client, sid, 1, make_events(1000))
    assert r.status_code == 200 and r.json()["status"] == "duplicate"
    m = client.get(f"/sessions/{sid}/manifest").json()
    assert len(m["chunks"]) == 1 and m["event_count"] == 3


def test_out_of_order_chunks_are_sorted(client):
    sid = str(uuid.uuid4())
    for seq in (3, 1, 2):
        upload(client, sid, seq, make_events(seq * 1000))
    m = client.get(f"/sessions/{sid}/manifest").json()
    assert [c["seq"] for c in m["chunks"]] == [1, 2, 3]
    assert m["missing_seqs"] == []


def test_gap_is_reported(client):
    sid = str(uuid.uuid4())
    upload(client, sid, 1, make_events(1000))
    upload(client, sid, 3, make_events(3000))
    assert client.get(f"/sessions/{sid}/manifest").json()["missing_seqs"] == [2]


def test_identity_encoding_from_sendbeacon(client):
    sid = str(uuid.uuid4())
    assert upload(client, sid, 1, make_events(1000), encoding="identity").status_code == 201


def test_chunk_roundtrip(client):
    sid = str(uuid.uuid4())
    events = make_events(1000, full_snapshot=True)
    upload(client, sid, 1, events)
    r = client.get(f"/sessions/{sid}/chunks/1")
    assert r.status_code == 200 and r.json() == events


def test_list_sessions(client):
    a, b = str(uuid.uuid4()), str(uuid.uuid4())
    upload(client, a, 1, make_events(1000))
    upload(client, b, 1, make_events(5000))
    ids = [s["session_id"] for s in client.get("/sessions").json()]
    assert ids == [b, a]  # newest first


def test_invalid_session_id_rejected(client):
    r = client.post("/sessions/..%2F..%2Fetc/chunks", content=b"x")
    assert r.status_code in (400, 404)
    assert client.get("/sessions/not-a-uuid/manifest").status_code == 400


def test_unknown_session_404(client):
    assert client.get(f"/sessions/{uuid.uuid4()}/manifest").status_code == 404
    assert client.get(f"/sessions/{uuid.uuid4()}/chunks/1").status_code == 404


def test_malformed_body_400(client):
    sid = str(uuid.uuid4())
    assert client.post(f"/sessions/{sid}/chunks?encoding=gzip", content=b"not gzip").status_code == 400
    assert upload(client, sid, 1, []).status_code == 400  # empty chunk


def test_gzip_bomb_rejected(client, monkeypatch):
    import main
    monkeypatch.setattr(main, "MAX_JSON_BYTES", 1000)
    sid = str(uuid.uuid4())
    assert upload(client, sid, 1, make_events(1000, n=200)).status_code == 413
