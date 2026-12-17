"""Measure the summary validator against human judgment.

Step 1  python eval/eval_summary.py generate      → writes eval/summary_review.csv
        (one row per sentence, for every session in moment_labels.json)
Step 2  open the CSV, watch each replay, fill the column human_ok with 1 (sentence is true)
        or 0 (sentence is wrong or unsupported). Judge the TEXT, not the validator's verdict.
Step 3  python eval/eval_summary.py score         → how well the validator agrees with you
"""
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import storage  # noqa: E402
import summarize  # noqa: E402
from moments import build_digest  # noqa: E402

HERE = Path(__file__).parent
CSV_PATH = HERE / "summary_review.csv"
FIELDS = ["session", "ts_ms", "kind", "verified", "reason", "text", "human_ok"]


def generate(labels_file="moment_labels.json"):
    sessions = json.loads((HERE / labels_file).read_text())
    rows = []
    for sid in sessions:
        events = storage.load_events(sid)
        if events is None:
            print(f"skip {sid[:8]}: not found")
            continue
        result = summarize.summarize(storage.session_dir(sid), build_digest(events))
        print(f"{sid[:8]}: {result['stats']}")
        for s in result["sentences"]:
            rows.append({"session": sid[:8], "ts_ms": s["ts_ms"], "kind": s["kind"],
                         "verified": int(s["verified"]), "reason": s["reason"] or "",
                         "text": s["text"], "human_ok": ""})
    with CSV_PATH.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"\nwrote {len(rows)} sentences to {CSV_PATH}; fill in human_ok (1/0), then run: score")


def score():
    rows = list(csv.DictReader(CSV_PATH.open()))
    todo = [r for r in rows if r["human_ok"].strip() not in ("0", "1")]
    if todo:
        sys.exit(f"{len(todo)} rows still have no human_ok (1 or 0)")
    ok = lambda r: r["human_ok"].strip() == "1"  # noqa: E731
    ver = lambda r: r["verified"] == "1"  # noqa: E731
    wrong = [r for r in rows if not ok(r)]
    caught = [r for r in wrong if not ver(r)]
    slipped = [r for r in wrong if ver(r)]
    false_reject = [r for r in rows if ok(r) and not ver(r)]
    shown = [r for r in rows if ver(r)]

    print(f"sentences:                         {len(rows)}")
    print(f"wrong according to you:            {len(wrong)}")
    print(f"  caught by the validator:         {len(caught)}")
    print(f"  slipped through (shown, wrong):  {len(slipped)}")
    print(f"correct but rejected by validator: {len(false_reject)}")
    if shown:
        print(f"accuracy of what the user sees:    {sum(ok(r) for r in shown) / len(shown):.2f}")
    if rows:
        print(f"accuracy without the validator:    {sum(ok(r) for r in rows) / len(rows):.2f}")
    for title, group in (("Slipped through", slipped), ("Wrongly rejected", false_reject)):
        if group:
            print(f"\n{title}:")
            for r in group:
                print(f"  {r['session']} @{r['ts_ms']} [{r['kind']}] {r['text']}  {r['reason']}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "generate":
        generate(*sys.argv[2:3])
    elif cmd == "score":
        score()
    else:
        print(__doc__)
