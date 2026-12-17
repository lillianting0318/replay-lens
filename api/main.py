import asyncio
import json
import logging
import zlib
from collections import defaultdict

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware

import storage
from moments import build_digest, detect_moments
import summarize as summarizer

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger("replaylens")

app = FastAPI(title="ReplayLens API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:5174"],
    allow_methods=["*"],
    allow_headers=["*"],
)

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB on the wire
MAX_JSON_BYTES = 50 * 1024 * 1024  # 50 MB after decompression (gzip-bomb guard)

# One lock per session: two chunks of the same session arriving at the same time
# must not rebuild the manifest at the same moment.
_locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def _check_id(session_id: str) -> None:
    try:
        storage.session_dir(session_id)
    except ValueError:
        raise HTTPException(400, "invalid session id")


def _gunzip_limited(raw: bytes) -> bytes:
    d = zlib.decompressobj(wbits=16 + zlib.MAX_WBITS)  # 16+ = expect a gzip header
    out = d.decompress(raw, MAX_JSON_BYTES + 1)
    if len(out) > MAX_JSON_BYTES or d.unconsumed_tail:
        raise HTTPException(413, "chunk too large after decompression")
    return out


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/sessions/{session_id}/chunks", status_code=201)
async def upload_chunk(session_id: str, request: Request, response: Response, encoding: str = "gzip"):
    _check_id(session_id)
    raw = await request.body()
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "chunk too large")
    try:
        data = _gunzip_limited(raw) if encoding == "gzip" else raw
        chunk = json.loads(data)
        seq, events = int(chunk["seq"]), chunk["events"]
    except HTTPException:
        raise
    except (zlib.error, ValueError, KeyError, TypeError):
        raise HTTPException(400, "malformed chunk")
    if seq < 1 or not isinstance(events, list) or not events:
        raise HTTPException(400, "malformed chunk")

    async with _locks[session_id]:
        stored = storage.save_chunk(session_id, seq, events)

    if not stored:
        response.status_code = 200  # already have it: accept, change nothing
    log.info("chunk session=%s seq=%d events=%d wire=%dB %s",
             session_id[:8], seq, len(events), len(raw), "stored" if stored else "duplicate")
    return {"status": "stored" if stored else "duplicate", "seq": seq}


@app.get("/sessions")
def list_sessions():
    return storage.list_sessions()


@app.get("/sessions/{session_id}/manifest")
def get_manifest(session_id: str):
    _check_id(session_id)
    manifest = storage.load_manifest(session_id)
    if manifest is None:
        raise HTTPException(404, "session not found")
    return manifest


@app.get("/sessions/{session_id}/chunks/{seq}")
def get_chunk(session_id: str, seq: int):
    _check_id(session_id)
    blob = storage.read_chunk_gz(session_id, seq)
    if blob is None:
        raise HTTPException(404, "chunk not found")
    # Send the stored gzip bytes as-is; the browser decompresses them automatically.
    return Response(content=blob, media_type="application/json",
                    headers={"Content-Encoding": "gzip", "Cache-Control": "public, max-age=31536000, immutable"})

@app.get("/sessions/{session_id}/moments")
def get_moments(session_id: str):
    _check_id(session_id)
    events = storage.load_events(session_id)
    if events is None:
        raise HTTPException(404, "session not found")
    return detect_moments(events)

@app.get("/sessions/{session_id}/summary")
def get_summary(session_id: str, refresh: bool = False):
    _check_id(session_id)
    events = storage.load_events(session_id)
    if events is None:
        raise HTTPException(404, "session not found")
    digest = build_digest(events)
    try:
        return summarizer.summarize(storage.session_dir(session_id), digest, refresh=refresh)
    except RuntimeError as e:  # no API key
        raise HTTPException(503, str(e))
    except Exception as e:  # LLM unreachable or returned something unusable
        raise HTTPException(502, f"summary failed: {e}")