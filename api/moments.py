"""Detect "moments" worth watching in a recorded session.

Input: the session's rrweb events, sorted by timestamp.
Output: a list of moments, each with the indices of the events that prove it
(evidence_event_ids), so the UI and the AI summary can link back to the evidence.
"""
from collections import defaultdict
from math import hypot

# rrweb event types and incremental sources (see the M1 notes)
FULL_SNAPSHOT, INCREMENTAL, META, CUSTOM, PLUGIN = 2, 3, 4, 5, 6
SRC_MUTATION, SRC_MOUSE_MOVE, SRC_MOUSE_INTERACTION, SRC_SCROLL, SRC_INPUT, SRC_TOUCH_MOVE = 0, 1, 2, 3, 5, 6
CLICK = 2

# Thresholds (explain these in the interview: why these numbers?)
RAGE_MIN_CLICKS = 3
RAGE_WINDOW_MS = 1000
RAGE_RADIUS_PX = 30
DEAD_WINDOW_MS = 500
ERROR_CLICK_WINDOW_MS = 1000
IDLE_MS = 10_000
DEAD_MERGE_MS = 5000  # v2: repeated dead clicks on the same element within 5 s = one moment

# Dead clicks can happen on anything (users click things that LOOK clickable), except form
# fields: clicking an input just focuses it, which changes nothing on the page by design.
NOT_DEAD_TAGS = {"input", "textarea", "select", "option", "label", "html", "body"}

# Used to name the target: a click on a <span> inside a <button> is reported as the button.
CLICKABLE_TAGS = {"button", "a", "summary"}
CLICKABLE_INPUT_TYPES = {"button", "submit", "reset", "image"}
CLICKABLE_ROLES = {"button", "link", "menuitem", "tab"}
CLICKABLE_DEPTH = 3  # a click on a <span> inside a <button> still counts as the button
# Fast repeated clicks that ALL land inside a form field are text selection, not frustration
NOT_RAGE_TAGS = {"input", "textarea", "select", "option"}
INTERACTION_SOURCES = {SRC_MOUSE_MOVE, SRC_MOUSE_INTERACTION, SRC_SCROLL, SRC_INPUT, SRC_TOUCH_MOVE}


class DomIndex:
    """Minimal mirror of the recorded DOM: node id -> tag and text, to label clicks."""

    def __init__(self):
        self.nodes = {}
        self.children = defaultdict(list)
        self.parent = {}

    def add_tree(self, node, parent_id=None):
        nid = node["id"]
        self.nodes[nid] = node
        if parent_id is not None:
            self.children[parent_id].append(nid)
            self.parent[nid] = parent_id
        for child in node.get("childNodes", []):
            self.add_tree(child, nid)

    def apply_mutation(self, data):
        for add in data.get("adds", []):
            self.add_tree(add["node"], add["parentId"])
        for t in data.get("texts", []):
            if t["id"] in self.nodes:
                self.nodes[t["id"]]["textContent"] = t["value"]

    def tag(self, nid):
        n = self.nodes.get(nid)
        return n.get("tagName", "").lower() if n and n.get("type") == 2 else ""

    def text(self, nid, limit=40):
        out, stack = [], [nid]
        while stack and sum(map(len, out)) < limit:
            cur = stack.pop()
            n = self.nodes.get(cur, {})
            if n.get("type") == 3 and n.get("textContent", "").strip():
                out.append(n["textContent"].strip())
            stack.extend(reversed(self.children.get(cur, [])))
        return " ".join(out)[:limit]

    def clickable_ancestor(self, nid):
        """The node itself or a close ancestor that is meant to be clicked, else None."""
        cur = nid
        for _ in range(CLICKABLE_DEPTH + 1):
            n = self.nodes.get(cur)
            if n is None:
                return None
            attrs = n.get("attributes", {}) if n.get("type") == 2 else {}
            tag = n.get("tagName", "").lower() if n.get("type") == 2 else ""
            if (tag in CLICKABLE_TAGS
                    or (tag == "input" and str(attrs.get("type", "")).lower() in CLICKABLE_INPUT_TYPES)
                    or str(attrs.get("role", "")).lower() in CLICKABLE_ROLES):
                return cur
            cur = self.parent.get(cur)
            if cur is None:
                return None
        return None

    def describe(self, nid):
        tag, text = self.tag(nid), self.text(nid)
        return f"'{text}'" if text else (f"<{tag}>" if tag else "an element")


def _is(e, source):
    return e["type"] == INCREMENTAL and e["data"].get("source") == source


def scan(events):
    """One pass over the events: rebuild enough of the DOM to name things, collect the signals.
    Shared by detect_moments() and build_digest()."""
    dom = DomIndex()
    sig = {"clicks": [], "errors": [], "interactions": [], "responses": [], "steps": []}
    for i, e in enumerate(events):
        t, d = e["type"], e.get("data", {})
        if t == FULL_SNAPSHOT:
            dom = DomIndex()
            dom.add_tree(d["node"])
            sig["responses"].append(i)
        elif t in (META, CUSTOM):
            sig["responses"].append(i)
            if t == CUSTOM and d.get("tag") == "step":
                sig["steps"].append({"i": i, "ts": e["timestamp"], "step": d.get("payload", {}).get("step", "?")})
        elif _is(e, SRC_MUTATION):
            dom.apply_mutation(d)
            sig["responses"].append(i)
        elif _is(e, SRC_INPUT):
            sig["responses"].append(i)
        elif t == PLUGIN and d.get("payload", {}).get("level") == "error":
            sig["errors"].append(i)
        if _is(e, SRC_MOUSE_INTERACTION) and d.get("type") == CLICK:
            target = dom.clickable_ancestor(d.get("id"))
            sig["clicks"].append({"i": i, "ts": e["timestamp"], "x": d.get("x", 0), "y": d.get("y", 0),
                                  "id": d.get("id"), "tag": dom.tag(d.get("id")), "clickable": target,
                                  "label": dom.describe(target if target is not None else d.get("id"))})
        if t == INCREMENTAL and d.get("source") in INTERACTION_SOURCES:
            sig["interactions"].append(i)
    return sig


