"""Every check, and the decision. Pure functions: same submission in, same answer out. No model calls.

A check returns one of:
  pass    agrees
  info    worth knowing, does not change the status
  vendor  the vendor can fix this, so ask them            -> pending
  person  someone on our side must look, vendor not told  -> pending
  reject  cannot be onboarded                             -> rejected

The split between "vendor" and "person" is the main design choice. Honest mistakes go back to the vendor with a
precise request. Signs of fraud go to a person quietly, because telling the sender what gave them away teaches them.

Who someone is related to never counts against them. Only the evidence does: a declared family link is recorded and
the vendor carries on. A link our records show but the vendor denied is a false statement, and that does count.
"""
import re
from datetime import date, timedelta
from . import identity as I
from .names import matches, owns_account, same_name
from .questions import DOCS, PAYEE, documents, fields, home, label, third_party
from .util import canon, parse_date, squash

FREE_MAIL = {"gmail.com", "yahoo.com", "yahoo.co.in", "outlook.com", "hotmail.com", "rediffmail.com", "icloud.com", "proton.me"}
CORE = ("tax", "pan", "bank", "msme")


def check(id, title, status, detail, ask=None, fields=(), docs=(), **facts):
    """ask, fields and docs describe exactly what the vendor will be shown and allowed to change."""
    return {"id": id, "title": title, "status": status, "detail": detail, "ask": ask, "fields": list(fields), "docs": list(docs), "facts": facts}


def kind_name(k): return I.ENTITY.get(k, I.ENTITY["other"]).lower().replace("llp", "LLP")
def doc(k): return DOCS[k][0]
def Doc(k): return doc(k)[0].upper() + doc(k)[1:]
def listed(xs): xs = list(xs); return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


# =====================================================================  COMPLETENESS
def format_problems(f):
    """{field: what is wrong}. Also used by the form, as the vendor types."""
    p = {}
    if f["tax_id"] and (e := I.valid_tax_id(f["country"], f["tax_id"])): p["tax_id"] = e
    if f["pan"] and not I.valid_pan(f["pan"]): p["pan"] = f"{f['pan']} is not a valid PAN. It should look like ABCDE1234F."
    if f["postcode"] and home(f) and not I.pin_states(f["postcode"]): p["postcode"] = f"{f['postcode']} is not a valid PIN code. It has 6 digits."
    if f["email"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]{2,}", f["email"]): p["email"] = f"{f['email']} is not a valid email address."
    if f["remit_email"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]{2,}", f["remit_email"]): p["remit_email"] = f"{f['remit_email']} is not a valid email address."
    if f["phone"] and not 8 <= len(re.sub(r"\D", "", f["phone"])) <= 15: p["phone"] = "Give the full phone number, with area or country code."
    if f["udyam"] and not re.fullmatch(r"UDYAM-[A-Z]{2}-\d{2}-\d{7}", f["udyam"]): p["udyam"] = f"{f['udyam']} is not a valid Udyam number. It should look like UDYAM-MH-26-0012345."
    if f["bank_code"]:
        if f["bank_country"] == "IN" and not I.valid_ifsc(f["bank_code"]): p["bank_code"] = f"{f['bank_code']} is not a valid IFSC. It has 11 characters and the fifth is always zero."
        if f["bank_country"] != "IN":
            if not I.valid_swift(f["bank_code"]): p["bank_code"] = f"{f['bank_code']} is not a valid SWIFT code. It has 8 or 11 characters."
            elif squash(f["bank_code"])[4:6] != f["bank_country"]: p["bank_code"] = f"This SWIFT code belongs to a bank in {I.BANK_COUNTRIES.get(squash(f['bank_code'])[4:6], 'another country')}, not {I.BANK_COUNTRIES[f['bank_country']]}."
    if f["account_number"]:
        if f["bank_country"] == "IN" and not re.fullmatch(r"\d{8,18}", squash(f["account_number"])): p["account_number"] = "An Indian account number has 8 to 18 digits."
        elif f["bank_country"] != "IN" and I.is_iban(f["account_number"]):
            if not I.valid_iban(f["account_number"]): p["account_number"] = "This IBAN has a mistyped character. Its check digits do not fit."
            elif squash(f["account_number"])[:2] != f["bank_country"]: p["account_number"] = f"This IBAN starts with {squash(f['account_number'])[:2]}, which is not {I.BANK_COUNTRIES[f['bank_country']]}."
    return p


def check_form(f, kind="new"):
    need = [k for k, n in fields(f, kind).items() if n == "must"]
    gone = [k for k in need if not f[k] and k != "payee"]  # a missing explanation of the payee is judged with the bank account
    bad, out = format_problems(f), []
    names = [label(k, f) if not k.startswith("d_") else "the declarations" for k in gone]; names = list(dict.fromkeys(names))
    out.append(check("complete", "Every required answer", "vendor", f"Missing: {listed(names)}.", f"Fill in: {listed(names)}.", gone) if gone else check("complete", "Every required answer", "pass", f"All {len(need)} answers this vendor needs are here."))
    pan_ok, gst_ok = home(f) and I.valid_pan(f["pan"]), home(f) and f["tax_id"] and "tax_id" not in bad
    for k, e in bad.items():
        if k == "tax_id" and pan_ok: e += " " + I.gstin_slip(f["tax_id"], f["pan"]) + " The PAN is valid, so everything else is kept."
        if k == "pan" and gst_ok: e += f" The GSTIN is valid and contains PAN {I.pan_in(f['tax_id'])}."
        out.append(check("format", f"Format of {label(k, f)}", "vendor", e, e, [k] + (["country"] if k == "tax_id" and not home(f) else []), field=k))
    if not bad: out.append(check("format", "Number formats", "pass", f"Every number has the right shape for {I.COUNTRIES[f['country']][0]}" + (", and the GSTIN check character is right." if gst_ok else ".")))
    if f["email"].split("@")[-1].lower() in FREE_MAIL and f["entity_type"] == "company": out.append(check("mail", "Email address", "info", "A registered company using a free email address. Common for small firms, so noted only."))
    return out


