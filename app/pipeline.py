"""Runs one submission through every stage. When the vendor corrects something, all of them run again, because a new
document can break something that matched before.

steps() is a generator: it does one stage at a time and pauses in between. The server drives it from a queue, one
submission at a time per workspace, so two copies of the same vendor cannot both be approved."""
import os, secrets, time, traceback, uuid
from concurrent.futures import ThreadPoolExecutor
from . import external, identity, reader, rules, store
from .extract import FIELDS as VALUES, extract, locate
from .names import owns_account
from .questions import DOCS, FIELDS, home, label

# Three checks, then a decision, cheapest first. Outside lookups can cost money, so they only run once the papers are in order.
STAGES = [("form", "Check the answers", "Completeness: is everything here, and is it the right thing?"), ("read", "Read the documents", ""), ("identity", "Test the tax identity", "Consistency: does it all describe one business?"),
          ("compare", "Compare answers and documents", ""), ("bank", "Check the bank account", ""), ("known", "Check our own records", "Credibility: do our records and the outside world back it up?"),
          ("outside", "Ask the tax register, the bank and the sanctions lists", ""), ("decide", "Decide", "Decision")]
CHANGE = {"bank": "Consistency: does it all describe one business?"}  # stages a bank change skips would leave their heading behind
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


def new_run(ws, form, files, sample=None, vendor=None, via="form"):
    kind = "bank_change" if vendor else "new"
    f = clean_form(form)
    if vendor: f |= {k: vendor[k] for k in ("legal_name", "trade_name", "country", "entity_type", "tax_id", "pan", "email", "phone")} | {"_old": {k: vendor[k] for k in ("account_number", "bank_code", "phone")}}
    run = {"id": uuid.uuid4().hex[:12], "ws": ws, "token": secrets.token_urlsafe(18), "kind": kind, "created": time.time(), "updated": time.time(), "status": "queued", "error": None, "sample": sample, "round": 1, "allowance": 0, "rounds": [],
           "form": f, "files": {}, "outside_tries": 0, "review": None, "vendor_id": vendor["vendor_id"] if vendor else None, "log": []} | _fresh(kind)
    attach(run, files); note(run, (f"{vendor['legal_name']} asked to change its bank account" if vendor else f"Received from {f['legal_name'] or 'an unnamed vendor'} by {via}") + f", with {len(files)} document{'' if len(files) == 1 else 's'}")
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
    if not changed: raise ValueError("Nothing has changed yet. Correct an answer or upload a document.")
    run["rounds"].append({"round": run["round"], "headline": run["decision"]["headline"], "asked": [a["text"] for a in asks], "at": run["updated"]})
    run["round"] += 1; run["form"] = after | ({"_old": run["form"]["_old"]} if "_old" in run["form"] else {}); attach(run, files)
    return again(run, f"Vendor sent: {', '.join(dict.fromkeys(changed))}. Every check starts again (attempt {run['round']})")


