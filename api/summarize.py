"""AI session summary where every sentence must point at real evidence.

1. build_digest() turns the session into a numbered timeline (steps, clicks, moments).
2. The LLM writes a short summary as JSON: each sentence carries ts_ms and kind.
3. validate() checks every sentence against the digest. A sentence is hidden unless
   an event of the claimed kind exists within ±500 ms of its timestamp, the words it uses
   ("error", "nothing happened", ...) match what happened there, and any element it names
   in quotes appears in that evidence.
"""
import hashlib
import json
import os
import re
import time
from pathlib import Path

import httpx

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
PROMPT_VERSION = "v2"
TOLERANCE_MS = 500
KINDS = {"step", "click", "dead_click", "rage_click", "error", "idle"}

# Words that make a claim. If a sentence uses them, the evidence must back that claim.
CLAIM_WORDS = {
    "error": ["error", "fail", "crash", "exception", "timeout", "timed out"],
    "rage_click": ["rage", "rapid", "frustrat"],
    "dead_click": ["nothing happen", "no response", "unresponsive", "did nothing", "dead click",
                   "no effect", "didn't respond", "did not respond"],
    "idle": ["idle", "inactive", "no activity", "without any activity"],
}
# A quoted name: the opening quote follows a space or start of text (so "didn't" is not a quote)
QUOTED = re.compile(r"(?:^|(?<=[\s(\[]))['\u2018\u201c\"]([^'\u2019\u201d\"]{1,60})['\u2019\u201d\"](?=[\s.,;:!?)\]]|$)")

SYSTEM_PROMPT = """You are a UX analyst. You summarize one recorded user session for a product team.
You get a numbered timeline. Write 3 to 6 short sentences in chronological order.
Rules:
- Each sentence describes ONE timeline item and copies that item's offset into "ts_ms" exactly.
- "kind" is that item's kind: one of step, click, dead_click, rage_click, error, idle.
- When you name a button or element, quote it in single quotes exactly as written in the timeline.
- Do not write times, timestamps, or "ms" in the text; the UI already shows the time.
- Focus on where the user struggled (errors, rage clicks, dead clicks, idle time) and how the session ended.
- Do not guess causes or intentions that the timeline does not show.
Return JSON only: {"sentences": [{"text": "...", "ts_ms": 1234, "kind": "error"}]}"""


def _api_key() -> str | None:
    key = os.environ.get("GROQ_API_KEY")
    env_file = Path(__file__).parent / ".env"
    if not key and env_file.exists():
        for line in env_file.read_text().splitlines():
            if line.startswith("GROQ_API_KEY="):
                key = line.split("=", 1)[1].strip().strip('"').strip("'")
    return key or None


def model_name() -> str:
    return os.environ.get("REPLAYLENS_MODEL", "openai/gpt-oss-120b")


def digest_to_prompt(digest: list[dict]) -> str:
    lines = []
    for x in digest:
        extra = f" (lasted {x['duration_ms'] // 1000} s)" if "duration_ms" in x else ""
        lines.append(f"{x['id']}. [{x['offset_ms']} ms] {x['kind']}: {x['text']}{extra}")
    return "Session timeline:\n" + "\n".join(lines)


def call_llm(digest: list[dict]) -> list[dict]:
    key = _api_key()
    if not key:
        raise RuntimeError("GROQ_API_KEY is not set (export it or put it in api/.env)")
    res = httpx.post(
        GROQ_URL,
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": model_name(),
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": digest_to_prompt(digest)},
            ],
        },
        timeout=60,
    )
    res.raise_for_status()
    content = res.json()["choices"][0]["message"]["content"]
    return json.loads(content).get("sentences", [])


def validate(sentences: list[dict], digest: list[dict]) -> list[dict]:
    """Check every sentence against the digest. Never trusts the LLM's own claims."""
    out = []
    for s in sentences:
        text = str(s.get("text", "")).strip()
        kind = str(s.get("kind", "")).strip()
        try:
            ts = int(s.get("ts_ms"))
        except (TypeError, ValueError):
            out.append({"text": text, "ts_ms": None, "kind": kind, "verified": False,
                        "reason": "no valid timestamp", "evidence_item_ids": []})
            continue

        near = [x for x in digest if abs(x["offset_ms"] - ts) <= TOLERANCE_MS]
        reason = None
        if kind not in KINDS:
            reason = f"unknown kind '{kind}'"
        elif not near:
            reason = f"no event within ±{TOLERANCE_MS} ms of {ts} ms"
        elif not any(x["kind"] == kind for x in near):
            reason = f"no {kind} at {ts} ms (found: {', '.join(sorted({x['kind'] for x in near}))})"
        else:
            low = text.lower()
            for claim, words in CLAIM_WORDS.items():
                if any(w in low for w in words) and not any(x["kind"] == claim for x in near):
                    reason = f"sentence claims {claim}, but there is no {claim} at {ts} ms"
                    break
            if reason is None:
                evidence_text = " ".join(x["text"] for x in near).lower()
                for name in QUOTED.findall(text):
                    if name.strip().lower() not in evidence_text:
                        reason = f"mentions '{name}', which does not appear in the evidence at {ts} ms"
                        break

        matched = [x["id"] for x in near if x["kind"] == kind]
        out.append({"text": text, "ts_ms": ts, "kind": kind, "verified": reason is None,
                    "reason": reason, "evidence_item_ids": matched if reason is None else []})
    return out


def cache_key(digest: list[dict]) -> str:
    raw = json.dumps(digest, sort_keys=True) + model_name() + PROMPT_VERSION
    return hashlib.sha256(raw.encode()).hexdigest()


def summarize(session_dir: Path, digest: list[dict], refresh: bool = False, llm=None) -> dict:
    """Return a cached summary if the session and model haven't changed; otherwise call the LLM."""
    cache = session_dir / "summary.json"
    key = cache_key(digest)
    if cache.exists() and not refresh:
        cached = json.loads(cache.read_text())
        if cached.get("cache_key") == key:
            return cached
    checked = validate((llm or call_llm)(digest), digest)
    result = {
        "model": model_name(),
        "prompt_version": PROMPT_VERSION,
        "generated_at": int(time.time() * 1000),
        "cache_key": key,
        "stats": {"total": len(checked), "verified": sum(c["verified"] for c in checked),
                  "rejected": sum(not c["verified"] for c in checked)},
        "sentences": checked,
    }
    cache.write_text(json.dumps(result, indent=2))
    return result