def file_documents(f, docs, kind="new"):
    """Files are sorted by what they are, not by the slot they were dropped in. Returns (evidence by type, {type: slot}, checks)."""
    wanted = documents(f, kind); need, out, by = [k for k, (n, _) in wanted.items() if n == "must"], [], {}
    what = lambda d: "incorporation" if d["values"]["doc_type"] == "licence" and "licence" not in wanted and "incorporation" in wanted else d["values"]["doc_type"]
    for slot, d in docs.items():
        if d.get("error"): out.append(check("unreadable", Doc(slot), "vendor", d["error"], f"Upload a clearer copy of your {doc(slot)}.", docs=[slot])); continue
        t = what(d)
        if slot != "extra" and t in wanted and (t not in by or slot == t): by[t] = slot
    unread = {s for s, d in docs.items() if d.get("error")}
    moved = [t for t, s in by.items() if s != t and not (t in docs and not docs[t].get("error") and what(docs[t]) == t)]
    for t in need:
        if t in by or t in unread: continue
        if t in docs:
            k = docs[t]["values"]["doc_type"]; seen = f"your {doc(k)}" if k in DOCS and k != "extra" else "a different document"
            out.append(check("wrong_document", Doc(t), "vendor", f"The file uploaded as {doc(t)} is {'a ' + doc(k) if k in DOCS and k != 'extra' else 'something else'}.", f"Upload your {doc(t)}: {DOCS[t][1][0].lower() + DOCS[t][1][1:] if t != 'pan' else 'PAN card copy'}. The file we received for this was {seen}.", docs=[t]))
        else: out.append(check("missing_document", Doc(t), "vendor", f"No {doc(t)} was uploaded.", f"Upload your {doc(t)}. {wanted[t][1]}", docs=[t]))
    if moved: out.append(check("refiled", "Documents in the wrong place", "info", f"The {listed(doc(t) for t in moved)} came in under the wrong heading. Sorted out without asking the vendor."))
    if not any(c["status"] == "vendor" for c in out): out.insert(0, check("documents", "Right documents", "pass", f"All {len(need)} documents this vendor needs are here, and each one is what it should be."))
    keys = {"tax": ["tax_id", "legal_name"], "pan": ["pan", "legal_name"], "bank": ["account_holder", "account_number", "bank_code"], "msme": ["udyam"], "payee_letter": ["legal_name", "payee"]}
    ghosts = [(t, k) for t, s in by.items() for k in keys.get(t, []) if docs[s]["values"][k] and k not in docs[s]["boxes"]]
    if ghosts: out.append(check("traceable", "Values found on the page", "person", "The reader reported values that could not be found on the page, on the " + listed(dict.fromkeys(doc(t) for t, _ in ghosts)) + ". Compare by eye."))
    return {t: docs[s]["values"] for t, s in by.items()}, by, out


def check_dates(ev, today=None):
    today, out = today or date.today(), []
    for t, v in ev.items():
        until = parse_date(v.get("valid_until"))
        if not until: continue
        day = f"{date.fromisoformat(until).day} {date.fromisoformat(until):%B %Y}"
        if until < today.isoformat(): out.append(check("expired", Doc(t), "info" if t == "quality" else "vendor", f"It expired on {day}.", f"Your {doc(t)} expired on {day}. Upload the current one.", docs=[t]))
        elif until < (today + timedelta(days=30)).isoformat(): out.append(check("expiring", Doc(t), "info", f"Valid today, but it expires on {day}. Ask for the new one before then."))
        else: out.append(check("in_date", Doc(t), "pass", f"Valid until {day}."))
    return out


# =====================================================================  CONSISTENCY
def usable_identity(f, ev):
    """Is there any valid tax identity at all, typed or on paper?"""
    papers = [v.get(k) for v in ev.values() for k in ("tax_id", "pan") if v.get(k)]
    good = lambda n: I.valid_tax_id(f["country"], n) is None or (home(f) and I.valid_pan(n))
    return any(good(n) for n in [f["tax_id"], f["pan"], *papers] if n)