def detect_moments(events):
    if not events:
        return []
    start = events[0]["timestamp"]
    sig = scan(events)
    clicks, errors, interactions, responses = sig["clicks"], sig["errors"], sig["interactions"], sig["responses"]

    moments = []

    def add(kind, ts, label, evidence, duration_ms=None):
        m = {"type": kind, "ts": ts, "offset_ms": ts - start, "label": label, "evidence_event_ids": evidence}
        if duration_ms is not None:
            m["duration_ms"] = duration_ms
        moments.append(m)

    # Rage clicks: >= 3 clicks within 1 s, all within 30 px of the first one.
    # v2.2: find the burst on ALL clicks first, then drop it only if every click in it
    # landed inside a form field (that is text selection, not frustration). A burst that
    # mixes a label and its input still counts.
    in_rage = set()
    k = 0
    while k < len(clicks):
        first = clicks[k]
        group = [c for c in clicks[k:]
                 if c["ts"] - first["ts"] <= RAGE_WINDOW_MS
                 and hypot(c["x"] - first["x"], c["y"] - first["y"]) <= RAGE_RADIUS_PX]
        if len(group) >= RAGE_MIN_CLICKS:
            if not all(c["tag"] in NOT_RAGE_TAGS for c in group):
                in_rage.update(c["i"] for c in group)
                named = next((c for c in group if c["tag"] not in NOT_RAGE_TAGS), first)
                add("rage_click", first["ts"],
                    f"Rage click: {len(group)} clicks on {named['label']} within 1 s",
                    [c["i"] for c in group])
            k = clicks.index(group[-1]) + 1
        else:
            k += 1

    # Errors, with the click that probably triggered them (if one came just before).
    error_after_click = set()
    for ei in errors:
        ts = events[ei]["timestamp"]
        payload = events[ei]["data"]["payload"].get("payload", [])
        msg = " ".join(payload).strip('"')[:100]
        trigger = next((c for c in reversed(clicks) if 0 <= ts - c["ts"] <= ERROR_CLICK_WINDOW_MS), None)
        if trigger:
            error_after_click.add(trigger["i"])
            add("error", ts, f"Error after clicking {trigger['label']}: {msg}", [trigger["i"], ei])
        else:
            add("error", ts, f"Error: {msg}", [ei])

    # Dead clicks: nothing changed on the page within 500 ms of the click.
    # v2: repeated dead clicks on the same element within 5 s are merged into one moment.
    dead = []
    for c in clicks:
        if c["i"] in in_rage or c["i"] in error_after_click or c["tag"] in NOT_DEAD_TAGS:
            continue
        responded = any(c["i"] < r and events[r]["timestamp"] - c["ts"] <= DEAD_WINDOW_MS for r in responses)
        if responded:
            continue
        last = dead[-1] if dead else None
        target = c["clickable"] if c["clickable"] is not None else c["id"]
        if last and last["target"] == target and c["ts"] - last["clicks"][-1]["ts"] <= DEAD_MERGE_MS:
            last["clicks"].append(c)
        else:
            dead.append({"target": target, "label": c["label"], "clicks": [c]})
    for g in dead:
        n = len(g["clicks"])
        label = (f"Dead click on {g['label']}: nothing changed" if n == 1
                 else f"{n} dead clicks on {g['label']}: nothing changed")
        add("dead_click", g["clicks"][0]["ts"], label, [c["i"] for c in g["clicks"]])

    # Long idle: no mouse, scroll, or typing for more than 10 s.
    for a, b in zip(interactions, interactions[1:]):
        gap = events[b]["timestamp"] - events[a]["timestamp"]
        if gap > IDLE_MS:
            add("idle", events[a]["timestamp"], f"Idle for {gap // 1000} s", [a, b], duration_ms=gap)

    return sorted(moments, key=lambda m: m["ts"])


def build_digest(events, max_items=200):
    """A compact, numbered timeline for the LLM: steps, clicks, and detected moments.

    Each item has an id, an offset in ms, a kind, and a short text. The LLM must cite
    offsets from this list, and the validator checks its claims against it.
    """
    if not events:
        return []
    start = events[0]["timestamp"]
    sig = scan(events)
    items = [{"offset_ms": s["ts"] - start, "kind": "step", "text": f"Moved to step '{s['step']}'",
              "evidence_event_ids": [s["i"]]} for s in sig["steps"]]
    items += [{"offset_ms": c["ts"] - start, "kind": "click", "text": f"Clicked {c['label']}",
               "evidence_event_ids": [c["i"]]} for c in sig["clicks"]]
    items += [{"offset_ms": m["offset_ms"], "kind": m["type"], "text": m["label"],
               "evidence_event_ids": m["evidence_event_ids"],
               **({"duration_ms": m["duration_ms"]} if "duration_ms" in m else {})}
              for m in detect_moments(events)]
    items.sort(key=lambda x: (x["offset_ms"], x["kind"]))
    if len(items) > max_items:  # keep every moment and step; thin out plain clicks
        keep = [x for x in items if x["kind"] != "click"]
        clicks = [x for x in items if x["kind"] == "click"]
        items = sorted(keep + clicks[: max(0, max_items - len(keep))], key=lambda x: x["offset_ms"])
    for n, x in enumerate(items, 1):
        x["id"] = n
    return items
