"""Runs one submission through every stage. When the vendor corrects something, all of them run again, because a new
document can break something that matched before.

steps() is a generator: it does one stage at a time and pauses in between. The server drives it from a queue, one
submission at a time per workspace, so two copies of the same vendor cannot both be approved."""
import json, os, secrets, time, traceback, uuid
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from . import banks, external, reader, rules, store
from .extract import FIELDS as VALUES, NEEDS, extract, locate
from .names import both_names, owns_account
from .questions import DOCS, FIELDS, documents, home, label

# Three checks, then a decision, cheapest first. Outside lookups can cost money, so they only run once the papers are in order.
STAGES = [("form", "Application form", "Completeness"), ("read", "Documents", ""), ("identity", "Tax identity", "Consistency"), ("compare", "Form and documents compared", ""), ("bank", "Bank account", ""),
          ("known", "Internal records", "Verification"), ("outside", "Tax register, bank and sanctions lists", ""), ("decide", "Final status", "Decision")]
CHANGE = {"bank": "Consistency"}  # stages a bank change skips would leave their heading behind
PAUSE = int(os.getenv("STAGE_PAUSE_MS", "500")) / 1000  # a viewing pause so people can follow. Recorded timings exclude it.
TRIES = 3  # how often an outside service is asked when it does not respond
_queues = {}
acting = ContextVar("acting", default="Reviewer")  # the person signed in, so the log says who did it


def clean_form(raw):
    f = {k: " ".join(str(raw.get(k) or "").split())[:300] for k in FIELDS}
    for k, (_, _, _, choices) in FIELDS.items():
        if choices == "tick": f[k] = "yes" if f[k] in ("yes", "on", "true", "True") else ""
        elif choices and f[k] not in choices: f[k] = ""
    f["country"] = f["country"] or "IN"; f["bank_country"] = f["bank_country"] or f["country"]
    if not home(f): f["pan"] = f["udyam"] = f["no_tax_id"] = ""; f["msme"] = ""
    else: f["no_tax_id"] = f["no_tax_id"] or "no"; f["treaty"] = ""
    if f["no_tax_id"] == "yes": f["tax_id"] = ""
    for k in ("entity", "supply"): f[k + "_other"] = f[k + "_other"] if f["entity_type" if k == "entity" else k] == "other" else ""
    for k in ("tax_id", "pan", "bank_code", "udyam", "account_number", "postcode"): f[k] = f[k].upper().replace(" ", "") if k != "postcode" or home(f) else f[k].upper()
    if f["bank_country"] != "IN": f["bank_name"] = f["bank_branch"] = ""
    else:
        f["bank_local"] = ""
        if f["bank_name"] != "other": f["bank_other"] = f["bank_branch"] = ""
    if f["bank_country"] == f["country"]: f["bank_country_reason"] = ""
    if f["country"] == "US": f["tax_id"] = f["tax_id"].replace("-", "")
    if f["account_holder"] and owns_account(f["account_holder"], f): f["payee"] = f["payee_reason"] = ""
    return f


def _stages(kind): return [{"id": i, "title": t, "status": "waiting", "ms": None, "summary": "", "checks": [], "question": CHANGE.get(i, q) if kind == "bank_change" else q} for i, t, q in STAGES if kind == "new" or i not in ("identity", "compare")]
def note(run, text): run["log"].append({"at": time.time(), "text": text})
def submit(run): _queues.setdefault(run["ws"], ThreadPoolExecutor(max_workers=1)).submit(process, run)


def new_run(ws, form, files, sample=None, vendor=None, via="form", fast=False, replies=()):
    kind = "bank_change" if vendor else "new"
    f = clean_form(form)
    if vendor: f |= {k: vendor[k] for k in ("legal_name", "trade_name", "country", "entity_type", "tax_id", "pan", "email", "phone")} | {"_old": {k: vendor[k] for k in ("account_number", "bank_code", "phone")}}
    run = {"id": uuid.uuid4().hex[:12], "ws": ws, "token": secrets.token_urlsafe(18), "kind": kind, "created": time.time(), "updated": time.time(), "status": "queued", "error": None, "sample": sample, "round": 1, "allowance": 0, "rounds": [],
           "form": f, "files": {}, "outside_tries": 0, "review": None, "vendor_id": vendor["vendor_id"] if vendor else None, "log": [], "fast": fast, "replies": list(replies), "first": None, "readings": {}, "accepted": [], "asked_names": [], "restarts": 0} | _fresh(kind)
    attach(run, files); note(run, (f"{vendor['legal_name']} requested a change of bank account" if vendor else f"Application received from {f['legal_name'] or 'an unnamed vendor'}" + (" by email" if via == "email" else "")) + f", with {len(files)} document{'' if len(files) == 1 else 's'}")
    store.save_run(run); store.index_ref(run); submit(run); return run


