"""Figures about a set of applications. Counted from the applications themselves each time, so they cannot drift."""
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean, median
from . import pipeline, rules, store

SIDE = {**{i: "A risk was stopped" for i in ("blocked", "sanctions", "shared_account", "blocked_owner", "blocked_phone", "staff", "holder", "bank_real_name", "bank_blocked", "register_name", "register_missing", "register_status", "tax_status", "no_identity", "retry", "bank_country")},
        **{i: "We had to confirm or decide" for i in ("existing", "bank_no_name", "third_party", "traceable", "rounds", "outside_off", "outside_down", "no_gstin", "bank_change", "signoff")}}  # the rest are mistakes by the vendor
BY_TITLE = {w[0]: SIDE.get(i, "The vendor made a mistake") for i, w in rules.WORRIES.items()}
STAGE = {i: t for i, t, _ in pipeline.STAGES}
BUSY = ("queued", "running")
_day = lambda t: datetime.fromtimestamp(t, timezone(timedelta(hours=5, minutes=30))).date()  # days are counted in India


def outcome(r):
    if r["status"] in BUSY: return "running"
    if r["status"] == "failed" or r["status"] == "pending" and r["decision"]["waiting_on"] == "us": return "us"
    return "vendor" if r["status"] == "pending" else r["status"]


def stopped_at(r):
    """The first stage that raised something the automatic decision could not pass. None if everything passed."""
    return next((s["id"] for s in r["stages"] if any(c["status"] in ("vendor", "person", "reject") for c in s["checks"])), None)


def met(r):
    """Every reason this application was held for, earlier submissions included."""
    now = [r["decision"]["headline"]] if r["decision"] and r["decision"]["status"] != "approved" else []
    return dict.fromkeys([x["headline"] for x in r["rounds"]] + now)


def figures(runs):
    done = [r for r in runs if outcome(r) != "running"]; n, out = len(done), Counter(map(outcome, done)); now = time.time()
    straight = [r for r in done if r["status"] == "approved" and not r["review"]]; first = [r for r in straight if r["round"] == 1]
    returned = [r for r in done if r["rounds"] or outcome(r) == "vendor"]; fixed = [r for r in returned if r["status"] == "approved"]
    ms = [sum(s["ms"] or 0 for s in r["stages"]) for r in done if r["status"] != "failed"]
    waiting = [r for r in done if outcome(r) == "us"]; late = [r for r in waiting if now - r["updated"] > store.POLICY["review_days"] * 86400]
    why, later = Counter(), Counter()
    for r in done:
        for h in met(r): why[h] += 1; later[h] += r["status"] == "approved"
    stops = Counter(filter(None, map(stopped_at, done))); left, path = n, []
    for i in STAGE: path.append({"id": i, "title": STAGE[i], "reached": left, "stopped": stops[i]}); left -= stops[i]
    owner, open_for = Counter(), defaultdict(Counter)
    for r in done:
        if outcome(r) not in ("us", "vendor"): continue
        d = r["decision"] or {}; who = "Vendor" if outcome(r) == "vendor" else d.get("owner", "Procurement"); owner[who] += 1; open_for[who][d.get("headline") or "System error"] += 1
    read = Counter("Entered by a reviewer" if d["reader"] == "Reviewer" else "Built-in reader" if d["reader"] == "Built-in reader" else "AI reader" for r in done for d in r["documents"].values() if d.get("reader"))
    per, today = Counter(_day(r["created"]) for r in runs), _day(now)
    return {"total": n, "running": len(runs) - n, "outcomes": {k: out[k] for k in ("approved", "vendor", "us", "rejected")},
            "straight": len(straight), "first_time": len(first), "returned": len(returned), "fixed": len(fixed), "decided": sum(bool(r["review"]) for r in done),
            "submissions": round(mean(r["round"] for r in done), 1) if n else 0, "ms": round(median(ms)) if ms else 0, "slowest": max(ms, default=0),
            "waiting": len(waiting), "late": len(late), "oldest": min((r["updated"] for r in waiting), default=None), "review_days": store.POLICY["review_days"],
            "path": path, "reasons": [{"title": t, "side": BY_TITLE.get(t, "The vendor made a mistake"), "count": c, "approved": later[t]} for t, c in why.most_common()],
            "owners": [{"title": t, "count": c, "why": [h for h, _ in open_for[t].most_common(3)]} for t, c in owner.most_common()], "readers": [{"title": t, "count": c} for t, c in read.most_common()],
            "days": [{"day": d.isoformat(), "count": per[d]} for d in (today - timedelta(days=i) for i in range(13, -1, -1))]}