def check_identity(f, ev):
    if not usable_identity(f, ev):
        what = "GSTIN nor the PAN" if home(f) else I.COUNTRIES[f["country"]][1] + " typed"
        return [check("no_identity", "A usable tax identity", "reject", f"Neither the {what} is valid, and no document shows a valid one. There is nothing to verify this business against." if home(f) else f"The {what} is not valid, and no document shows a valid one. There is nothing to verify this business against.")]
    if not home(f): return [check("identity", "Tax identity", "info", f"The cross-checks inside a GSTIN only exist for India. {I.COUNTRIES[f['country']][0]} vendors get a format check, a register check where one is open, and a person's sign-off.")]
    out, pan = [], f["pan"] if I.valid_pan(f["pan"]) else None
    if f["no_tax_id"] == "yes": out.append(check("no_gstin", "No GSTIN", "person", f"{f['legal_name'] or 'The vendor'} says they are not registered for GST. That can be legitimate for a small supplier, so it is not refused, but a person confirms it."))
    elif not f["tax_id"] or I.valid_tax_id("IN", f["tax_id"]): out.append(check("identity", "PAN inside the GSTIN", "info", "Waiting for a valid GSTIN. The PAN keeps this submission alive."))
    elif pan:
        inside = I.pan_in(f["tax_id"])
        if inside == squash(pan): out.append(check("identity", "PAN inside the GSTIN", "pass", f"Characters 3 to 12 of the GSTIN are {inside}, the same as the PAN given."))
        else:
            k1, k2 = (kind_name(I.PAN_KIND.get(p[3], "other")) for p in (inside, squash(pan)))
            out.append(check("identity", "PAN inside the GSTIN", "vendor", f"The GSTIN belongs to PAN {inside} ({k1}), but the PAN given is {pan} ({k2}). Each number is valid alone. This often happens when an old firm becomes a company and keeps using the old GSTIN.",
                             f"Your GSTIN and PAN belong to two different businesses. Tell us which one will invoice us, and send the GSTIN and documents for that one. The GSTIN contains PAN {inside}. You gave PAN {pan}.", ["legal_name", "entity_type", "tax_id", "pan"], ["tax", "pan"]))
    if pan:
        k = I.PAN_KIND.get(squash(pan)[3], "other")
        if k != f["entity_type"] and f["entity_type"]: out.append(check("entity", "Type of business", "vendor", f"The form says {kind_name(f['entity_type'])}, but the fourth letter of the PAN ({pan[3]}) means {kind_name(k)}.", f"You chose {kind_name(f['entity_type'])}, but your PAN is for {kind_name(k)}. Correct whichever is wrong.", ["entity_type", "pan"], ["pan"]))
        elif f["entity_type"]: out.append(check("entity", "Type of business", "pass", f"The fourth letter of the PAN ({pan[3]}) confirms {kind_name(k)}."))
    st, near = I.state_of(f["tax_id"]) if f["tax_id"] and not I.valid_tax_id("IN", f["tax_id"]) else None, I.pin_states(f["postcode"])
    if st and near:
        if st in near: out.append(check("state", "State and PIN code", "pass", f"The GSTIN starts with {f['tax_id'][:2]}, which is {st}. PIN {f['postcode']} is there too."))
        else: out.append(check("state", "State and PIN code", "vendor", f"The GSTIN is for {st}, but PIN {f['postcode']} is in {' or '.join(near)}.", f"Your GSTIN is for {st}, but your address is in {' or '.join(near)}. Give the GSTIN for the place you will supply from, or correct the address.", ["address", "city", "postcode", "tax_id"], ["tax"]))
    return out


def _name_check(id, title, f, shown, slot):
    how = same_name(f["legal_name"], shown)
    if how == "exact": return check(id, title, "pass", f"The {doc(slot)} shows {shown}.")
    if how == "near": return check(id, title, "info", f"The {doc(slot)} shows {shown}. Treated as a spelling difference.")
    extra = " The words match but the type of business does not, so these are legally different." if how == "kind" else ""
    return check(id, title, "vendor", f"The form says {f['legal_name']}, the {doc(slot)} says {shown}.{extra}", f"The name on your {doc(slot)} ({shown}) is not the legal name you entered ({f['legal_name']}). Send the document for the right business, or correct the name.", ["legal_name"], [slot])


