"""File-based storage for recorded sessions.

Layout:
    data/sessions/<session_id>/chunk-00001.json.gz   one file per uploaded chunk
    data/sessions/<session_id>/manifest.json         index of the chunks, rebuilt on every write
"""
import gzip
import json
import os
import re
import tempfile
from pathlib import Path

DATA_DIR = Path(os.environ.get("REPLAYLENS_DATA", Path(__file__).parent / "data"))
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

FULL_SNAPSHOT = 2
PLUGIN = 6


def session_dir(session_id: str) -> Path:
    # Only accept UUIDs: the id becomes part of a file path, so anything else
    # (for example "../../etc") could write outside the data directory.
    if not UUID_RE.match(session_id):
        raise ValueError("invalid session id")
    return DATA_DIR / "sessions" / session_id


def chunk_path(session_id: str, seq: int) -> Path:
    return session_dir(session_id) / f"chunk-{seq:05d}.json.gz"


def _summarize_chunk(seq: int, events: list[dict], size: int) -> dict:
    stamps = [e["timestamp"] for e in events]
    errors = sum(
        1 for e in events
        if e.get("type") == PLUGIN
        and e.get("data", {}).get("payload", {}).get("level") == "error"
    )
    return {
        "seq": seq,
        "events": len(events),
        "first_ts": min(stamps),
        "last_ts": max(stamps),
        "bytes": size,
        "has_full_snapshot": any(e.get("type") == FULL_SNAPSHOT for e in events),
        "errors": errors,
    }


def _write_atomic(path: Path, text: str) -> None:
    # Write to a temp file, then rename. A reader never sees a half-written manifest,
    # and a crash mid-write leaves the old manifest intact.
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def save_chunk(session_id: str, seq: int, events: list[dict]) -> bool:
    """Store one chunk. Returns False if this seq was already stored (duplicate)."""
    path = chunk_path(session_id, seq)
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = gzip.compress(json.dumps(events).encode())
    path.write_bytes(blob)
    _rebuild_manifest(session_id)
    return True


def _rebuild_manifest(session_id: str) -> dict:
    sdir = session_dir(session_id)
    chunks = []
    for p in sorted(sdir.glob("chunk-*.json.gz")):
        seq = int(p.name[6:11])
        events = json.loads(gzip.decompress(p.read_bytes()))
        chunks.append(_summarize_chunk(seq, events, p.stat().st_size))
    chunks.sort(key=lambda c: c["seq"])  # out-of-order uploads still give a sorted manifest

    seqs = [c["seq"] for c in chunks]
    missing = sorted(set(range(1, max(seqs) + 1)) - set(seqs)) if seqs else []
    started = min(c["first_ts"] for c in chunks)
    ended = max(c["last_ts"] for c in chunks)
    manifest = {
        "session_id": session_id,
        "started_at": started,
        "ended_at": ended,
        "duration_ms": ended - started,
        "event_count": sum(c["events"] for c in chunks),
        "error_count": sum(c["errors"] for c in chunks),
        "bytes": sum(c["bytes"] for c in chunks),
        "missing_seqs": missing,  # gaps: chunks we never received (yet)
        "chunks": chunks,
    }
    _write_atomic(sdir / "manifest.json", json.dumps(manifest, indent=2))
    return manifest


def load_manifest(session_id: str) -> dict | None:
    path = session_dir(session_id) / "manifest.json"
    return json.loads(path.read_text()) if path.exists() else None


def list_sessions() -> list[dict]:
    root = DATA_DIR / "sessions"
    if not root.exists():
        return []
    out = []
    for mpath in root.glob("*/manifest.json"):
        m = json.loads(mpath.read_text())
        out.append({k: m[k] for k in
                    ("session_id", "started_at", "duration_ms", "event_count", "error_count", "bytes")}
                   | {"chunk_count": len(m["chunks"]), "missing_seqs": m["missing_seqs"]})
    return sorted(out, key=lambda s: s["started_at"], reverse=True)


def read_chunk_gz(session_id: str, seq: int) -> bytes | None:
    path = chunk_path(session_id, seq)
    return path.read_bytes() if path.exists() else None

def load_events(session_id):
    """All events of a session, chunks in seq order, sorted by timestamp (stable)."""
    m = load_manifest(session_id)
    if m is None:
        return None
    events = []
    for c in m["chunks"]:
        events.extend(json.loads(gzip.decompress(chunk_path(session_id, c["seq"]).read_bytes())))
    events.sort(key=lambda e: e["timestamp"])
    return events