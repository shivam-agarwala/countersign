"""Runs one submission through every stage. When the vendor corrects something, all of them run again, because a new
document can break something that matched before.

steps() is a generator: it does one stage at a time and pauses in between. The server drives it from a queue, one
submission at a time per workspace, so two copies of the same vendor cannot both be approved."""
import json, os, secrets, time, traceback, uuid
from concurrent.futures import ThreadPoolExecutor
from . import external, identity, reader, rules, store
from .extract import FIELDS as VALUES, extract, locate
from .names import owns_account
from .questions import DOCS, FIELDS, home, label

# Three checks, then a decision, cheapest first. Outside lookups can cost money, so they only run once the papers are in order.
STAGES = [("form", "Application form", "Completeness"), ("read", "Documents", ""), ("identity", "Tax identity", "Consistency"), ("compare", "Form and documents compared", ""), ("bank", "Bank account", ""),
          ("known", "Internal records", "Verification"), ("outside", "Tax register, bank and sanctions lists", ""), ("decide", "Final status", "Decision")]
CHANGE = {"bank": "Consistency"}  # stages a bank change skips would leave their heading behind
PAUSE = int(os.getenv("STAGE_PAUSE_MS", "500")) / 1000  # a viewing pause so people can follow. Recorded timings exclude it.
_queues = {}


def clean_form(raw):
    f = {k: " ".join(str(raw.get(k) or "").split())[:300] for k in FIELDS}
    for k, (_, _, _, choices) in FIELDS.items():
        if choices == "tick": f[k] = "yes" if f[k] in ("yes", "on", "true", "True") else ""
        elif choices and f[k] not in choices: f[k] = ""
    f["country"] = f["country"] or "IN"; f["bank_country"] = f["bank_country"] or f["country"]
    if not home(f): f["pan"] = f["udyam"] = f["no_tax_id"] = ""; f["msme"] = ""
    else: f["no_tax_id"] = f["no_tax_id"] or "no"; f["treaty"] = ""
    if f["no_tax_id"] == "yes": f["tax_id"] = ""
    for k in ("tax_id", "pan", "bank_code", "udyam", "account_number", "postcode"): f[k] = f[k].upper().replace(" ", "") if k != "postcode" or home(f) else f[k].upper()
    if f["country"] == "US": f["tax_id"] = f["tax_id"].replace("-", "")
    if f["account_holder"] and owns_account(f["account_holder"], f): f["payee"] = f["payee_reason"] = ""
    return f


def _stages(kind): return [{"id": i, "title": t, "status": "waiting", "ms": None, "summary": "", "checks": [], "question": CHANGE.get(i, q) if kind == "bank_change" else q} for i, t, q in STAGES if kind == "new" or i not in ("identity", "compare")]
def file_path(run, slot): return store.VAR / "files" / f"{run['id']}_{run['files'][slot]['round']}_{slot}"
def note(run, text): run["log"].append({"at": time.time(), "text": text})
def submit(run): _queues.setdefault(run["ws"], ThreadPoolExecutor(max_workers=1)).submit(process, run)


def new_run(ws, form, files, sample=None, vendor=None, via="form", fast=False, replies=()):
    kind = "bank_change" if vendor else "new"
    f = clean_form(form)
    if vendor: f |= {k: vendor[k] for k in ("legal_name", "trade_name", "country", "entity_type", "tax_id", "pan", "email", "phone")} | {"_old": {k: vendor[k] for k in ("account_number", "bank_code", "phone")}}
    run = {"id": uuid.uuid4().hex[:12], "ws": ws, "token": secrets.token_urlsafe(18), "kind": kind, "created": time.time(), "updated": time.time(), "status": "queued", "error": None, "sample": sample, "round": 1, "allowance": 0, "rounds": [],
           "form": f, "files": {}, "outside_tries": 0, "review": None, "vendor_id": vendor["vendor_id"] if vendor else None, "log": [], "fast": fast, "replies": list(replies), "first": None} | _fresh(kind)
    attach(run, files); note(run, (f"{vendor['legal_name']} requested a change of bank account" if vendor else f"Application received from {f['legal_name'] or 'an unnamed vendor'}" + (" by email" if via == "email" else "")) + f", with {len(files)} document{'' if len(files) == 1 else 's'}")
    store.save_run(run); submit(run); return run


def _fresh(kind): return {"stages": _stages(kind), "documents": {}, "matrix": [], "outside": None, "reader": None, "decision": None, "asked": None}


def attach(run, files):
    for slot, (name, content) in files.items():
        run["files"][slot] = {"name": name, "round": run["round"]}; file_path(run, slot).with_suffix(".pdf").write_bytes(content)


def again(run, why): run |= _fresh(run["kind"]) | {"status": "queued", "updated": time.time()}; note(run, why); store.save_run(run); submit(run); return run