def compare(f, ev):
    out = []
    if t := ev.get("tax"):
        lab = I.COUNTRIES[f["country"]][1]
        if not t["tax_id"]: out.append(check("tax_number", "Tax number on paper", "person", "No tax number could be read from the tax registration."))
        elif f["tax_id"] and canon(t["tax_id"]) != canon(f["tax_id"]):
            sure = " That one is valid and matches your PAN, so it is probably the right one." if home(f) and not I.valid_tax_id("IN", t["tax_id"]) and I.pan_in(t["tax_id"]) == squash(f["pan"]) else ""
            out.append(check("tax_number", "Tax number on paper", "vendor", f"The form says {f['tax_id']}, the tax registration says {t['tax_id']}.", f"You entered {lab} {f['tax_id']}, but your document shows {t['tax_id']}.{sure} Correct the form or send the right document.", ["tax_id"], ["tax"]))
        elif f["tax_id"]: out.append(check("tax_number", "Tax number on paper", "pass", "The tax registration shows the same number."))
        out.append(_name_check("tax_name", "Name on tax registration", f, t["legal_name"], "tax") if t["legal_name"] else check("tax_name", "Name on tax registration", "person", "No legal name could be read from the tax registration."))
        s = (t["status"] or "").lower()
        if any(w in s for w in ("cancel", "suspend", "inactive", "revoked")): out.append(check("tax_status", "Registration status", "reject", f"The tax registration is marked {t['status']}. They cannot charge tax legally until it is active."))
        elif s: out.append(check("tax_status", "Registration status", "pass", f"Marked {t['status']} on the document."))
        if home(f) and f["postcode"] and (pins := re.findall(r"\b\d{6}\b", t["address"] or "")):
            out.append(check("address", "Registered address", "pass", f"The tax registration shows PIN {f['postcode']} too.") if f["postcode"] in pins else check("address", "Registered address", "info", f"The tax registration shows PIN {pins[0]}, the form says {f['postcode']}. Often a branch or a recent move, so noted only."))
    if p := ev.get("pan"):
        if not p["pan"]: out.append(check("pan_number", "PAN on paper", "person", "No PAN could be read from the PAN document."))
        elif f["pan"] and canon(p["pan"]) != canon(f["pan"]): out.append(check("pan_number", "PAN on paper", "vendor", f"The form says {f['pan']}, the document says {p['pan']}.", f"You entered PAN {f['pan']}, but your document shows {p['pan']}. Correct the form or send the right document.", ["pan"], ["pan"]))
        elif f["pan"]: out.append(check("pan_number", "PAN on paper", "pass", "The PAN document shows the same number."))
        if p["legal_name"]: out.append(_name_check("pan_name", "Name on PAN", f, p["legal_name"], "pan"))
    if m := ev.get("msme"):
        if canon(m["udyam"]) != canon(f["udyam"]): out.append(check("msme", "MSME status", "vendor", f"The form says {f['udyam']}, the certificate says {m['udyam'] or 'nothing readable'}.", "Your Udyam number does not match your certificate. Correct whichever is wrong.", ["udyam"], ["msme"]))
        elif (m["enterprise_type"] or "").lower() in ("micro", "small"): out.append(check("msme", "MSME status", "pass", f"A {m['enterprise_type'].lower()} enterprise.", condition=f"Pay within 45 days with written terms, or 15 days without. The law requires it for a {m['enterprise_type'].lower()} enterprise."))
        else: out.append(check("msme", "MSME status", "info", f"Enterprise type is {m['enterprise_type'] or 'not readable'}. The 45 day rule covers micro and small enterprises only."))
    for t, v in ev.items():  # every other paper must at least be about this vendor
        if t in CORE: continue
        if not v["legal_name"]: out.append(check("paper_name", Doc(t), "person", f"No business name could be read from the {doc(t)}. Check by eye that it belongs to this vendor."))
        elif matches(v["legal_name"], f["legal_name"]) or (f["trade_name"] and matches(v["legal_name"], f["trade_name"])): out.append(check("paper_name", Doc(t), "pass", f"Issued to {v['legal_name']}."))
        else: out.append(check("paper_name", Doc(t), "info" if t == "quality" else "vendor", f"It is for {v['legal_name']}, not {f['legal_name']}.", f"Your {doc(t)} is for {v['legal_name']}. Send the one for {f['legal_name']}.", docs=[t]))
    return out + check_dates(ev) or [check("compare", "Form against documents", "info", "Nothing to compare yet. The documents are missing or wrong.")]


EDITORS = ("photo", "gimp", "canva", "illustrator", "inkscape", "coreldraw", "ilovepdf", "smallpdf", "sejda", "pdfescape")


def check_history(docs):
    """A hint, never a verdict: honest people edit files too, and a careful forger leaves no trace."""
    hits = [(doc(s), d["made_with"]) for s, d in docs.items() if any(e in (d.get("made_with") or "").lower() for e in EDITORS)]
    return [check("history", "File history", "info", "Last saved by editing software: " + listed(f"{t} ({m})" for t, m in hits) + ". A hint, not proof. The outside checks decide.")] if hits else []


def check_bank(f, ev):
    out, b = [], ev.get("bank")
    if b:
        for k in ("account_number", "bank_code"):
            lab = label(k, f)
            if not b[k]: out.append(check("bank_" + k, lab, "person", f"No {lab} could be read from the proof of account."))
            elif f[k] and canon(b[k]) != canon(f[k]): out.append(check("bank_" + k, lab, "vendor", f"The form says {f[k]}, the proof of account says {b[k]}.", f"The {lab} you entered ({f[k]}) is not the one on your bank document ({b[k]}). Correct whichever is wrong.", [k], ["bank"]))
        if not out: out.append(check("bank_numbers", "Account details", "pass", "The account number and bank code match the proof of account."))
        if b["account_holder"] and f["account_holder"] and not matches(b["account_holder"], f["account_holder"]) and not (owns_account(b["account_holder"], f) and owns_account(f["account_holder"], f)):
            out.append(check("bank_holder", "Account holder on paper", "vendor", f"The form says {f['account_holder']}, the proof of account says {b['account_holder']}.", f"You entered {f['account_holder']} as the account holder, but your bank document shows {b['account_holder']}. Correct whichever is wrong.", ["account_holder", "payee", "payee_reason"], ["bank"]))
    else: out.append(check("bank_numbers", "Account details", "info", "Cannot be confirmed until a valid proof of account arrives."))
    holder = (b or {}).get("account_holder") or f["account_holder"]
    if holder and owns_account(holder, f):
        why = f" The business trades as {f['trade_name']}, but a sole proprietor and the business are the same person in law, so this is normal." if f["entity_type"] == "proprietor" and f["trade_name"] and matches(holder, f["legal_name"]) and same_name(holder, f["trade_name"]) == "no" else ""
        out.append(check("holder", "Account belongs to the vendor", "pass", f"The account is in the name of {holder}.{why}"))
    elif holder and f["payee"] in ("finance", "group") and (l := ev.get("payee_letter")):
        if not l["payee"] or not matches(l["payee"], holder): out.append(check("payee_letter", "Letter about who we pay", "vendor", f"The letter names {l['payee'] or 'nobody readable'}, but the account belongs to {holder}.", f"Your letter asks us to pay {l['payee'] or 'a company we could not read'}, but the account is in the name of {holder}. They must be the same.", ["account_holder"], ["payee_letter", "bank"]))
        else: out.append(check("third_party", "Money goes to another company", "person", f"{f['legal_name']} asks us to pay {holder}: {PAYEE[f['payee']][0].lower() + PAYEE[f['payee']][1:]}. The letter, the form and the account all agree, so this looks honest. One call to {f['legal_name']} settles it, because a letter like this is also the easiest thing to fake.", condition=f"Pay {holder}, not {f['legal_name']}."))
    elif holder:
        said = f" Their reason: {f['payee_reason']}" if f["payee_reason"] else ""
        close = same_name(holder, f["legal_name"]) == "kind"
        out.append(check("holder", "Account belongs to the vendor", "person", f"The account is in the name of {holder}, but the vendor is {f['legal_name']} ({kind_name(f['entity_type'])}). " + ("Close, but not the same legal entity." if close else "A business like this should be paid into its own account.") + said))
    if f["bank_country"] != f["country"]:
        out.append(check("bank_country", "Country of the bank", "person", f"The vendor is in {I.COUNTRIES[f['country']][0]}, but the account is in {I.BANK_COUNTRIES[f['bank_country']]}. Their reason: {f['bank_country_reason'] or 'none given'}. It can be honest, and it is also how money is moved out of reach."))
    if f.get("_old") and canon(f["_old"]["account_number"]) == canon(f["account_number"]): out.append(check("same_account", "New account", "vendor", "This is the account we already have.", "This is the account we already pay. Give the new account number.", ["account_number", "bank_code"], ["bank"]))
    return out


