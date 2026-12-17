# ReplayLens

A mini session-replay tool: record what users do in a web page, replay it with a timeline,
auto-detect the moments worth watching, and summarize a session with an LLM whose every
sentence is checked against the recorded events.

Built to learn how session replay works end to end: browser instrumentation, chunked
ingestion, storage, playback, and AI-assisted investigation.

```
demo-site/  (Vite + TypeScript)   rrweb capture with input masking → gzip chunks every 5 s
     │  POST /sessions/{id}/chunks
api/        (FastAPI, Python)     chunk storage + per-session manifest, moment detection,
     │                            AI summary + evidence validator
     │  GET /sessions, /manifest, /chunks/{seq}, /moments, /summary
player/     (React + TypeScript)  session list, replay with event timeline, moments panel,
                                  AI summary with links back to the evidence
```

## What it does

**Capture** (`demo-site/src/recorder.ts`)
- Records DOM snapshots and user interactions with [rrweb](https://github.com/rrweb-io/rrweb), plus console errors.
- `maskAllInputs`: typed values are replaced with `*` **in the browser**, before anything is sent.
- Buffers events and sends a chunk every 5 s or 50 events, gzip-compressed (about 19% of the raw size in tests).
- Each chunk has a sequence number assigned once; failed uploads are retried with the same number. When the tab is hidden or closed, the rest goes out with `sendBeacon`.

**Storage** (`api/storage.py`, `api/main.py`)
- One gzip file per chunk plus a `manifest.json` per session: time range, event and error counts, which chunk holds the full snapshot, and missing chunks.
- Idempotent uploads (a repeated sequence number is ignored), out-of-order chunks sorted, atomic manifest writes, one lock per session.
- Input checks: session ids must be UUIDs (no path traversal), upload size limit, and a limit on decompressed size (gzip bombs).

**Playback** (`player/`)
- Uses the rrweb `Replayer` directly with a custom timeline: clicks, step changes and errors as markers, downloaded range shown like a buffer bar.
- Starts playing as soon as chunk 1 (the full snapshot) arrives and prefetches the rest in the background.
- Sessions that can't be replayed (missing first chunk) or have gaps get a clear message instead of a blank screen.

**Moments** (`api/moments.py`)
- Rage clicks, dead clicks, errors (linked to the click just before them) and idle time, each with the ids of the events that prove it.
- Element names come from a small in-memory copy of the recorded DOM, so a moment reads "Dead click on 'Apply'", not "node 42".

**AI summary** (`api/summarize.py`)
- The session becomes a numbered timeline; the LLM writes 3–6 sentences as JSON, each with a timestamp and a kind.
- A validator checks every sentence: an event of that kind within ±500 ms, claim words ("error", "nothing happened") backed by the evidence, and quoted element names present in it. Sentences that fail are hidden; the rest link to their moment in the replay.
- Cached by a hash of the timeline, model and prompt version.

## Evaluation

All numbers come from small, hand-labeled data (5 recorded sessions). They show the method, not production accuracy.

**Moment detection** (`api/eval/eval_moments.py`, labels in `api/eval/moment_labels.json`)

| Version | Precision | Recall | Notes |
|---|---|---|---|
| v1 | 0.86 | 1.00 | one stall split into several dead clicks; text selection inside an input flagged as a rage click |
| v2.2 | 1.00 | 1.00 | merge repeated dead clicks; drop click bursts that stay entirely inside a form field |

The rules were tuned on these same 5 sessions, so the v2.2 numbers are optimistic. Held-out evaluation: _to do_.

**AI summary validator** (`api/eval/eval_summary.py`, `api/eval/perturb_summary.py`)
- Human review of real LLM output: 24/24 sentences correct.
- Perturbation test (correct sentences deliberately broken: wrong time, wrong kind, invented error or "nothing happened", wrong element name): **128/128 rejected**; controls (small time shift, rewording): **48/48 kept**.
- Limitation: the validator checks time, kind, claim words and names. A sentence where all of those are right but the meaning is wrong would pass.

## Privacy

- Typed input is masked in the browser; the server never receives it.
- Text already shown on the page (names, order contents) is still recorded. A real deployment would add element-level masking or blocking, retention limits, deletion on request, and access control on replays.
- Recorded sessions live in `api/data/`, which is not committed.

## Run it

Requirements: Node 20+, Python 3.11+, a [Groq](https://console.groq.com) API key for summaries (optional).

```bash
# API (port 8000)
cd api
python -m venv .venv && source .venv/bin/activate
pip install fastapi "uvicorn[standard]" httpx pytest
echo "GROQ_API_KEY=your_key" > .env          # optional, for AI summaries
uvicorn main:app --reload --port 8000

# Demo site to record (port 5173)
cd demo-site && npm install && npm run dev -- --port 5173

# Player (port 5174)
cd player && npm install && npm run dev -- --port 5174
```

Open http://localhost:5173 in a new tab and go through the checkout (the coupon "Apply" button does nothing and the first "Place order" fails on purpose), then open http://localhost:5174.

Tests: `cd api && pytest -q` (42 tests).

## Stack

TypeScript, React, Vite, rrweb · Python, FastAPI, pytest · Groq (`openai/gpt-oss-120b`)