class Stage:
    def __init__(self, run, id): self.run, self.s = run, next(s for s in run["stages"] if s["id"] == id)
    def __enter__(self): self.t = time.perf_counter(); return self
    def done(self, ok, checks):
        bad = [c for c in checks if c["status"] in ("vendor", "person", "reject")]
        self.s["summary"], self.s["checks"] = (ok if not bad else f"{len(bad)} problem{'s' if len(bad) > 1 else ''} found."), checks
    def __exit__(self, kind, e, tb):
        self.s["ms"] = round((time.perf_counter() - self.t) * 1000); found = {c["status"] for c in self.s["checks"]}
        self.s["status"] = "failed" if e else next((x for x in ("reject", "person", "vendor") if x in found), "pass"); store.save_run(self.run)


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
                if id == "form": record(st, rules.check_form(f, kind), "Nothing is missing, and every number has the right shape.")
                elif id == "read":
                    got = read_all(run); run["documents"] = {s: d for s, d, _ in got}; run["reader"] = next((d["reader"] for _, d, _ in got if d.get("reader")), None)
                    for w in {w for _, _, w in got if w}: note(run, w)
                    ev, run["filed"], cs = rules.file_documents(f, run["documents"], kind); run["matrix"] = rules.matrix(f, ev, None, kind)
                    scans = sum(d.get("method") == "ocr" for d in run["documents"].values())
                    record(st, cs + (rules.check_dates(ev) if kind == "bank_change" else []), f"{len(run['documents'])} document{'' if len(run['documents']) == 1 else 's'} read" + (f", {scans} of them a scan" if scans else "") + ". Each is what it should be.")
                elif id == "identity": record(st, rules.check_identity(f, ev), "The numbers agree with each other." if home(f) else "Format only for this country.")
                elif id == "compare": record(st, rules.compare(f, ev) + rules.check_history(run["documents"]), "The documents back the answers.")
                elif id == "bank": record(st, rules.check_bank(f, ev), "The account belongs to this business.")
                elif id == "known":
                    earlier = [{"tax_id": r["form"]["tax_id"], "reason": r["decision"]["headline"]} for r in store.list_runs(ws) if r["id"] != run["id"] and r["status"] == "rejected" and r["decision"] and r["decision"]["lead"] not in ("no_identity", "tax_status", "register_status")] if kind == "new" else []
                    record(st, rules.check_known(f, store.vendors(ws), store.STAFF, earlier, kind, run["vendor_id"]), "Nobody we blocked, no duplicate, and no undeclared link.")
                elif id == "outside":
                    if any(c["status"] in ("vendor", "reject") for c in checks): st.done("Not run. The problems above come first, so no paid lookup is wasted.", [])
                    else:
                        x = external.look_up(f, run["outside_tries"], kind); run["outside"] = x; run["outside_tries"] += 1; run["matrix"] = rules.matrix(f, ev, x, kind)
                        asked = [n for n, s in (("the tax register", x["tax"]), ("the bank", x["bank"]), ("the sanctions lists", x["watch"])) if s["state"] != "n/a"]
                        record(st, rules.check_outside(f, x), f"Nothing against them from {rules.listed(asked)}.")
                else:
                    n = len(checks); d = rules.decide(f, checks, run["round"], policy, kind, run["allowance"]); run["decision"] = d
                    st.done("", checks[n:]); st.s["summary"] = {"approved": "Every check passed.", "pending": f"Waiting on {d['owner'].lower()}.", "rejected": "Cannot be onboarded."}[d["status"]]; st.s["outcome"] = d["status"]
        d = run["decision"]; note(run, f"Decision: {d['status']}. {d['headline']}")
        if d["status"] == "approved": run["vendor_id"] = store.add_vendor(ws, f, run["id"]); note(run, f"Added to the vendor list as {run['vendor_id']}")
        run["status"] = d["status"]
    except Exception:
        traceback.print_exc(); run["status"], run["error"] = "failed", "Something went wrong in this stage. Nothing was approved. Send it again or review it by hand."; note(run, run["error"])
    run["updated"] = time.time(); store.save_run(run)


def process(run):
    for _ in steps(run): time.sleep(PAUSE)


CALL_FIRST = {"holder", "shared_account", "bank_real_name", "register_name", "register_missing", "outside_down", "third_party", "bank_country", "bank_change", "sanctions"}


ACCOUNT = {"holder", "third_party", "bank_country", "shared_account", "bank_real_name"}  # a different account could settle these


def open_checks(run, *status): return [c for s in run["stages"] for c in s["checks"] if c["status"] in status]


def review(run, action, reason, confirmed, document=False, account=False):
    """A person settles a pending submission. The automatic decision is kept beside theirs, never overwritten."""
    who, d = "Reviewer", run["decision"]
    if action == "ask":  # send it back to the vendor with a question
        asks = d["held_back"] + d["asks"] + [{"text": reason, "fields": ["account_holder", "bank_country", "account_number", "bank_code"] if account else [], "docs": (["bank"] if account else []) + (["extra"] if document else [])}]
        if not any(a["fields"] or a["docs"] for a in asks): raise ValueError("Tick what they may send, so the vendor has a way to answer.")
        run["decision"] = d | {"asks": asks, "waiting_on": "vendor"}; run["allowance"] += 1; run["asked"] = {"text": reason, "at": time.time()}; run["updated"] = time.time()
        note(run, f"{who} asked the vendor: {reason}"); store.save_run(run); return run
    if action == "approve":
        if v := open_checks(run, "vendor"): raise ValueError(f"This cannot be approved by hand: {rules.WORRIES.get(v[0]['id'], (v[0]['title'],))[0].lower()}. The vendor has to fix it first.")
        if any(c["id"] == "existing" for c in open_checks(run, "person")): raise ValueError("They are already on the vendor list. Update that record instead.")
        if {c["id"] for c in open_checks(run, "person")} & CALL_FIRST and not confirmed: raise ValueError("Tick the box to say you confirmed this yourself.")
        run["vendor_id"] = store.change_account(run["ws"], run["vendor_id"], run["form"], run["id"]) if run["kind"] == "bank_change" else store.add_vendor(run["ws"], run["form"], run["id"])
    run["review"] = {"action": action, "reason": reason, "confirmed": bool(confirmed), "at": time.time()}; run["status"] = "approved" if action == "approve" else "rejected"; run["updated"] = time.time()
    note(run, f"{who} {'approved' if action == 'approve' else 'rejected'} it: {reason}" + (" (confirmed independently)" if confirmed else "") + ("" if action != "approve" else f". Account changed for {run['vendor_id']}" if run["kind"] == "bank_change" else f". Added as {run['vendor_id']}"))
    store.save_run(run); return run