# =====================================================================  CREDIBILITY
def check_known(f, vendors, staff, earlier, kind="new", self_id=None):
    out, num = [], canon(f["account_number"])
    phone = re.sub(r"\D", "", f["phone"])[-10:]
    for v in vendors:
        if v["vendor_id"] == self_id: continue
        same_tax, same_pan = f["tax_id"] and canon(v["tax_id"]) == canon(f["tax_id"]), f["pan"] and v["pan"] and canon(v["pan"]) == canon(f["pan"])
        same_acct = num and canon(v["account_number"]) == num and canon(v["bank_code"]) == canon(f["bank_code"])
        same_phone = len(phone) == 10 and re.sub(r"\D", "", v["phone"])[-10:] == phone
        if v["status"] == "blocked":
            links = [n for n, hit in (("tax number", same_tax), ("PAN", same_pan), ("bank account", same_acct)) if hit]
            if links: out.append(check("blocked", "Link to a blocked vendor", "reject", f"Uses the same {listed(links)} as {v['legal_name']} ({v['vendor_id']}). {v['note']}.", links=links))
            elif same_phone: out.append(check("blocked_phone", "Link to a blocked vendor", "person", f"Uses the same phone number as {v['legal_name']} ({v['vendor_id']}), which is blocked."))
        elif kind == "bank_change" and same_acct: out.append(check("shared_account", "Account used by another vendor", "person", f"This account already belongs to {v['legal_name']} ({v['vendor_id']}), a different business."))
        elif same_tax:
            change = "" if same_acct else " It also asks for a different bank account from the one on record. Use Change bank account on the existing record, which calls the number on file first."
            out.append(check("existing", "Already a vendor", "person", f"{v['legal_name']} is already onboarded as {v['vendor_id']}. Do not create a second record.{change}", vendor=v["vendor_id"]))
        elif same_acct and not same_pan and not third_party(f): out.append(check("shared_account", "Account used by another vendor", "person", f"This bank account already belongs to {v['legal_name']} ({v['vendor_id']}), a different business."))
        elif same_pan: out.append(check("same_group", "Second registration", "info", f"Same PAN as {v['vendor_id']}. Looks like the same business registered in another state."))
    for r in earlier:
        if f["tax_id"] and canon(r["tax_id"]) == canon(f["tax_id"]): out.append(check("retry", "Tried before", "person", f"This tax number was rejected earlier: {r['reason']}.")); break
    if not any(c["status"] in ("reject", "person") for c in out): out.insert(0, check("known", "Known vendors", "pass", f"No shared tax number, PAN or bank account among {len(vendors)} known vendors, including blocked ones."))
    return out + check_staff(f, staff, num, phone)


def check_staff(f, staff, num, phone):
    """Family links are fine when declared. What matters is whether the declaration agrees with our own records."""
    hit = next(((s, w) for s in staff for w, same in (("bank account", num and canon(s["account_number"]) == num), ("phone number", len(phone) == 10 and re.sub(r"\D", "", s["phone"])[-10:] == phone)) if same), None)
    if f["staff_link"] == "yes":
        s = next((s for s in staff if matches(f["staff_name"], s["name"])), None)
        who = f"{f['staff_name']} ({s['role']})" if s else f["staff_name"]
        if hit and not matches(hit[0]["name"], f["staff_name"]): return [check("staff", "Link to our staff", "person", f"They declared {f['staff_name']}, but the {hit[1]} belongs to {hit[0]['name']} ({hit[0]['role']}), whom they did not mention.")]
        return [check("staff", "Link to our staff", "info", f"Declared: {who} is their {f['staff_relation'].lower() or 'relative'}. This does not count against them. The papers decide." + ("" if s else " Nobody by that name is on our staff list, so check the spelling."), condition=f"Keep {f['staff_name']} out of orders, approvals and payments for this vendor.")]
    if hit: return [check("staff", "Link to our staff", "person", f"They said no owner or relative works for us. Our records show the same {hit[1]} for {hit[0]['name']} ({hit[0]['role']}). The link would have been fine. The false answer is the problem.")]
    return [check("staff", "Link to our staff", "pass", f"They declared no link, and none of our {len(staff)} staff records shows one.")]