def correct(run, form, files):
    """The vendor answers. Only what we asked for can change, whatever else the request contains."""
    asks = run["decision"]["asks"]; ok_f, ok_d = {k for a in asks for k in a["fields"]}, {k for a in asks for k in a["docs"]}
    if ok_f & {"account_holder"}: ok_f |= {"payee", "payee_reason"}; ok_d |= {"payee_letter"}
    form, files = {k: v for k, v in form.items() if k in ok_f}, {k: v for k, v in files.items() if k in ok_d}
    after = clean_form(run["form"] | form)
    changed = [label(k, after) if not k.startswith("d_") else "declarations" for k in ok_f if after[k] != run["form"][k]] + [DOCS[k][0] for k in files]
    if not changed: raise ValueError("No changes were made. Correct an answer or attach a document.")
    run["rounds"].append({"round": run["round"], "headline": run["decision"]["headline"], "asked": [a["text"] for a in asks], "at": run["updated"]})
    run["round"] += 1; run["form"] = after | ({"_old": run["form"]["_old"]} if "_old" in run["form"] else {}); attach(run, files)
    return again(run, f"Vendor sent: {', '.join(dict.fromkeys(changed))}. Submission {run['round']}, all checks repeated")


class Stage:
    def __init__(self, run, id): self.run, self.s, self.idle = run, next(s for s in run["stages"] if s["id"] == id), False
    def __enter__(self): self.t = time.perf_counter(); return self
    def done(self, ok, checks):
        bad = [c for c in checks if c["status"] in ("vendor", "person", "reject")]
        self.s["summary"], self.s["checks"] = (ok if not bad else f"{len(bad)} issue{'s' if len(bad) > 1 else ''} found."), checks
    def __exit__(self, kind, e, tb):
        self.s["ms"] = round((time.perf_counter() - self.t) * 1000); found = {c["status"] for c in self.s["checks"]}
        self.s["status"] = "failed" if e else next((x for x in ("reject", "person", "vendor") if x in found), "skipped" if self.idle else "pass"); store.save_run(self.run)


def read_one(run, slot):
    info, p = run["files"][slot], file_path(run, slot); d = {"name": info["name"], "round": info["round"]}
    try: doc = reader.read_document(p.with_suffix(".pdf").read_bytes(), store.POLICY["max_pages"])
    except reader.UnreadableDocument as e: return slot, d | {"error": str(e)}, None
    for i, im in enumerate(doc.images): p.with_name(f"{p.name}_{i}.jpg").write_bytes(im)
    v, who, warn = extract(doc)
    return slot, d | {"pages": doc.pages, "method": doc.method, "made_with": doc.made_with, "values": v, "boxes": {k: b for k in VALUES if v[k] and (b := locate(doc, v[k]))}, "reader": who}, warn


def read_all(run):
    with ThreadPoolExecutor(4) as pool: return list(pool.map(lambda s: read_one(run, s), run["files"]))


def steps(run):
    ws, policy, f, kind, checks, ev = run["ws"], store.POLICY, run["form"], run["kind"], [], {}
    def begin(id): run["stages"][[s["id"] for s in run["stages"]].index(id)]["status"] = "running"; store.save_run(run)
    def record(st, cs, ok): checks.extend(cs); st.done(ok, cs)
    try:
        run["status"] = "running"
        for id in [s["id"] for s in run["stages"]]:
            begin(id); yield id
            with Stage(run, id) as st:
                if id == "form": record(st, rules.check_form(f, kind), "All required information received in a valid format.")
                elif id == "read":
                    got = read_all(run); run["documents"] = {s: d for s, d, _ in got}; run["reader"] = next((d["reader"] for _, d, _ in got if d.get("reader")), None)
                    for w in {w for _, _, w in got if w}: note(run, w)
                    ev, run["filed"], cs = rules.file_documents(f, run["documents"], kind); run["matrix"] = rules.matrix(f, ev, None, kind)
                    scans = sum(d.get("method") == "ocr" for d in run["documents"].values())
                    record(st, cs + (rules.check_dates(ev) if kind == "bank_change" else []), f"{len(run['documents'])} document{'' if len(run['documents']) == 1 else 's'} read" + (f", {scans} of them a scan" if scans else "") + ".")
                elif id == "identity": record(st, rules.check_identity(f, ev), "Tax numbers are valid and consistent." if home(f) else "Tax number format is valid.")
                elif id == "compare": st.idle = not ev; record(st, rules.compare(f, ev) + rules.check_history(run["documents"]), "No valid documents to compare." if st.idle else "The documents match the form.")
                elif id == "bank": st.idle = "bank" not in ev; record(st, rules.check_bank(f, ev), "Awaiting valid proof of account." if st.idle else "The account is in the vendor's name.")
                elif id == "known":
                    earlier = [{"tax_id": r["form"]["tax_id"], "reason": r["decision"]["headline"]} for r in store.list_runs(ws) if r["id"] != run["id"] and r["status"] == "rejected" and r["decision"] and r["decision"]["lead"] not in ("no_identity", "tax_status", "register_status")] if kind == "new" else []
                    record(st, rules.check_known(f, store.vendors(ws), store.STAFF, earlier, kind, run["vendor_id"]), "No duplicate, blocked vendor or undeclared relationship.")
                elif id == "outside":
                    if any(c["status"] in ("vendor", "reject") for c in checks): st.idle = True; st.done("Not started. Open items above must be resolved first.", [])
                    else:
                        x = external.look_up(f, run["outside_tries"], kind); run["outside"] = x; run["outside_tries"] += 1; run["matrix"] = rules.matrix(f, ev, x, kind)
                        asked = [n for n, s in (("the tax register", x["tax"]), ("the bank", x["bank"]), ("the sanctions lists", x["watch"])) if s["state"] != "n/a"]
                        record(st, rules.check_outside(f, x), f"Confirmed with {rules.listed(asked)}.")
                else:
                    n = len(checks); d = rules.decide(f, checks, run["round"], policy, kind, run["allowance"]); run["decision"] = d
                    st.done("", checks[n:]); st.s["summary"] = {"approved": "Approved.", "pending": f"Assigned to {d['owner'].lower()}.", "rejected": "Rejected."}[d["status"]]; st.s["outcome"] = d["status"]
        d = run["decision"]; note(run, f"Decision: {d['status']}. {d['headline']}")
        if d["status"] == "approved": run["vendor_id"] = store.add_vendor(ws, f, run["id"]); note(run, f"Added to the vendor list as {run['vendor_id']}")
        run["status"] = d["status"]
        if not run["first"] and not run["replies"]: run["first"] = {"status": d["status"], "waiting": d["waiting_on"], "lead": d["lead"]}
    except Exception:
        traceback.print_exc(); run["status"], run["error"] = "failed", "Processing stopped because of a system error. No decision was made. Please resubmit."; note(run, run["error"])
    run["updated"] = time.time(); store.save_run(run)