def _fresh(kind): return {"error": None, "stages": _stages(kind), "documents": {}, "matrix": [], "outside": None, "reader": None, "decision": None, "asked": None}


def attach(run, files):
    for slot, (name, content) in files.items():
        run["files"][slot] = {"name": name, "round": run["round"], "sha": store.put_file(content)}


def again(run, why): run |= _fresh(run["kind"]) | {"status": "queued", "updated": time.time()}; note(run, why); store.save_run(run); store.index_ref(run); submit(run); return run


def explainable(run):
    """May the vendor say that the details are right? Yes, when all that is open is a difference, or when a reviewer has asked."""
    open_ = {c["id"] for c in open_checks(run, "vendor")}
    return open_ <= rules.EXPLAINABLE and bool(open_ or run.get("asked"))


def explanation(run, form, files):
    if not isinstance(e := form.get("explain"), dict): return None
    if not explainable(run): raise ValueError("Please correct the items listed.")
    e = {k: " ".join(str(e.get(k) or "").split())[:400] for k in ("why", "old", "text")}
    if e["why"] not in rules.EXPLAIN: raise ValueError("Select a reason.")
    if e["why"] == "renamed" and not e["old"]: raise ValueError("Enter the earlier name of the business.")
    if e["why"] == "renamed" and "extra" not in files: raise ValueError("Attach a document that shows both names.")
    if e["why"] != "renamed" and len(e["text"]) < 10: raise ValueError("Please explain the reason in a few words.")
    return e | {"ids": sorted({c["id"] for c in open_checks(run, "vendor")} | set((run.get("explained") or {}).get("ids", [])))}


def correct(run, form, files):
    """The vendor answers. Only what we asked for can change, whatever else the request contains."""
    asks = run["decision"]["asks"]; ok_f, ok_d = {k for a in asks for k in a["fields"]}, {k for a in asks for k in a["docs"]}; told = explanation(run, form, files)
    if told: ok_f, ok_d = set(), {"extra"}
    if ok_f & {"account_holder"}: ok_f |= {"payee", "payee_reason"}; ok_d |= {"payee_letter"}
    form, files = {k: v for k, v in form.items() if k in ok_f}, {k: v for k, v in files.items() if k in ok_d}
    if "legal_name" in form and run["form"]["account_holder"] == run["form"]["legal_name"]: form.setdefault("account_holder", form["legal_name"])  # same name typed twice, corrected once
    after = clean_form(run["form"] | form)
    changed = [label(k, after) if not k.startswith("d_") else "declarations" for k in ok_f if after[k] != run["form"][k]] + [DOCS[k][0] for k in files]
    if told: run["explained"] = told; changed = ["an explanation"] + changed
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


def read_all(run):
    """Reads every file once. One file can hold several papers, so each heading gets the paper that belongs under it, and a
    required paper that was not attached is looked for inside the others. Returns ({slot: document}, notes)."""
    papers, docs, notes = {}, {}, set(); run["files"] = {s: f for s, f in run["files"].items() if not f.get("inside")}
    def read(h):
        try: return extract(reader.read_document(store.get_file(h), store.POLICY["max_pages"]), run["form"])
        except reader.UnreadableDocument as e: return str(e)
    hs = list(dict.fromkeys(f["sha"] for f in run["files"].values()))
    with ThreadPoolExecutor(3) as pool: papers = dict(zip(hs, pool.map(read, hs)))  # several files wait for the AI reader at the same time
    for slot, info in run["files"].items():
        h, d = info["sha"], {"name": info["name"], "round": info["round"]}
        if isinstance(papers[h], str): docs[slot] = d | {"error": papers[h]}; continue
        docs[slot] = d | _paper(run, slot, h, next((p for p in papers[h] if p[1]["doc_type"] == slot), papers[h][0])); notes |= {p[3] for p in papers[h] if p[3]}
    for t, (need, _) in documents(run["form"], run["kind"]).items():
        if t in run["files"]: continue
        for slot, info in list(run["files"].items()):
            if isinstance(papers[info["sha"]], list) and len(papers[info["sha"]]) > 1 and (p := next((p for p in papers[info["sha"]] if p[1]["doc_type"] == t), None)):
                run["files"][t] = info | {"inside": slot}; docs[t] = {"name": info["name"], "round": info["round"], "inside": slot} | _paper(run, t, info["sha"], p); break
    return docs, notes