def check_outside(f, x):
    t, b, w, out = x["tax"], x["bank"], x["watch"], []
    say = lambda s, d: f"{d} Source: {s['source']}."
    if t["state"] == "found":
        if any(q in (t.get("status") or "").lower() for q in ("cancel", "suspend", "inactive")): out.append(check("register_status", "Tax register", "reject", say(t, f"The register says this number is {t['status']}, whatever the document shows.")))
        elif not t.get("legal_name"): out.append(check("register_name", "Tax register", "info" if not home(f) else "person", say(t, "The number is registered and active, but the register does not share the name.")))
        elif matches(t["legal_name"], f["legal_name"]): out.append(check("register_name", "Tax register", "pass", say(t, f"Registered to {t['legal_name']}, {(t.get('status') or 'status not given').lower()}.")))
        else: out.append(check("register_name", "Tax register", "person", say(t, f"The register lists this number as {t['legal_name']}, not {f['legal_name']}.")))
    elif t["state"] == "missing": out.append(check("register_missing", "Tax register", "person", say(t, "The register has no such number. The document may be fake, or the registration may be too new to show.")))
    if b["state"] == "valid":
        if not b["name"]: out.append(check("bank_real_name", "Name at the bank", "person", say(b, "The account exists, but the bank did not return a name. Confirm by phone.")))
        elif owns_account(b["name"], f): out.append(check("bank_real_name", "Name at the bank", "pass", say(b, f"The bank has this account under {b['name']}.")))
        elif third_party(f) and matches(b["name"], f["account_holder"]): out.append(check("bank_real_name", "Name at the bank", "pass", say(b, f"The bank has this account under {b['name']}, the company they asked us to pay.")))
        else: out.append(check("bank_real_name", "Name at the bank", "person", say(b, f"The bank has this account under {b['name']}, not {f['account_holder']}." + (" Yet the papers claim it is theirs. This is what a stolen identity looks like: genuine company papers, someone else's account." if owns_account(f["account_holder"], f) else ""))))
    elif b["state"] == "invalid": out.append(check("bank_invalid", "Name at the bank", "vendor", say(b, f"The bank has no account {f['account_number']} at {f['bank_code']}."), f"Your bank does not recognise account {f['account_number']} with code {f['bank_code']}. Check both and send a fresh cancelled cheque or bank letter.", ["account_number", "bank_code"], ["bank"]))
    elif b["state"] == "bad_ifsc": out.append(check("bank_invalid", "Name at the bank", "vendor", say(b, f"The IFSC {f['bank_code']} does not exist."), f"The IFSC {f['bank_code']} does not exist. Correct it.", ["bank_code"], ["bank"]))
    elif b["state"] == "blocked": out.append(check("bank_real_name", "Name at the bank", "person", say(b, f"The bank will not accept payments to this account ({b['why'].replace('_', ' ').lower()}).")))
    if w["state"] == "hit": h = w["hits"][0]; out.append(check("sanctions", "Sanctions lists", "person", say(w, f"{h['name']} matches {h['listed']} on a sanctions list ({h['source']}).{' The entry: ' + h['about'] + '.' if h['about'] else ''} Many honest people share a name with someone listed, so a person compares the details.")))
    elif w["state"] == "clear": out.append(check("sanctions", "Sanctions lists", "pass", say(w, f"No match for {listed(w['names'])}.")))
    silent = [(n, s["why"]) for n, s in (("tax register", t), ("bank", b), ("sanctions list", w)) if s["state"] in ("down", "off")]
    if silent: out.append(check("outside_down", "No answer", "person", f"No answer from the {listed('the ' + n if i else n for i, (n, _) in enumerate(silent))}: {silent[0][1]}. No answer is not a yes, so nobody is approved on it. Try again, or check by hand."))
    return out