def process(run):
    for _ in steps(run): time.sleep(0 if run["fast"] else PAUSE)
    if run["replies"] and run["decision"] and run["decision"]["waiting_on"] == "vendor":  # a test case that plays the vendor's side too
        d = store.SAMPLES / run["sample"] / run["replies"].pop(0); correct(run, json.loads((d / "form.json").read_text()), {p.stem: (p.name, p.read_bytes()) for p in d.glob("*.pdf")})


CALL_FIRST = {"bank_blocked", "bank_no_name", "holder", "shared_account", "bank_real_name", "register_name", "register_missing", "outside_down", "third_party", "bank_country", "bank_change", "sanctions"}


ACCOUNT = {"bank_blocked", "holder", "third_party", "bank_country", "shared_account", "bank_real_name"}  # a different account could settle these


def open_checks(run, *status): return [c for s in run["stages"] for c in s["checks"] if c["status"] in status]


def review(run, action, reason, confirmed, document=False, account=False):
    """A person settles a pending submission. The automatic decision is kept beside theirs, never overwritten."""
    who, d = "Reviewer", run["decision"]
    if action == "ask":  # send it back to the vendor with a question
        asks = d["held_back"] + d["asks"] + [{"text": reason, "fields": ["account_holder", "bank_country", "account_number", "bank_code"] if account else [], "docs": (["bank"] if account else []) + (["extra"] if document else [])}]
        if not any(a["fields"] or a["docs"] for a in asks): raise ValueError("Select what the vendor may provide in reply.")
        run["decision"] = d | {"asks": asks, "waiting_on": "vendor"}; run["allowance"] += 1; run["asked"] = {"text": reason, "at": time.time()}; run["updated"] = time.time()
        note(run, f"{who} asked the vendor: {reason}"); store.save_run(run); return run
    if action == "approve":
        if v := open_checks(run, "vendor"): raise ValueError(f"Approval is not available while a vendor item is open: {rules.WORRIES.get(v[0]['id'], (v[0]['title'],))[0].lower()}.")
        if any(c["id"] == "existing" for c in open_checks(run, "person")): raise ValueError("This business is already an approved vendor. Update the existing record instead.")
        if {c["id"] for c in open_checks(run, "person")} & CALL_FIRST and not confirmed: raise ValueError("Confirm that you have verified this independently.")
        run["vendor_id"] = store.change_account(run["ws"], run["vendor_id"], run["form"], run["id"]) if run["kind"] == "bank_change" else store.add_vendor(run["ws"], run["form"], run["id"])
    run["review"] = {"action": action, "reason": reason, "confirmed": bool(confirmed), "at": time.time()}; run["status"] = "approved" if action == "approve" else "rejected"; run["updated"] = time.time()
    note(run, f"{who} {'approved' if action == 'approve' else 'rejected'} it: {reason}" + (" (independently verified)" if confirmed else "") + ("" if action != "approve" else f". Account changed for {run['vendor_id']}" if run["kind"] == "bank_change" else f". Added as {run['vendor_id']}"))
    store.save_run(run); return run
