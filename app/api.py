"""Every request, in one place and free of any web framework. main.py only turns HTTP into handle() calls."""
import csv, io, json, re, secrets
from datetime import datetime, timezone
from . import external, identity, pipeline, questions as Q, rules, store, watchlist
from .extract import provider
from .testpacks import KEYS, PACKS

MAX_BYTES, MAX_RUNS = 10 * 1024 * 1024, 200
ROUTES, _tries = [], {}


class Refused(Exception):
    def __init__(self, status, message): super().__init__(message); self.status, self.message = status, message


class Raw:
    def __init__(self, body, media, name=None): self.body, self.media, self.name = body, media, name


def route(method, pattern):
    def add(fn): ROUTES.append((method, re.compile("^" + re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", pattern) + "$"), fn)); return fn
    return add


def handle(ws, method, path, body=None, files=None):
    """body: dict. files: {slot: (name, bytes)}. Returns something JSON can hold, or a Raw."""
    body, files = body if isinstance(body, dict) else {}, {k: v for k, v in (files or {}).items() if k in Q.DOCS and v[1]}
    for name, content in files.values():
        if len(content) > MAX_BYTES: raise Refused(413, f"{name} is larger than 10 MB.")
    files = {k: (n, as_pdf(n, c)) for k, (n, c) in files.items()}
    store.ensure_workspace(ws)
    for m, pat, fn in ROUTES:
        if m == method and (hit := pat.match(path)): return fn(ws, body, files, **hit.groupdict())
    raise Refused(404, "There is nothing here.")


def as_pdf(name, content):
    """People photograph their papers, so a photo is as good as a PDF."""
    if b"%PDF-" in content[:1024]: return content
    if content[:3] == b"\xff\xd8\xff" or content[:8] == b"\x89PNG\r\n\x1a\n":
        from PIL import Image, ImageOps
        try:
            im = ImageOps.exif_transpose(Image.open(io.BytesIO(content))).convert("RGB"); im.thumbnail((2400, 2400)); out = io.BytesIO(); im.save(out, "PDF", resolution=im.width / 8.27); return out.getvalue()
        except Exception: raise Refused(415, f"{name} could not be opened. Take the photo again or send a PDF.")
    raise Refused(415, f"{name} is not a PDF or a photo. Send a PDF, JPG or PNG.")


def find(ws, id):
    if not (r := store.get_run(ws, id)): raise Refused(404, "This submission does not exist in your workspace.")
    return r


def pack(key, sub=""):
    if key not in KEYS: raise Refused(404, "Unknown test vendor.")
    d = store.SAMPLES / key / sub
    if not d.exists(): raise Refused(404, "There is no correction for this one.")
    return json.loads((d / "form.json").read_text()), {p.stem: (p.name, p.read_bytes()) for p in sorted(d.glob("*.pdf"))}


def start(ws, form, files, **k):
    if len(store.list_runs(ws)) >= MAX_RUNS: raise Refused(429, "This workspace is full. Reset the demo to continue.")
    r = pipeline.new_run(ws, form, files, **k); return {"id": r["id"], "token": r["token"]}


def connections():
    return {"reader": {"on": bool(provider()), "name": {"gemini": "Gemini", "claude": "Claude"}.get(provider(), "Pattern reader")}, "india": {"on": external.configured(), "name": external.source_name(), "test": external.mode() == "sandbox"},
            "sanctions": watchlist.info()}


@route("GET", "health")
def health(ws, b, f): return {"ok": True}


@route("GET", "setup")
def setup(ws, b, f):
    done = {r["sample"] for r in store.list_runs(ws)}
    return {"buyer": store.POLICY["buyer_name"], "connections": connections(), "steps": Q.STEPS, "tests": [dict(zip(("key", "title", "about", "group", "expect", "star"), p)) | {"done": p[0] in done} for p in PACKS]}


# ---------------------------------------------------------------- the form
@route("POST", "plan")
def plan(ws, b, files):
    """Given the answers so far: which questions and documents apply to this vendor, what is wrong, and what we already
    worked out ourselves. The form redraws from this, so the vendor never sees a question that is not for them."""
    f = pipeline.clean_form(b.get("form") or {}); kind = "bank_change" if b.get("kind") == "bank_change" else "new"
    if kind == "bank_change" and b.get("vendor") and (v := store.get_vendor(ws, b["vendor"])): f |= {k: v[k] for k in ("legal_name", "trade_name", "entity_type", "country")}
    bad, warn, known = rules.format_problems(f), {}, []  # bad stops the vendor there and then. warn lets them carry on, in case they are right.
    if f["tax_id"] and "tax_id" not in bad and Q.home(f):
        st, inside, near = identity.state_of(f["tax_id"]), identity.pan_in(f["tax_id"]), identity.pin_states(f["postcode"]); known.append(f"Registered in {st}")
        if (k := identity.PAN_KIND.get(inside[3])) and f["entity_type"] and k != f["entity_type"]: warn["entity_type"] = f"Your GSTIN is for {rules.kind_name(k)}. Check which is right."
        if f["pan"] and "pan" not in bad and inside != f["pan"]: warn["pan"] = "This is not the PAN inside your GSTIN, so the two numbers belong to different businesses. Give both for the business that will invoice us."
        if near and st not in near: warn["tax_id"] = f"This GSTIN is for {st}, but your address is in {' or '.join(near)}. Use the GSTIN for the place you will supply from."
    elif "tax_id" in bad and Q.home(f) and identity.valid_pan(f["pan"]): bad["tax_id"] += " " + identity.gstin_slip(f["tax_id"], f["pan"])
    spec = lambda k, need: {"key": k, "need": need, "step": Q.FIELDS[k][0], "label": Q.label(k, f), "help": Q.FIELDS[k][2], "choices": Q.FIELDS[k][3], "problem": bad.get(k), "warning": warn.get(k)}
    return {"fields": [spec(k, n) for k, n in Q.fields(f, kind).items()], "documents": [{"slot": s, "need": n, "why": w, "label": Q.DOCS[s][0], "help": Q.DOCS[s][1]} for s, (n, w) in Q.documents(f, kind).items()],
            "known": known, "country": f["country"], "name": f["legal_name"]}


@route("GET", "invite")
def invite(ws, b, f):
    """A link that brings whoever opens it, on any device, into this workspace's inbox."""
    w = store.db.get("workspace", ws, ws)
    if not w.get("invite"): w["invite"] = secrets.token_urlsafe(12); store.db.put("workspace", ws, ws, w); store.db.put("invite", "", w["invite"], {"ws": ws})
    return {"token": w["invite"]}


@route("GET", "invite/{token}")
def invited(ws, b, f, token):
    if not store.db.get("invite", "", token): raise Refused(404, "This invitation is not valid. Ask for a new link.")
    return {"buyer": store.POLICY["buyer_name"], "steps": Q.STEPS}


@route("POST", "submissions")
def submit(ws, b, files):
    if b.get("invite"):
        if not (i := store.db.get("invite", "", str(b["invite"]))): raise Refused(404, "This invitation is not valid. Ask for a new link.")
        ws = i["ws"]
    return start(ws, b.get("form") or {}, files, sample=b["sample"] if b.get("sample") in KEYS else None)


# ---------------------------------------------------------------- test vendors
@route("GET", "tests/{key}")
def test_pack(ws, b, f, key): form, files = pack(key); return {"form": form, "files": list(files)}


@route("GET", "tests/{key}/{slot}.pdf")
def test_file(ws, b, f, key, slot):
    _, files = pack(key)
    if slot not in files: raise Refused(404, "No such document.")
    return Raw(files[slot][1], "application/pdf")


@route("POST", "tests/{key}")
def run_test(ws, b, f, key): return start(ws, *pack(key), sample=key, via="email")


# ---------------------------------------------------------------- the procurement side
def brief(r):
    d = r["decision"] or {}
    return {k: r[k] for k in ("id", "kind", "created", "updated", "status", "error", "review", "round", "vendor_id", "sample")} | {"name": r["form"]["legal_name"], "country": identity.COUNTRIES[r["form"]["country"]][0], "headline": d.get("headline"), "owner": d.get("owner"),
        "auto": d.get("status"), "waiting_on": d.get("waiting_on") if r["status"] == "pending" else None, "ms": sum(s["ms"] or 0 for s in r["stages"]), "stage": next((s["title"] for s in r["stages"] if s["status"] == "running"), None), "conditions": d.get("conditions") or []}


@route("GET", "submissions")
def inbox(ws, b, f): return {"runs": [brief(r) for r in store.list_runs(ws)], "remind_after_days": store.POLICY["remind_after_days"]}


@route("GET", "submissions/{id}")
def one(ws, b, f, id):
    r = find(ws, id)
    return r | {"doc_names": {s: n[0] for s, n in Q.DOCS.items() if s in r["files"]}, "country_name": identity.COUNTRIES[r["form"]["country"]][0], "answers": [{"label": Q.label(k, r["form"]), "value": (c.get(v, v) if isinstance(c := Q.FIELDS[k][3], dict) else v)} for k in Q.fields(r["form"], r["kind"]) if (v := r["form"][k]) and not k.startswith("d_")],
                "needs_call": bool({c["id"] for c in pipeline.open_checks(r, "person")} & pipeline.CALL_FIRST), "ask_account": bool({c["id"] for c in pipeline.open_checks(r, "person")} & pipeline.ACCOUNT), "can_recheck": r["status"] == "pending" and any(c["id"] == "outside_down" for c in pipeline.open_checks(r, "person")), "has_fix": bool(r["sample"] and (store.SAMPLES / r["sample"] / "fix").exists())}


@route("GET", "submissions/{id}/page/{slot}/{n}")
def page(ws, b, f, id, slot, n):
    r = find(ws, id)
    if slot not in r["files"] or not n.isdigit(): raise Refused(404, "No such page.")
    p = pipeline.file_path(r, slot); p = p.with_name(f"{p.name}_{int(n)}.jpg")
    if not p.exists(): raise Refused(404, "No such page.")
    return Raw(p.read_bytes(), "image/jpeg")


@route("POST", "submissions/{id}/review")
def review(ws, b, f, id):
    r, action, reason = find(ws, id), b.get("action"), str(b.get("reason") or "").strip()[:500]
    if r["status"] != "pending": raise Refused(409, "Only pending submissions can be settled.")
    if action not in ("approve", "reject", "ask"): raise Refused(422, "Unknown action.")
    if len(reason) < 5: raise Refused(422, "Write what you want to ask." if action == "ask" else "Write a short reason. It goes in the audit trail.")
    try: pipeline.review(r, action, reason, b.get("confirmed") is True, b.get("document") is True, b.get("account") is True); return {"ok": True}
    except ValueError as e: raise Refused(422, str(e))


@route("POST", "submissions/{id}/recheck")
def recheck(ws, b, f, id):
    r = find(ws, id)
    if not one(ws, b, f, id)["can_recheck"]: raise Refused(409, "There is nothing to run again.")
    if r["outside_tries"] >= 6: raise Refused(429, "Tried 6 times. Look it up by hand.")
    pipeline.again(r, "Outside checks did not answer. Running everything again"); return {"id": id}


@route("GET", "vendors")
def vendors(ws, b, f): return {"vendors": store.vendors(ws)}


@route("GET", "vendors/{id}")
def vendor(ws, b, f, id):
    if not (v := store.get_vendor(ws, id)): raise Refused(404, "No such vendor.")
    return v


@route("GET", "vendors/{id}/test")
def bank_change_test(ws, b, f, id):
    """A ready-made account change for the first test vendor."""
    d = store.SAMPLES / "_bank_change"; form = json.loads((d / "form.json").read_text())
    if vendor(ws, b, f, id)["legal_name"] != form["account_holder"]: raise Refused(404, "There is no test change for this vendor.")
    return {"form": form, "files": ["bank"]}


@route("GET", "vendors/{id}/test/bank.pdf")
def bank_change_file(ws, b, f, id): return Raw((store.SAMPLES / "_bank_change" / "bank.pdf").read_bytes(), "application/pdf")


@route("POST", "vendors/{id}/bank")
def bank_change(ws, b, files, id):
    v = vendor(ws, b, files, id)
    if v["status"] != "approved": raise Refused(409, "Only approved vendors can change their account.")
    return start(ws, b.get("form") or {}, files, vendor=v)


# ---------------------------------------------------------------- the vendor's own page. The link is the key, and it never shows our internal notes.
def by_link(token):
    if not (r := store.by_token(token)): raise Refused(404, "This link is not valid.")
    return r


@route("GET", "track/{token}")
def track(ws, b, files, token):
    r = by_link(token); d, f = r["decision"] or {}, r["form"]; asks = d.get("asks", []) if r["status"] == "pending" and d.get("waiting_on") == "vendor" else []
    keys = list(dict.fromkeys(k for a in asks for k in a["fields"])); slots = list(dict.fromkeys(k for a in asks for k in a["docs"]))
    state = "checking" if r["status"] in ("queued", "running") else "asked" if asks else "approved" if r["status"] == "approved" else "review" if r["status"] in ("pending", "failed") else "again" if d.get("lead") in ("no_identity", "tax_status", "register_status") and not r["review"] else "declined"
    return {"state": state, "kind": r["kind"], "buyer": store.POLICY["buyer_name"], "name": f["legal_name"], "contact": f["contact_name"].split(" ")[0], "sent": r["created"], "updated": r["updated"], "round": r["round"], "asks": [a["text"] for a in asks],
            "fields": [{"key": k, "label": Q.label(k, f), "help": Q.FIELDS[k][2], "choices": Q.FIELDS[k][3], "value": f[k], "need": "must"} for k in keys], "documents": [{"slot": s, "label": Q.DOCS[s][0], "help": Q.DOCS[s][1], "need": "must", "why": ""} for s in slots],
            "message": (d.get("message") or {}).get("body", "").split("\n\n")[1:-1] if state == "again" else [], "account": f["account_number"][-4:] if state == "approved" else "", "test_fix": bool(asks and r["round"] == 1 and r["sample"] and (store.SAMPLES / r["sample"] / "fix").exists()), "run": r["id"] if r["ws"] == ws else None}


def _correct(token, form, files):
    r = by_link(token)
    if track(r["ws"], {}, {}, token)["state"] != "asked": raise Refused(409, "Nothing is needed from you right now.")
    try: pipeline.correct(r, form, files); return {"ok": True}
    except ValueError as e: raise Refused(422, str(e))


@route("POST", "track/{token}")
def answer(ws, b, files, token): return _correct(token, b.get("form") or {}, files)


@route("POST", "track/{token}/test")
def answer_test(ws, b, files, token): return _correct(token, *pack(by_link(token)["sample"] or "", "fix"))


# ---------------------------------------------------------------- connections
@route("GET", "connections")
def get_connections(ws, b, f): return connections()


@route("POST", "try/{what}")
def try_it(ws, b, f, what):
    """A direct call to a real outside source, to show the connection is real."""
    _tries[ws] = _tries.get(ws, 0) + 1
    if _tries[ws] > 40: raise Refused(429, "That is enough test lookups for now.")
    a, c = str(b.get("a") or "").strip()[:80], str(b.get("b") or "").strip()[:40]
    if not a: raise Refused(422, "Type something to look up.")
    if what == "eu":
        if a[:2].upper() not in identity.EU: raise Refused(422, "Start with DE, FR, NL or IE.")
        return external.lookup_vies(a)
    if what == "sanctions": return watchlist.screen([a], False)
    if not external.configured(): raise Refused(409, "Not connected. Set CASHFREE_CLIENT_ID and CASHFREE_CLIENT_SECRET.")
    if external.mode() != "sandbox": raise Refused(403, "Switched off outside test mode, so this page cannot be used to look up other people's accounts.")
    if what == "gstin": return external.lookup_gst(a)
    if what == "bank": return external.lookup_bank(a, c)
    raise Refused(404, "Unknown lookup.")


@route("GET", "export.csv")
def export(ws, b, f):
    out = io.StringIO(); w = csv.writer(out); w.writerow(["received_utc", "request", "vendor", "country", "tax_number", "attempts", "automatic_status", "final_status", "waiting_on", "reason", "conditions", "reviewer_note", "vendor_id"])
    safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") else v  # stop spreadsheet formula injection
    for r in store.list_runs(ws):
        s = brief(r); w.writerow([safe(v) for v in (datetime.fromtimestamp(s["created"], timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), "bank change" if s["kind"] == "bank_change" else "new vendor", s["name"], s["country"], r["form"]["tax_id"], s["round"], s["auto"], s["status"], s["waiting_on"],
                                                    (r["decision"] or {}).get("reason") or r["error"], " ".join(s["conditions"]), (r["review"] or {}).get("reason"), s["vendor_id"])])
    return Raw(out.getvalue().encode(), "text/csv", "countersign-decisions.csv")


@route("POST", "reset")
def reset(ws, b, f):
    if any(r["status"] in ("queued", "running") for r in store.list_runs(ws)): raise Refused(409, "Wait for the current check to finish, then reset.")
    store.reset(ws); return {"ok": True}