# =====================================================================  DECISION
# When several checks fail, the most serious one leads. The rest are still listed.
WORRIES = {  # id: (headline, who settles it, what they do)
    "no_identity": ("No usable tax identity", "Vendor", "They can apply again with a valid GSTIN or PAN."),
    "blocked": ("Linked to a blocked vendor", "Compliance", "Do not onboard. Compliance keeps the record."),
    "tax_status": ("Tax registration is not active", "Vendor", "They can apply again once the registration is active."),
    "register_status": ("Not active on the tax register", "Vendor", "They can apply again once the registration is active."),
    "sanctions": ("Possible sanctions match", "Compliance", "Compare the birth date and address with the list entry. If you cannot tell, ask the owner for a photo ID. Pay nothing until it is cleared."),
    "existing": ("Already onboarded", "Procurement", "Update the existing record instead."),
    "retry": ("Rejected before", "Compliance", "Compare with the earlier submission."),
    "shared_account": ("Bank account belongs to another vendor", "Compliance", "Find out how the two businesses are connected."),
    "blocked_phone": ("Shares a phone with a blocked vendor", "Compliance", "Find out how the two businesses are connected."),
    "staff": ("Undeclared link to our staff", "Compliance", "Ask the employee and the vendor separately. If it is honest, record it and carry on."),
    "holder": ("Bank account is in someone else's name", "Compliance", "Ask for the business's own account, or for proof of why this one is right."),
    "bank_real_name": ("The bank has a different name on this account", "Compliance", "Do not pay this account. Reach the company on a number you find yourself, not one from the form."),
    "register_name": ("The tax register has a different name", "Compliance", "Reach the company on a number you find yourself and ask if they applied."),
    "register_missing": ("Not found on the tax register", "Compliance", "Look the number up on the register by hand."),
    "bank_country": ("Bank account is in another country", "Compliance", "Decide whether their reason makes sense. Ask for proof if it does not."),
    "third_party": ("Payment goes to another company", "Procurement", "Call the vendor on a number you find yourself and confirm the arrangement."),
    "traceable": ("A value could not be confirmed on the page", "Procurement", "Open the document and compare by eye."),
    "identity": ("GSTIN and PAN are two different businesses",), "wrong_document": ("Wrong document uploaded",), "missing_document": ("A document is missing",), "unreadable": ("A document cannot be read",),
    "expired": ("A document has expired",), "complete": ("Form is incomplete",), "format": ("A number has the wrong format",), "entity": ("Type of business does not match the PAN",), "tax_number": ("Tax number does not match the document",),
    "pan_number": ("PAN does not match the document",), "tax_name": ("Name does not match the tax registration",), "pan_name": ("Name does not match the PAN",), "bank_account_number": ("Account number does not match",),
    "bank_bank_code": ("Bank code does not match",), "bank_holder": ("Account holder does not match",), "payee_letter": ("Letter names a different company",), "bank_invalid": ("The bank does not recognise this account",),
    "same_account": ("Account has not changed",), "state": ("GSTIN and address are in different states",), "msme": ("MSME details do not match",), "paper_name": ("A document belongs to someone else",),
    "rounds": ("Too many attempts", "Procurement", ""), "outside_down": ("Outside checks did not answer", "Procurement", "Press Run the checks again. If it still fails, look them up by hand."),
    "no_gstin": ("Vendor has no GSTIN", "Procurement", "Confirm they do not need one, then approve."), "security": ("Will handle personal data with no security policy", "Procurement", "Agree what they must put in place, then approve."),
    "bank_change": ("New bank account needs a call", "Procurement", ""), "signoff": ("Needs a person's sign-off", "Procurement", ""),
}
PRIORITY = list(WORRIES)


def decide(f, checks, round_no, policy, kind="new", allowance=0):
    rank = lambda c: PRIORITY.index(c["id"]) if c["id"] in PRIORITY else 99
    pick = lambda s: sorted((c for c in checks if c["status"] == s), key=rank)
    clean = not pick("vendor") and not pick("reject"); actions = {}
    if kind == "bank_change" and clean:
        actions["bank_change"] = f"Call {f['legal_name']} on {f['_old']['phone']}, the number we had before this request. Not one from the request."
        checks.append(check("bank_change", "Call before changing", "person", f"The papers agree, and the bank has the right name. A changed account still always gets a call to {f['_old']['phone']}, the number on file, because a hacked mailbox can send perfect papers."))
    if kind == "new" and clean:
        if f["handles_data"] == "yes" and f["security"] == "none": checks.append(check("security", "Data protection", "person", "They will handle personal data and have no security policy yet."))
        if not home(f): actions["signoff"] = "Confirm the company on its own country's register, then approve."; checks.append(check("signoff", "Vendor outside India", "person", "Everything we can check agrees. The bank account cannot be confirmed from here the way an Indian one can, so a person signs off."))
    if pick("vendor") and round_no >= policy["max_rounds"] + allowance:
        actions["rounds"] = f"Call {f['contact_name'] or 'the vendor'} on {f['phone'] or 'the number given'}, then ask again if needed."
        checks.append(check("rounds", "Attempts", "person", f"Still not right after {round_no} attempts. A call will be quicker than another email."))
    rejects, persons, asks = pick("reject"), pick("person"), pick("vendor")
    status = "rejected" if rejects else "pending" if persons or asks else "approved"
    lead = (rejects or persons or asks or [None])[0]
    waiting = None if status != "pending" else "us" if persons else "vendor"
    conditions = [c["facts"]["condition"] for c in checks if c["facts"].get("condition")]
    if status == "approved": headline, reason, owner, action = "Every check passed", f"The form, the documents, the bank and the tax register all describe one business: {f['legal_name']}." if f["tax_id"] else f"Everything describes one business: {f['legal_name']}.", "Procurement", "Added to the vendor list. Payments can start."
    else:
        w = WORRIES.get(lead["id"], (lead["title"],)); headline, reason = w[0], lead["detail"]
        owner, action = ("Vendor", "Wait for the vendor. Their link asks for only the items listed.") if waiting == "vendor" else (w[1] if len(w) > 1 else "Procurement", actions.get(lead["id"]) or (w[2] if len(w) > 2 else "Review the evidence."))
        if lead["id"] == "no_identity" and not home(f): action = "They can apply again with a valid tax number."
    out = {"status": status, "headline": headline, "reason": reason, "owner": owner, "action": action, "waiting_on": waiting, "lead": lead["id"] if lead else None, "conditions": conditions if status != "rejected" else [],
           "other_issues": [c["title"] + ": " + c["detail"] for c in rejects + persons + asks if c is not lead], "held_back": [ask_of(c) for c in asks] if persons else [], "asks": [ask_of(c) for c in asks] if waiting == "vendor" else []}
    return out | write_messages(f, out, lead, policy, kind)


