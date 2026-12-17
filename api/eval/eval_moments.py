"""Compare detected moments with hand labels and report precision / recall per type.

Labels: eval/moment_labels.json
{
  "<session_id>": [ {"type": "rage_click", "offset_ms": 1200}, {"type": "idle", "offset_ms": 4000}, ... ],
  ...
}
A detection matches a label of the same type if their offsets are within TOLERANCE_MS.
Run from api/:  python eval/eval_moments.py                         (dev set: moment_labels.json)
                python eval/eval_moments.py moment_labels_holdout.json (held-out set)
"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import storage  # noqa: E402
from moments import detect_moments  # noqa: E402

TOLERANCE_MS = 1000
TYPES = ["rage_click", "dead_click", "error", "idle"]


def match(predicted, labels):
    """Greedy one-to-one matching by time; returns (tp, fp, fn) counters per type."""
    tp, fp, fn = Counter(), Counter(), Counter()
    for t in TYPES:
        preds = sorted(p["offset_ms"] for p in predicted if p["type"] == t)
        golds = sorted(l["offset_ms"] for l in labels if l["type"] == t)
        used = set()
        for p in preds:
            best = min((g for g in range(len(golds)) if g not in used and abs(golds[g] - p) <= TOLERANCE_MS),
                       key=lambda g: abs(golds[g] - p), default=None)
            if best is None:
                fp[t] += 1
            else:
                used.add(best)
                tp[t] += 1
        fn[t] += len(golds) - len(used)
    return tp, fp, fn


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "moment_labels.json"
    labels = json.loads((Path(__file__).parent / name).read_text())
    print(f"labels: {name}")
    TP, FP, FN = Counter(), Counter(), Counter()
    for sid, gold in labels.items():
        events = storage.load_events(sid)
        if events is None:
            print(f"skip {sid[:8]}: session not found in {storage.DATA_DIR}")
            continue
        tp, fp, fn = match(detect_moments(events), gold)
        TP += tp; FP += fp; FN += fn
        print(f"{sid[:8]}: tp={sum(tp.values())} fp={sum(fp.values())} fn={sum(fn.values())}")

    print(f"\n{'type':<12}{'TP':>4}{'FP':>4}{'FN':>4}{'precision':>11}{'recall':>8}")
    for t in TYPES + ["all"]:
        tp = sum(TP.values()) if t == "all" else TP[t]
        fp = sum(FP.values()) if t == "all" else FP[t]
        fn = sum(FN.values()) if t == "all" else FN[t]
        p = f"{tp / (tp + fp):.2f}" if tp + fp else "-"
        r = f"{tp / (tp + fn):.2f}" if tp + fn else "-"
        print(f"{t:<12}{tp:>4}{fp:>4}{fn:>4}{p:>11}{r:>8}")


if __name__ == "__main__":
    main()
