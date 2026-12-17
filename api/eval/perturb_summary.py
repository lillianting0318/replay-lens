"""Stress-test the summary validator with deliberately broken sentences.

The real LLM summaries were all correct, so they cannot show what the validator catches.
This takes every sentence a human marked correct (human_ok = 1 in summary_review.csv),
breaks it in ways LLMs typically go wrong, and checks how many broken versions the
validator rejects. It also makes harmless changes (controls) that should still pass.

Run from api/ after eval_summary.py generate + filling human_ok:
    python eval/perturb_summary.py
No LLM calls: it reuses the cached summaries and the recorded events.
"""
import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import storage  # noqa: E402
from moments import build_digest  # noqa: E402
from summarize import QUOTED, validate  # noqa: E402

HERE = Path(__file__).parent
FAKE_ELEMENT = "Checkout now"
OTHER_KIND = {"error": "dead_click", "dead_click": "error", "rage_click": "idle",
              "idle": "rage_click", "step": "error", "click": "error"}


def perturbations(s):
    """Yield (name, should_pass, broken_sentence)."""
    text, ts, kind = s["text"], int(s["ts_ms"]), s["kind"]
    # Controls: the meaning is unchanged, so a good validator keeps them.
    yield "control: time +300 ms", True, {**s, "ts_ms": ts + 300}
    yield "control: reworded", True, {**s, "text": "In this session, " + text[0].lower() + text[1:]}
    # Broken: typical LLM mistakes.
    yield "wrong time (+5 s)", False, {**s, "ts_ms": ts + 5000}
    yield "wrong time (-5 s)", False, {**s, "ts_ms": max(0, ts - 5000)}
    yield "wrong kind", False, {**s, "kind": OTHER_KIND[kind]}
    if kind != "error":
        yield "invented error", False, {**s, "text": text.rstrip(".") + ", which caused an error."}
    if kind not in ("dead_click", "rage_click"):
        yield "invented 'nothing happened'", False, {**s, "text": text.rstrip(".") + ", but nothing happened."}
    names = QUOTED.findall(text)
    if names:
        swapped = re.sub(re.escape(names[0]), FAKE_ELEMENT, text, count=1)
        yield "wrong element name", False, {**s, "text": swapped}


def main():
    rows = [r for r in csv.DictReader((HERE / "summary_review.csv").open()) if r["human_ok"].strip() == "1"]
    full_ids = {}
    for sid in json.loads((HERE / "moment_labels.json").read_text()):
        full_ids[sid[:8]] = sid
    digests = {}
    stats = defaultdict(lambda: [0, 0])  # name -> [passed_as_expected, total]
    examples = defaultdict(list)
    for r in rows:
        sid = full_ids.get(r["session"])
        if sid is None:
            continue
        if sid not in digests:
            digests[sid] = build_digest(storage.load_events(sid))
        base = {"text": r["text"], "ts_ms": int(r["ts_ms"]), "kind": r["kind"]}
        for name, should_pass, broken in perturbations(base):
            got = validate([broken], digests[sid])[0]["verified"]
            stats[name][1] += 1
            if got == should_pass:
                stats[name][0] += 1
            elif len(examples[name]) < 2:
                examples[name].append(f"{r['session']} @{broken['ts_ms']} [{broken['kind']}] {broken['text']}")

    print(f"base sentences (human_ok = 1): {len(rows)}\n")
    print(f"{'perturbation':<30}{'expected':>10}{'as expected':>14}")
    broken_ok = broken_n = control_ok = control_n = 0
    for name, (ok, n) in stats.items():
        expected = "pass" if name.startswith("control") else "reject"
        print(f"{name:<30}{expected:>10}{f'{ok}/{n}':>14}")
        if name.startswith("control"):
            control_ok += ok; control_n += n
        else:
            broken_ok += ok; broken_n += n
    print(f"\nbroken sentences caught:  {broken_ok}/{broken_n} = {broken_ok / broken_n:.2f}")
    print(f"controls kept:            {control_ok}/{control_n} = {control_ok / control_n:.2f}")
    for name, ex in examples.items():
        print(f"\nnot as expected — {name}:")
        for e in ex:
            print("  " + e)


if __name__ == "__main__":
    main()
