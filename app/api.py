"""Every request, in one place and free of any web framework. main.py only turns HTTP into handle() calls.

There are two sides. "portal" is what a vendor can ask for: the form, and their own application through its private link.
"team" is everything else. A request belongs to the team unless it is marked for the portal, so nothing internal can reach
a vendor by accident."""
import csv, io, json, re, secrets, time
from datetime import datetime, timezone
from . import access, analytics, banks, external, handbook, identity, mail, pipeline, questions as Q, rules, store, watchlist
from . import reader
from .extract import extract, provider
from .testpacks import CASES, GROUPS, result

MAX_BYTES, MAX_RUNS = 10 * 1024 * 1024, 200
ROUTES, _tries = [], {}


class Refused(Exception):
    def __init__(self, status, message): super().__init__(message); self.status, self.message = status, message


class Raw:
    def __init__(self, body, media, name=None): self.body, self.media, self.name = body, media, name


def route(method, pattern, side="team"):
    def add(fn): ROUTES.append((method, re.compile("^" + re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", pattern) + "$"), fn, side)); return fn
    return add


def handle(ws, method, path, body=None, files=None, side=None, who=None):
    """body: dict. files: {slot: (name, bytes)}. side: which part is asking, None for our own scripts. who: the person signed in, for the record. Returns something JSON can hold, or a Raw."""
    body, files = body if isinstance(body, dict) else {}, {k: v for k, v in (files or {}).items() if k in Q.DOCS and v[1]}
    for name, content in files.values():
        if len(content) > MAX_BYTES: raise Refused(413, f"{name} is larger than 10 MB.")
    files = {k: (n, as_pdf(n, c)) for k, (n, c) in files.items()}
    store.ensure_workspace(ws); pipeline.acting.set(who or "Reviewer")
    for m, pat, fn, whose in ROUTES:
        if m == method and side in (None, whose) and (hit := pat.match(path)): return fn(ws, body, files, **hit.groupdict())
    raise Refused(404, "There is nothing here.")


def as_pdf(name, content):
    """People photograph their papers, so a photo is as good as a PDF."""
    if b"%PDF-" in content[:1024]: return content
    if content[:3] == b"\xff\xd8\xff" or content[:8] == b"\x89PNG\r\n\x1a\n":
        from PIL import Image, ImageOps
        try:
            im = ImageOps.exif_transpose(Image.open(io.BytesIO(content))).convert("RGB"); im.thumbnail((2400, 2400)); out = io.BytesIO(); im.save(out, "PDF", resolution=im.width / 8.27); return out.getvalue()
        except Exception: raise Refused(415, f"{name} could not be opened. Please retake the photo or attach a PDF.")
    raise Refused(415, f"{name} is not a supported file. Attach a PDF, JPG or PNG.")


def find(ws, id):
    if not (r := store.get_run(ws, id)): raise Refused(404, "This application was not found.")
    return r


def pack(key, sub=""):
    if key not in CASES: raise Refused(404, "Unknown test case.")
    d = store.SAMPLES / key / sub
    if not d.exists(): raise Refused(404, "No reply is prepared for this case.")
    return json.loads((d / "form.json").read_text()), {p.stem: (p.name, p.read_bytes()) for p in sorted(d.glob("*.pdf"))}


def start(ws, form, files, **k):
    if store.db.count("run", ws) >= MAX_RUNS: raise Refused(429, "This workspace has reached its limit. Reset the data to continue.")
    r = pipeline.new_run(ws, form, files, **k); return {"id": r["id"], "token": r["token"]}


def whole(form, files, kind="new"):
    """A vendor cannot submit an application with something required left out. The form says so first. This is for anyone who goes around it."""
    f = pipeline.clean_form(form); gone = [Q.label(k, f) if not k.startswith("d_") else "the declarations" for k, n in Q.fields(f, kind).items() if n == "must" and not f[k]]
    if kind == "new" and not form.get("country"): gone.append(Q.FIELDS["country"][1])
    gone += [Q.DOCS[s][0] for s, (n, _) in Q.documents(f, kind).items() if n == "must" and s not in files]
    if gone: raise Refused(422, f"Please complete: {rules.listed(list(dict.fromkeys(gone)))}.")


def untouched(key, form, files):
    was, docs = pack(key); blank = lambda f: {k: v for k, v in pipeline.clean_form(f).items() if v}
    return blank(form) == blank(was) and {store.sha(c) for _, c in files.values()} == {store.sha(c) for _, c in docs.values()}


def connections():
    return {"reader": {"on": bool(provider()), "name": {"gemini": "Gemini", "claude": "Claude"}.get(provider(), "Built-in reader")}, "india": {"on": external.configured(), "name": external.source_name(), "test": external.mode() == "sandbox"},
            "sanctions": watchlist.info(), "branches": banks.COUNT, "storage": store.db.e.keeps}


@route("GET", "policy", "portal")
def policy(ws, b, f):
    """The vendor policy. The document list comes from the same place as the checks, so what we publish is what we enforce."""
    p = store.POLICY
    return {k: p[k] for k in ("buyer_name", "contact_email", "review_days", "max_rounds", "max_pages")} | {"documents": [{"name": Q.DOCS[s][0], "accepted": Q.DOCS[s][1], "who": w} for s, w in Q.WHO.items()]}


# ---------------------------------------------------------------- the form
@route("POST", "plan", "portal")
def plan(ws, b, files):
    """Given the answers so far: which questions and documents apply to this vendor, what is wrong, and what we already
    worked out ourselves. The form redraws from this, so the vendor never sees a question that is not for them."""
    raw = b.get("form") or {}; f = pipeline.clean_form(raw); kind = "bank_change" if b.get("kind") == "bank_change" else "new"
    chosen = kind == "bank_change" or raw.get("country") in identity.COUNTRIES  # until the country is chosen, only the questions that suit every country
    if kind == "bank_change" and b.get("change"): v = by_change_link(str(b["change"]))[1]; f |= {k: v[k] for k in ("legal_name", "trade_name", "entity_type", "country")}
    bad, warn, notes, suggest = rules.format_problems(f), {}, {}, None  # bad stops the vendor there and then. warn lets them carry on, in case they are right.
    if f["tax_id"] and "tax_id" not in bad and Q.home(f):
        st, inside, near = identity.state_of(f["tax_id"]), identity.pan_in(f["tax_id"]), identity.pin_states(f["postcode"]); notes["tax_id"] = f"Registered in {st}"; suggest = inside if inside != f["pan"] else None
        if (k := identity.PAN_KIND.get(inside[3])) and f["entity_type"] and k != f["entity_type"]: warn["entity_type"] = f"Your GSTIN is registered to a {rules.kind_name(k)}. Please check."
        if f["pan"] and "pan" not in bad and inside != f["pan"]: warn["pan"] = "This PAN does not match your GSTIN. Both must belong to the business that will invoice us."
        if near and st not in near: warn["tax_id"] = f"This GSTIN is for {st}, but your address is in {' or '.join(near)}. Enter the GSTIN for the location you will supply from."
    elif "tax_id" in bad and Q.home(f) and identity.valid_pan(f["pan"]): bad["tax_id"] += " " + identity.gstin_slip(f["tax_id"], f["pan"])
    if Q.home(f) and (near := identity.pin_states(f["postcode"])): notes["postcode"] = " or ".join(near)
    if f["bank_country"] == "IN" and identity.valid_ifsc(f["bank_code"]) and "bank_code" not in bad:
        if b_ := banks.branch(f["bank_code"]): notes["bank_code"] = banks.describe(b_)
        else: warn["bank_code"] = "No bank branch has this IFSC. Please copy it again from your cheque book or passbook."
    if f["email"] and "email" not in bad:
        if m := mail.meant(f["email"]): warn["email"] = f"Did you mean {m}?"
        elif (ok := mail.receives(f["email"])) is False: bad["email"] = f"{f['email'].split('@')[-1]} does not receive email. Please check the spelling."
        elif ok: notes["email"] = "Valid email address"
    if not chosen: bad.pop("postcode", None); notes.pop("postcode", None)
    groups = lambda k: banks.GROUPS + [["Any other bank", [["other", banks.CHOICES["other"]]]]] if k == "bank_name" else None
    spec = lambda k, need: {"key": k, "need": need, "step": Q.FIELDS[k][0], "section": Q.SECTION[k], "label": Q.label(k, f) if chosen else Q.FIELDS[k][1], "help": Q.FIELDS[k][2], "example": Q.example(k, f) if chosen or k != "postcode" else "", "choices": Q.FIELDS[k][3], "groups": groups(k), "hint": Q.hint(k, f, chosen), "suggest": k == "bank_other" and f["bank_country"] == "IN", "problem": bad.get(k), "warning": warn.get(k)}
    return {"fields": [spec(k, n) for k, n in Q.fields(f, kind).items() if chosen or k == "country" or Q.FIELDS[k][0] != "tax"], "documents": [{"slot": s, "need": n, "why": w, "label": Q.DOCS[s][0], "help": Q.DOCS[s][1]} for s, (n, w) in Q.documents(f, kind).items()],
            "notes": notes, "suggest_pan": suggest, "country": f["country"] if chosen else "", "name": f["legal_name"]}


@route("GET", "banks", "portal")
def other_banks(ws, b, f): return {"names": banks.OTHER_NAMES}


@route("GET", "invite")
def invite(ws, b, f):
    """A link that brings whoever opens it, on any device, into this workspace's inbox."""
    w = store.db.get("workspace", ws, ws)
    if not w.get("invite"): w["invite"] = secrets.token_urlsafe(12); store.db.put("workspace", ws, ws, w); store.db.put("invite", "", w["invite"], {"ws": ws})
    return {"token": w["invite"]}


@route("GET", "home", "portal")
def home(ws, b, f):
    """The first page of the vendor portal."""
    p = store.POLICY; docs = Q.documents(pipeline.clean_form({"country": "IN", "entity_type": "company"}))
    return {"buyer": p["buyer_name"], "contact": p["contact_email"], "review_days": p["review_days"], "apply": invite(ws, b, f)["token"], "steps": list(Q.STEPS.values()), "documents": [{"label": Q.DOCS[s][0], "help": Q.DOCS[s][1]} for s, (need, _) in docs.items() if need == "must"]}


@route("POST", "lookup", "portal")
def lookup(ws, b, f):
    """For a vendor who has lost the link. The reference alone is not enough, and guessing against one address is cut off."""
    ref, email = re.sub(r"[^0-9a-f]", "", str(b.get("ref") or "").lower())[:6], str(b.get("email") or "").strip().lower()[:200]
    if len(ref) != 6 or "@" not in email: raise Refused(422, "Enter your six-character application number and the email address used in the application.")
    key = f"lookup {email} {int(time.time() // 3600)}"
    if _tries.get(key, 0) >= 10: raise Refused(429, "Too many attempts. Please try again in an hour.")
    if (t := store.find_ref(ws, ref, email)): return {"token": t}
    _tries[key] = _tries.get(key, 0) + 1; raise Refused(404, "No application matches this application number and email address.")


@route("GET", "invite/{token}", "portal")
def invited(ws, b, f, token):
    if not store.db.get("invite", "", token): raise Refused(404, "This invitation is no longer valid. Please request a new link.")
    return {"buyer": store.POLICY["buyer_name"], "steps": Q.STEPS, "contact": store.POLICY["contact_email"]}


@route("POST", "submissions", "portal")
def submit(ws, b, files):
    if b.get("invite"):
        if not (i := store.db.get("invite", "", str(b["invite"]))): raise Refused(404, "This invitation is no longer valid. Please request a new link.")
        ws = i["ws"]
    key = b["sample"] if b.get("sample") in CASES else None
    if key:
        try: store.clear_case(ws, key)
        except ValueError as e: raise Refused(409, str(e))
    whole(b.get("form") or {}, files)
    if key and not untouched(key, b.get("form") or {}, files): key = None  # a test vendor with changed answers is a new application, and has no expected result
    return start(ws, b.get("form") or {}, files, sample=key)


@route("POST", "identify", "portal")
def identify(ws, b, files):
    """Recognises a document the moment it is attached, so a wrong or illegible file is noticed before the form is sent."""
    if not files: raise Refused(422, "No file received.")
    _tries["read" + ws] = _tries.get("read" + ws, 0) + 1
    if _tries["read" + ws] > 300: raise Refused(429, "Too many files. Please continue without the check.")
    try: papers = [p[1] for p in extract(reader.read_document(next(iter(files.values()))[1], store.POLICY["max_pages"]))]
    except reader.UnreadableDocument as e: return {"slot": None, "problem": str(e)}
    v = papers[0]; also = [t for t in dict.fromkeys(p["doc_type"] for p in papers) if t in Q.DOCS]
    t = v["doc_type"]; old = next((c["detail"] for c in rules.check_dates({t: v}) if c["id"] == "expired"), None) if t in Q.DOCS else None
    return {"also": also if len(also) > 1 else [], "slot": t if t in Q.DOCS else None, "label": Q.DOCS[t][0] if t in Q.DOCS else None, "problem": old and "This document expired" + old.split(" expired")[-1]}


# ---------------------------------------------------------------- the test suite
@route("GET", "tests")
def test_suite(ws, b, f):
    last = {}
    for r in reversed(store.list_runs(ws)):
        if r["sample"]: last[r["sample"]] = r
    show = lambda c, r: {"id": r["id"], "token": r["token"], "running": r["status"] in ("queued", "running"), "ok": result(c, r["first"]), "status": (r["first"] or {}).get("status"), "waiting": (r["first"] or {}).get("waiting"), "headline": (r["decision"] or {}).get("headline")}
    return {"groups": [{"key": k, "title": t} for k, (_, t) in GROUPS.items()], "cases": [{k: c[k] for k in ("key", "id", "group", "title", "about", "status", "waiting")} | {"form": not c["vendor"], "last": show(c, last[k]) if k in last else None} for k, c in CASES.items()]}


@route("GET", "tests/{key}")
def test_pack(ws, b, f, key): form, files = pack(key); return {"form": form, "files": list(files)}


@route("GET", "tests/{key}/{slot}.pdf")
def test_file(ws, b, f, key, slot):
    _, files = pack(key)
    if slot not in files: raise Refused(404, "No such document.")
    return Raw(files[slot][1], "application/pdf")


@route("POST", "tests/{key}")
def run_test(ws, b, f, key):
    form, files = pack(key); c, fast = CASES[key], b.get("fast") is True
    try: store.clear_case(ws, key)
    except ValueError as e: raise Refused(409, str(e))
    if c["after"] and not any(r["sample"] == c["after"] for r in store.list_runs(ws)): start(ws, *pack(c["after"]), sample=c["after"], via="email", fast=True)
    return start(ws, form, files, sample=key, via="email", fast=fast, replies=c["replies"], vendor=store.get_vendor(ws, c["vendor"]) if c["vendor"] else None)


@route("POST", "submissions/{id}/reply")
def play_reply(ws, b, f, id):
    """Sends the prepared vendor reply of a test case."""
    r = find(ws, id)
    if not r["sample"]: raise Refused(404, "Only test cases have a prepared reply.")
    return _correct(r["token"], *pack(r["sample"], "fix"))


# ---------------------------------------------------------------- the procurement side
def brief(r):
    d = r["decision"] or {}
    return {k: r[k] for k in ("id", "kind", "created", "updated", "status", "error", "review", "round", "vendor_id", "sample")} | {"ref": r["id"][:6].upper(), "name": r["form"]["legal_name"], "country": identity.COUNTRIES[r["form"]["country"]][0], "headline": d.get("headline"), "owner": d.get("owner"),
        "auto": d.get("status"), "waiting_on": d.get("waiting_on") if r["status"] == "pending" else None, "ms": sum(s["ms"] or 0 for s in r["stages"]), "stage": next((s["title"] for s in r["stages"] if s["status"] == "running"), None), "conditions": d.get("conditions") or []}


@route("GET", "submissions")
def inbox(ws, b, f): return {"runs": [brief(r) for r in store.list_runs(ws)], "remind_after_days": store.POLICY["remind_after_days"]}


@route("GET", "submissions/{id}")
def one(ws, b, f, id):
    r = find(ws, id)
    return r | {"vendor_sees": vendor_state(r), "readable": pipeline.readable(r), "labels": {k: Q.label(k, r["form"]) if k in Q.FIELDS else {"legal_name": "Name", "enterprise_type": "Enterprise type", "payee": "Company to be paid"}.get(k, k) for k in ("tax_id", "legal_name", "pan", "account_holder", "account_number", "bank_code", "udyam", "enterprise_type", "payee")},
                "acceptable": [{"check": c["id"], "title": c["title"], "detail": c["detail"]} for c in pipeline.open_checks(r, "vendor") if c["id"] in pipeline.ACCEPTABLE] if r["status"] == "pending" else [], "ref": r["id"][:6].upper(), "doc_names": {s: n[0] for s, n in Q.DOCS.items() if s in r["files"]}, "country_name": identity.COUNTRIES[r["form"]["country"]][0], "answers": [{"label": Q.label(k, r["form"]), "value": (c.get(v, v) if isinstance(c := Q.FIELDS[k][3], dict) else v)} for k in Q.fields(r["form"], r["kind"]) if (v := r["form"][k]) and not k.startswith("d_")],
                "needs_call": bool({c["id"] for c in pipeline.open_checks(r, "person")} & pipeline.CALL_FIRST), "ask_account": bool({c["id"] for c in pipeline.open_checks(r, "person")} & pipeline.ACCOUNT), "can_recheck": r["status"] == "failed" or r["status"] == "pending" and any(c["id"] == "outside_down" for c in pipeline.open_checks(r, "person")), "case": {k: CASES[r["sample"]][k] for k in ("id", "title", "about")} | {"ok": result(CASES[r["sample"]], r["first"])} if r["sample"] in CASES else None,
                "has_reply": bool(r["sample"] and r["round"] == 1 and r["status"] == "pending" and r["decision"]["waiting_on"] == "vendor" and (store.SAMPLES / r["sample"] / "fix").exists())}


@route("GET", "submissions/{id}/page/{slot}/{n}")
def page(ws, b, f, id, slot, n):
    r = find(ws, id)
    if slot not in r["files"] or not n.isdigit(): raise Refused(404, "No such page.")
    if (im := pipeline.page_image(r, slot, int(n))) is None: raise Refused(404, "No such page.")
    return Raw(im, "image/jpeg")


@route("POST", "submissions/{id}/review")
def review(ws, b, f, id):
    r, action, reason = find(ws, id), b.get("action"), str(b.get("reason") or "").strip()[:500]
    if r["status"] != "pending": raise Refused(409, "Only pending applications can be decided.")
    if action not in ("approve", "reject", "ask"): raise Refused(422, "Unknown action.")
    if len(reason) < 5: raise Refused(422, "Enter your request to the vendor." if action == "ask" else "Enter a reason. It is recorded in the audit trail.")
    try: pipeline.review(r, action, reason, b.get("confirmed") is True, b.get("document") is True, b.get("account") is True); return {"ok": True}
    except ValueError as e: raise Refused(422, str(e))


def _reason(b):
    r = " ".join(str(b.get("reason") or "").split())[:500]
    if len(r) < 5: raise Refused(422, "Enter a reason. It is recorded in the audit trail.")
    return r


@route("POST", "submissions/{id}/read")
def read_by_hand(ws, b, f, id):
    """The reviewer types what an unusual or unclear document says."""
    r = find(ws, id)
    if r["status"] != "pending": raise Refused(409, "Only pending applications can be changed.")
    try: pipeline.read_by_hand(r, str(b.get("slot")), b.get("values") if isinstance(b.get("values"), dict) else {}, _reason(b)); return {"id": id}
    except ValueError as e: raise Refused(422, str(e))


@route("POST", "submissions/{id}/accept")
def accept(ws, b, f, id):
    """The reviewer accepts a difference in place of the vendor correcting it."""
    r = find(ws, id)
    if r["status"] != "pending": raise Refused(409, "Only pending applications can be changed.")
    try: pipeline.accept(r, str(b.get("check")), str(b.get("detail")), _reason(b)); return {"id": id}
    except ValueError as e: raise Refused(422, str(e))


@route("POST", "submissions/{id}/recheck")
def recheck(ws, b, f, id):
    r = find(ws, id)
    if not one(ws, b, f, id)["can_recheck"]: raise Refused(409, "No checks are waiting to be repeated.")
    if r["outside_tries"] >= 6: raise Refused(429, "Retried 6 times. Please verify manually.")
    pipeline.again(r, "All checks repeated" if r["status"] == "failed" else "External verification repeated"); return {"id": id}


@route("GET", "vendors")
def vendors(ws, b, f):
    """Everyone who is a vendor, and everyone who has applied and is not one yet. A number is given on approval."""
    seen, applied = {v["tax_id"] or v["pan"] for v in store.vendors(ws)}, []
    for r in store.list_runs(ws):
        x = r["form"]; who = x["tax_id"] or x["pan"] or r["id"]
        if r["kind"] != "new" or r["status"] == "approved" or who in seen: continue
        seen.add(who); applied.append({k: x[k] for k in ("legal_name", "tax_id", "pan", "account_number", "phone")} | {k: brief(r)[k] for k in ("id", "ref", "status", "waiting_on", "headline")})
    return {"vendors": store.vendors(ws), "applied": applied}


@route("GET", "vendors/{id}")
def vendor(ws, b, f, id):
    if not (v := store.get_vendor(ws, id)): raise Refused(404, "No such vendor.")
    return v


@route("GET", "vendors/{id}/link")
def change_link(ws, b, f, id):
    """A private link for one vendor to request a change of bank account. Vendor numbers are easy to guess, links are not."""
    v = vendor(ws, b, f, id)
    if v["status"] != "approved": raise Refused(409, "Only active vendors can change their bank account.")
    if not v.get("link"): v["link"] = secrets.token_urlsafe(18); store.db.put("vendor", ws, id, v); store.db.put("change", "", v["link"], {"ws": ws, "id": id})
    return {"token": v["link"]}


# ---------------------------------------------------------------- the vendor's own page. The link is the key, and it never shows our internal notes.
def by_link(token):
    if not (r := store.by_token(token)): raise Refused(404, "This link is not valid.")
    return r


def by_change_link(token):
    k = store.db.get("change", "", token); v = store.get_vendor(k["ws"], k["id"]) if k else None
    if not v or v.get("link") != token or v["status"] != "approved": raise Refused(404, "This link is no longer valid. Please request a new one.")
    return k["ws"], v


@route("GET", "change/{token}", "portal")
def change(ws, b, f, token):
    v = by_change_link(token)[1]; return {k: v[k] for k in ("legal_name", "vendor_id", "country")} | {"account": v["account_number"][-4:], "phone": v["phone"][-4:], "buyer": store.POLICY["buyer_name"], "contact": store.POLICY["contact_email"]}


@route("POST", "change/{token}", "portal")
def bank_change(ws, b, files, token): ws, v = by_change_link(token); return start(ws, b.get("form") or {}, files, vendor=v)


def vendor_state(r):
    """What the vendor is told. Coarser than what we know: a refusal or a review never says why."""
    d = r["decision"] or {}
    if r["status"] in ("queued", "running"): return "checking"
    if r["status"] == "pending" and d.get("waiting_on") == "vendor" and d.get("asks"): return "asked"
    if r["status"] == "approved": return "approved"
    if r["status"] in ("pending", "failed"): return "review"
    if d.get("lead") == "duplicate" and not r["review"]: return "duplicate"
    return "again" if d.get("lead") in ("no_identity", "tax_status", "register_status") and not r["review"] else "declined"


@route("GET", "track/{token}", "portal")
def track(ws, b, files, token):
    r = by_link(token); d, f, state = r["decision"] or {}, r["form"], vendor_state(r); asks = d["asks"] if state == "asked" else []
    keys = list(dict.fromkeys(k for a in asks for k in a["fields"])); slots = list(dict.fromkeys(k for a in asks for k in a["docs"]))
    return {"state": state, "kind": r["kind"], "explain": rules.EXPLAIN if state == "asked" and pipeline.explainable(r) else None, "buyer": store.POLICY["buyer_name"], "name": f["legal_name"], "contact": f["contact_name"].split(" ")[0], "sent": r["created"], "updated": r["updated"], "round": r["round"], "asks": [a["text"] for a in asks],
            "fields": [{"key": k, "label": Q.label(k, f), "help": Q.FIELDS[k][2], "example": Q.example(k, f), "groups": banks.GROUPS + [["Any other bank", [["other", banks.CHOICES["other"]]]]] if k == "bank_name" else None, "choices": Q.FIELDS[k][3], "value": f[k], "need": "must"} for k in keys], "documents": [{"slot": s, "label": Q.DOCS[s][0], "help": Q.DOCS[s][1], "need": "must", "why": ""} for s in slots],
            "message": (d.get("message") or {}).get("body", "").split("\n\n")[1:-1] if state in ("again", "duplicate") else [], "account": f["account_number"][-4:] if state == "approved" else "", "apply": invite(r["ws"], {}, {})["token"], "change": change_link(r["ws"], {}, {}, r["vendor_id"])["token"] if state == "approved" and r["kind"] == "new" and store.get_vendor(r["ws"], r["vendor_id"]) else None, "ref": r["id"][:6].upper(), "contact_email": store.POLICY["contact_email"], "review_days": store.POLICY["review_days"]}


def _correct(token, form, files):
    r = by_link(token)
    if track(r["ws"], {}, {}, token)["state"] != "asked": raise Refused(409, "No information is currently required.")
    try: pipeline.correct(r, form, files); return {"ok": True}
    except ValueError as e: raise Refused(422, str(e))


@route("POST", "track/{token}", "portal")
def answer(ws, b, files, token): return _correct(token, b.get("form") or {}, files)


# ---------------------------------------------------------------- how we work: the process, the figures, the rules and the questions
@route("GET", "me")
def me(ws, b, f): return {"name": pipeline.acting.get(), "sign_in": access.needed()}


@route("GET", "process")
def process(ws, b, f): return handbook.process()


@route("GET", "analytics")
def get_analytics(ws, b, f): return analytics.figures(store.list_runs(ws))


@route("GET", "rules")
def get_rules(ws, b, f): return handbook.rules()


@route("GET", "faqs")
def get_faqs(ws, b, f): return handbook.faqs()


# ---------------------------------------------------------------- connections
@route("GET", "connections")
def get_connections(ws, b, f): return connections()


@route("POST", "try/{what}")
def try_it(ws, b, f, what):
    """A direct call to a real outside source, to show the connection is real."""
    _tries[ws] = _tries.get(ws, 0) + 1
    if _tries[ws] > 40: raise Refused(429, "Lookup limit reached for this session.")
    a, c = str(b.get("a") or "").strip()[:80], str(b.get("b") or "").strip()[:40]
    if not a: raise Refused(422, "Enter a value to look up.")
    if what == "eu":
        if a[:2].upper() not in identity.EU: raise Refused(422, "Enter a VAT number starting with DE, FR, NL or IE.")
        return external.lookup_vies(a)
    if what == "sanctions": return watchlist.screen([a], False)
    if what == "ifsc": x = banks.branch(a); return {"state": "found", "name": x["bank"], "address": ", ".join(filter(None, [x["branch"], x["city"]])), "code": x["code"]} if x else {"state": "bad_ifsc"}
    if not external.configured(): raise Refused(409, "This service is not connected.")
    if external.mode() != "sandbox": raise Refused(403, "Manual lookups are disabled in production mode.")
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
    if any(r["status"] in ("queued", "running") for r in store.list_runs(ws)): raise Refused(409, "Wait for the current checks to finish.")
    store.reset(ws); return {"ok": True}