def _paper(run, slot, h, paper):
    doc, v, who, _ = paper
    if (m := run["readings"].get(slot)) and m["sha"] == h: v, who = dict.fromkeys(VALUES) | m["values"] | {"doc_type": slot}, "Reviewer"
    says = {"says": " ".join(w.text for l in doc.lines for w in l)[:8000]} if slot == "extra" else {}
    return says | {"pages": doc.numbers, "turns": {str(p): t for p, t in doc.scanned.items()}, "method": doc.method, "made_with": doc.made_with, "values": v, "boxes": {k: b for k in VALUES if v[k] and (b := locate(doc, v[k]))}, "reader": who}


def page_image(run, slot, n):
    """Pages are drawn when somebody looks at them, then kept on disk for the next time."""
    f, d = run["files"][slot], run["documents"].get(slot) or {}
    if d.get("error") or n not in d.get("pages", []): return None
    p = store.VAR / "pages" / f"{f['sha'][:24]}_{n}.jpg"
    if not p.exists():
        if (raw := store.get_file(f["sha"])) is None: return None
        p.write_bytes(reader.page_image(raw, n, d["turns"].get(str(n))))
    return p.read_bytes()


def steps(run):
    ws, policy, f, kind, checks, ev, told = run["ws"], store.POLICY, run["form"], run["kind"], [], {}, run.get("explained")
    def begin(id): run["stages"][[s["id"] for s in run["stages"]].index(id)]["status"] = "running"; store.save_run(run)
    def record(st, cs, ok):
        for c in cs:  # a difference the reviewer has already looked at and accepted. A new document or answer changes the wording, so it is asked again
            if c["status"] == "vendor" and (a := next((a for a in run["accepted"] if a["id"] == c["id"] and a["detail"] == c["detail"]), None)): c |= {"status": "info", "detail": f"{c['detail']} Accepted by the reviewer: {a['reason']}"}
            elif weak and c["status"] == "vendor" and c["id"] in told["ids"]: c |= {"status": "info", "detail": f"{c['detail']} Waiting for proof of the change of name."}
            elif c["status"] == "vendor" and told and c["id"] in told["ids"]: c |= {"status": "person", "detail": f"{c['detail']} The vendor says this is correct."}
            elif c["status"] == "vendor" and c["facts"].get("near") and c["id"] in run["asked_names"]: c |= {"status": "person", "detail": f"{c['detail']} The vendor was asked to correct this and the difference remains."}
        checks.extend(cs); st.done(ok, cs)
    weak = False  # the vendor said the business changed its name, and the document did not show it. Asked for once
    try:
        run["status"] = "running"
        for id in [s["id"] for s in run["stages"]]:
            begin(id); yield id
            with Stage(run, id) as st:
                if id == "form": record(st, rules.check_form(f, kind), "All required information received in a valid format.")
                elif id == "read":
                    run["documents"], notes = read_all(run); run["reader"] = ", ".join(sorted({d["reader"] for d in run["documents"].values() if d.get("reader")})) or None
                    for w in notes: note(run, w)
                    ev, run["filed"], cs = rules.file_documents(f, run["documents"], kind)
                    if told:  # what the vendor told us changes how everything after this is read, but only if their document supports it
                        proved = told["why"] == "renamed" and both_names((run["documents"].get("extra") or {}).get("says", ""), told["old"], f["legal_name"]); cs.append(rules.check_explanation(told, f, proved))
                        if proved: f = f | {"_was": told["old"]}
                        weak = told["why"] == "renamed" and not proved and "name_proof" not in run["asked_names"]
                    run["matrix"] = rules.matrix(f, ev, None, kind)
                    scans = sum(d.get("method") == "ocr" for d in run["documents"].values())
                    record(st, cs + (rules.check_dates(ev) if kind == "bank_change" else []), f"{len(run['documents'])} document{'' if len(run['documents']) == 1 else 's'} read" + (f", {scans} of them a scan" if scans else "") + ".")
                elif id == "identity": record(st, rules.check_identity(f, ev), "Tax numbers are valid and consistent." if home(f) else "Tax number format is valid.")
                elif id == "compare": st.idle = not ev; record(st, rules.compare(f, ev) + rules.check_history(run["documents"]), "No valid documents to compare." if st.idle else "The documents match the form.")
                elif id == "bank": st.idle = "bank" not in ev; record(st, rules.check_bank(f, ev, banks.branch(f["bank_code"]) if f["bank_country"] == "IN" else {}), "Awaiting valid proof of account." if st.idle else "The account is in the vendor's name.")
                elif id == "known":
                    earlier = [{"tax_id": r["form"]["tax_id"], "reason": r["decision"]["headline"]} for r in store.list_runs(ws) if r["id"] != run["id"] and r["status"] == "rejected" and r["decision"] and r["decision"]["lead"] not in ("no_identity", "tax_status", "register_status", "duplicate")] if kind == "new" else []
                    waiting = [{k: r["form"][k] for k in ("legal_name", "tax_id", "pan", "account_number", "bank_code", "email")} | {"ref": r["id"][:6].upper()} for r in store.list_runs(ws) if r["kind"] == "new" and r["status"] == "pending" and r["created"] < run["created"] and not (run["sample"] and r["sample"] == run["sample"])] if kind == "new" else []
                    record(st, rules.check_known(f, [v for v in store.vendors(ws) if v.get("run_id") != run["id"]], store.STAFF, earlier, kind, run["vendor_id"], waiting), "No duplicate, blocked vendor or undeclared relationship.")
                elif id == "outside":
                    if any(c["status"] in ("vendor", "reject") for c in checks): st.idle = True; st.done("Not started. Open items above must be resolved first.", [])
                    else:
                        x, n = None, 0
                        while n < TRIES and (x is None or any(s["state"] == "down" for s in x.values())):  # most outages are short, so it is tried again before anybody is asked
                            if n: time.sleep(0 if run["fast"] else min(PAUSE * 4, 4))
                            x = external.look_up(f, run["outside_tries"], kind, x); run["outside_tries"] += 1; n += 1
                        run["outside"] = x; run["matrix"] = rules.matrix(f, ev, x, kind)
                        asked = [n for n, s in (("the tax register", x["tax"]), ("the PAN record", x["pan"]), ("the bank", x["bank"]), ("the sanctions lists", x["watch"])) if s["state"] != "n/a"]
                        again_ = [rules.check("retried", "Automatic retry", "info", f"There was no answer at first. The details were confirmed on attempt {n}.")] if n > 1 and not any(s["state"] == "down" for s in x.values()) else []
                        record(st, rules.check_outside(f, x) + again_, f"Confirmed with {rules.listed(asked)}.")
                else:
                    n = len(checks); d = rules.decide(f, checks, run["round"], policy, kind, run["allowance"]); run["decision"] = d
                    if d["waiting_on"] == "vendor": run["asked_names"] = sorted({*run["asked_names"], *(c["id"] for c in checks if c["status"] == "vendor" and c["facts"].get("near"))})
                    st.done("", checks[n:]); st.s["summary"] = {"approved": "Approved.", "pending": f"Assigned to {d['owner'].lower()}.", "rejected": "Rejected."}[d["status"]]; st.s["outcome"] = d["status"]
        d = run["decision"]; note(run, f"Decision: {d['status']}. {d['headline']}")
        if d["status"] == "approved": run["vendor_id"] = store.add_vendor(ws, f, run["id"]); note(run, f"Added to the vendor list as {run['vendor_id']}")
        run["status"] = d["status"]
        if not run["first"] and not run["replies"]: run["first"] = {"status": d["status"], "waiting": d["waiting_on"], "lead": d["lead"]}
    except Exception:
        traceback.print_exc(); run["status"], run["error"] = "failed", "Processing stopped because of a system error. No decision was made."; note(run, run["error"])
    run["updated"] = time.time(); store.save_run(run)