def ask_of(c): return {"text": c["ask"], "fields": c["fields"], "docs": c["docs"]}


def write_messages(f, d, lead, policy, kind="new"):
    """Built from the same checks as the decision, so the two can never disagree. message goes to whoever acts next.
    vendor_note is the neutral line the vendor gets when the real reason must stay internal, so nobody is left in silence."""
    hi, sign = f"Hello {f['contact_name'].split()[0] if f['contact_name'] else ''}".strip() + ",", f"\n\nVendor onboarding\n{policy['buyer_name']}"
    mail = lambda subject, body: {"to": f["email"], "subject": subject, "body": f"{hi}\n\n{body}{sign}"}
    what, us = "bank account change" if kind == "bank_change" else "registration", policy["buyer_name"]
    if d["status"] == "approved": return {"message": mail(f"You are set up as a vendor: {f['legal_name']}", f"Your registration with {us} is complete, and you can now receive purchase orders. Payments will go to the account ending {f['account_number'][-4:]}.\n\nIf your bank details ever change, we will call you on {f['phone']} before paying to a new account."), "vendor_note": None}
    if d["waiting_on"] == "vendor":
        n = len(d["asks"]); items = "\n".join(f"{i}. {a['text']}" for i, a in enumerate(d["asks"], 1)); many = "one thing" if n == 1 else f"{n} things"
        return {"message": mail(f"{many[0].upper() + many[1:]} needed to finish your {what}", f"Thank you for sending your {what} for {f['legal_name'] or 'your business'}. We need {many} before we can finish:\n\n{items}\n\nUse this link. It asks only for what is listed, and keeps everything else you sent:\n[link]\n\nOnce we have it, we check it straight away."), "vendor_note": None}
    if d["status"] == "rejected" and lead["id"] in ("tax_status", "register_status"): return {"message": mail("Your vendor registration", "We cannot complete your registration at the moment, because your tax registration is not showing as active. Once it is active again, please apply with the updated document and we will review it."), "vendor_note": None}
    if d["status"] == "rejected" and lead["id"] == "no_identity":
        need = "a valid GSTIN or PAN, and a clear copy of the document that shows it" if home(f) else f"a valid {I.COUNTRIES[f['country']][1]}, and a clear copy of the document that shows it"
        return {"message": mail("Your vendor registration", f"We could not start your registration, because none of the tax numbers or documents we received could be read as valid.\n\nPlease apply again with {need}. With either one we can keep your application open while you correct the rest."), "vendor_note": None}
    if d["status"] == "rejected": return {"message": {"to": "Compliance (internal, do not forward to the vendor)", "subject": f"Registration stopped: {f['legal_name']}", "body": f"The {what} from {f['legal_name']} was rejected.\n\n{lead['detail']}\n\nIf you reply to the vendor, say only that the application was not successful. Naming the match would show them what to change next time."},
                                          "vendor_note": mail("Your vendor registration", f"Thank you for applying to supply {us}. We are not able to complete your registration.\n\nIf you think this is a mistake, reply to this message and a person will look at it.")}
    return {"message": {"to": f"{d['owner']} (internal, do not forward to the vendor)", "subject": f"Review needed: {f['legal_name']}", "body": f"The {what} from {f['legal_name']} is waiting for you.\n\n{lead['detail']}\n\nNext step: {d['action']}\n\nThe vendor has not been told the reason."},
            "vendor_note": mail(f"Your {what} is under review", f"Thank you for sending your {what} for {f['legal_name']}. A member of our team is reviewing it, as part of our standard checks. You do not need to send anything now. If we need something, we will contact you.\n\n" + ("Until then, payments continue to the account we already have." if kind == "bank_change" else "Until the review is finished, please do not start work or ship goods."))}


# =====================================================================  the claim against evidence table
def matrix(f, ev, x=None, kind="new"):
    """One row per claim. Each cell is what that source says and whether it agrees."""
    rows, t, p, b = [], ev.get("tax") or {}, ev.get("pan") or {}, ev.get("bank") or {}
    g, k = (x or {}).get("tax") or {}, (x or {}).get("bank") or {}
    def row(title, claim, cells, how=lambda a, b: canon(a) == canon(b)):
        rows.append({"label": title, "claim": claim or "", "cells": {c: {"value": v, "ok": bool(how(v, claim))} for c, v in cells.items() if v}})
    name = lambda a, b: same_name(a, b) in ("exact", "near")
    if kind == "new":
        row("Legal name", f["legal_name"], {"tax": t.get("legal_name"), "pan": p.get("legal_name"), "outside": g.get("legal_name")}, name)
        if f["no_tax_id"] != "yes": row(label("tax_id", f), f["tax_id"], {"tax": t.get("tax_id"), "outside": {"found": f["tax_id"], "missing": "Not found"}.get(g.get("state"))})
        if home(f): row("PAN", f["pan"], {"tax": I.pan_in(t["tax_id"]) if len(squash(t.get("tax_id"))) == 15 else None, "pan": p.get("pan")})
    row("Account holder", f["account_holder"], {"bank": b.get("account_holder"), "outside": k.get("name")}, lambda a, c: matches(a, c) or owns_account(a, f) and owns_account(c, f))
    row(label("account_number", f), f["account_number"], {"bank": b.get("account_number"), "outside": {"valid": f["account_number"], "invalid": "Not found"}.get(k.get("state"))})
    row(label("bank_code", f), f["bank_code"], {"bank": b.get("bank_code")})
    return rows
