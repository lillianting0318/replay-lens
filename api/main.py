import gzip
import json

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="ReplayLens API")

# 兩個前端跑在不同的 port，瀏覽器預設會擋跨來源請求，要明確允許
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:5174"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok"}


# M1 stub: receive a chunk and print what arrived. M2 replaces this with real storage.
@app.post("/sessions/{session_id}/chunks")
async def upload_chunk(session_id: str, request: Request, encoding: str = "gzip"):
    raw = await request.body()
    data = gzip.decompress(raw) if encoding == "gzip" else raw
    chunk = json.loads(data)
    types = {}
    for e in chunk["events"]:
        types[e["type"]] = types.get(e["type"], 0) + 1
    print(
        f"[chunk] session={session_id[:8]} seq={chunk['seq']} events={len(chunk['events'])} "
        f"types={types} wire={len(raw)}B json={len(data)}B encoding={encoding}"
    )
    return {"ok": True}