def process(run):
    for _ in steps(run): time.sleep(0 if run["fast"] else PAUSE)
    if run["replies"] and run["decision"] and run["decision"]["waiting_on"] == "vendor":  # a test case that plays the vendor's side too
        d = store.SAMPLES / run["sample"] / run["replies"].pop(0); correct(run, json.loads((d / "form.json").read_text()), {p.stem: (p.name, p.read_bytes()) for p in d.glob("*.pdf")})


def recover():
    """Checks that were under way when the server stopped start again from the beginning. A check that keeps stopping the
    server goes to a person after two more tries."""
    for r in store.db.all("run"):
        if r["status"] not in ("queued", "running"): continue
        if r["restarts"] >= 2: r["status"], r["error"] = "failed", "Processing was interrupted three times. No decision was made."; note(r, r["error"]); store.save_run(r)
        else: r["restarts"] += 1; again(r, "The server restarted, so all checks were started again")


ACCEPTABLE = {"tax_name", "pan_name", "paper_name", "entity", "state", "bank_holder", "expired", "branch", "address"}  # judgement calls. Numbers that do not match are not on this list


def readable(run):
    """Documents a reviewer can type out by hand: every page can be seen, and something about it is unsettled."""
    if run["status"] != "pending": return []
    bad = {c["title"] for c in open_checks(run, "vendor", "person")}
    odd = lambda s, d: d["reader"] != "Reviewer" and (d["values"]["doc_type"] != s or any(not d["values"][k] for k in NEEDS.get(s, ["legal_name"])) or any(d["values"][k] and k not in d["boxes"] for k in NEEDS.get(s, [])) or d["method"] == "ocr" and bool(bad))
    return [{"slot": s, "name": DOCS[s][0], "fields": NEEDS.get(s, ["legal_name"])} for s, d in run["documents"].items() if not d.get("error") and s not in ("extra", "support") and odd(s, d)]


def read_by_hand(run, slot, values, reason):
    """The reviewer types what the document says. The same checks then run on it, so a person reads and the rules still decide."""
    spec = next((x for x in readable(run) if x["slot"] == slot), None)
    if not spec: raise ValueError("This document does not need to be entered by hand.")
    v = {k: " ".join(str(values.get(k) or "").split())[:200] for k in spec["fields"]}
    if not all(v.values()): raise ValueError("Enter every value as printed on the document.")
    run["readings"][slot] = {"sha": run["files"][slot]["sha"], "values": v, "reason": reason, "at": time.time()}
    return again(run, f"{acting.get()} entered the {DOCS[slot][0]} by hand: {reason}")


def accept(run, id, detail, reason):
    if not any(c["id"] == id and c["detail"] == detail and c["status"] == "vendor" and id in ACCEPTABLE for c in open_checks(run, "vendor")): raise ValueError("This item cannot be accepted. Ask the vendor to correct it.")
    run["accepted"].append({"id": id, "detail": detail, "reason": reason, "at": time.time()})
    return again(run, f"{acting.get()} accepted a difference: {detail} Reason: {reason}")


CALL_FIRST = {"renamed", "name_proof", "explained", "near_name", "outside_off", "blocked_owner", "bank_blocked", "bank_no_name", "holder", "shared_account", "bank_real_name", "register_name", "register_missing", "outside_down", "third_party", "bank_country", "bank_change", "sanctions"}


ACCOUNT = {"renamed", "name_proof", "explained", "near_name", "bank_blocked", "holder", "third_party", "bank_country", "shared_account", "bank_real_name"}  # a different account could settle these


def open_checks(run, *status): return [c for s in run["stages"] for c in s["checks"] if c["status"] in status]


def review(run, action, reason, confirmed, document=False, account=False):
    """A person settles a pending submission. The automatic decision is kept beside theirs, never overwritten."""
    who, d = acting.get(), run["decision"]
    if action == "ask":  # send it back to the vendor with a question
        asks = d["held_back"] + d["asks"] + [{"text": reason, "fields": ["account_holder", "bank_country", "account_number", "bank_code"] if account else [], "docs": (["bank"] if account else []) + (["extra"] if document else [])}]
        if not any(a["fields"] or a["docs"] for a in asks): raise ValueError("Select what the vendor may provide in reply.")
        run["decision"] = d | {"asks": asks, "waiting_on": "vendor"}; run["allowance"] += 1; run["asked"] = {"text": reason, "at": time.time()}; run["updated"] = time.time()
        note(run, f"{who} asked the vendor: {reason}"); store.save_run(run); return run
    if action == "approve":
        if v := open_checks(run, "vendor"): raise ValueError(f"Approval is not available while a vendor item is open: {rules.WORRIES.get(v[0]['id'], (v[0]['title'],))[0].lower()}.")
        tax = rules.canon(run["form"]["tax_id"])
        if run["kind"] == "new" and (any(c["id"] == "existing" for c in open_checks(run, "person")) or tax and any(rules.canon(v["tax_id"]) == tax and v["status"] != "blocked" for v in store.vendors(run["ws"]))): raise ValueError("This business is already an approved vendor. Update the existing record instead.")
        if {c["id"] for c in open_checks(run, "person")} & CALL_FIRST and not confirmed: raise ValueError("Confirm that you have verified this separately.")
        run["vendor_id"] = store.change_account(run["ws"], run["vendor_id"], run["form"], run["id"]) if run["kind"] == "bank_change" else store.add_vendor(run["ws"], run["form"], run["id"])
    run["review"] = {"action": action, "reason": reason, "confirmed": bool(confirmed), "by": who, "at": time.time()}; run["status"] = "approved" if action == "approve" else "rejected"; run["updated"] = time.time()
    note(run, f"{who} {'approved' if action == 'approve' else 'rejected'} it: {reason}" + (" (verified separately)" if confirmed else "") + ("" if action != "approve" else f". Account changed for {run['vendor_id']}" if run["kind"] == "bank_change" else f". Added as {run['vendor_id']}"))
    store.save_run(run); return run
