"""Every check, and the decision. Pure functions: same submission in, same answer out. No model calls.

A check returns one of:
  pass    agrees
  info    worth knowing, does not change the status
  vendor  the vendor can fix this, so ask them            -> pending
  person  someone on our side must look, vendor not told  -> pending
  reject  cannot be onboarded                             -> rejected

"vendor" covers corrections. "person" covers anything that may indicate fraud, and the vendor is told only that the
application is under review.

Who someone is related to never counts against them. Only the evidence does: a declared family link is recorded and
the vendor carries on. A link our records show but the vendor denied is a false statement, and that does count.
"""
import re
from datetime import date, timedelta
from . import abroad, banks, identity as I
from .names import difference, is_vendor, matches, nearly_owns, owns_account, same_name, was
from .questions import DOCS, PAYEE, documents, fields, home, label, third_party
from .util import account, canon, parse_date, squash

FREE_MAIL = {"gmail.com", "yahoo.com", "yahoo.co.in", "outlook.com", "hotmail.com", "rediffmail.com", "icloud.com", "proton.me"}
CORE = ("tax", "pan", "bank", "msme")


def check(id, title, status, detail, ask=None, fields=(), docs=(), **facts):
    """ask, fields and docs describe exactly what the vendor will be shown and allowed to change."""
    return {"id": id, "title": title, "status": status, "detail": detail, "ask": ask, "fields": list(fields), "docs": list(docs), "facts": facts}


def kind_name(k): return I.ENTITY[k].lower().replace("llp", "LLP") if k in I.ENTITY and k != "other" else "another type of business"
def doc(k): return DOCS[k][0]
def Doc(k): return doc(k)[0].upper() + doc(k)[1:]
def low(x): return x if x[1:2].isupper() else x[0].lower() + x[1:]  # "account number" inside a sentence, but still "IFSC"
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
    if f["phone"] and (e := phone_problem(f)): p["phone"] = e
    letters = lambda k: len(re.findall(r"[^\W\d_]", f[k]))
    if f["legal_name"] and not I.has_latin(f["legal_name"]): p["legal_name"] = "Enter the name in English letters, as printed on your " + ("PAN." if home(f) else "registration certificate.")
    for k in ("city", "contact_name", "sign_name", "sign_role", "owners", "staff_name", "bank_other", "bank_branch", "trade_name", "entity_other", "supply_other"):
        if f[k] and letters(k) < 2: p[k] = f"Enter a valid {label(k, f)[0].lower() + label(k, f)[1:]}." if k != "owners" else "Enter the full name of each owner."
    if f["udyam"] and not re.fullmatch(r"UDYAM-[A-Z]{2}-\d{2}-\d{7}", f["udyam"]): p["udyam"] = f"{f['udyam']} is not a valid Udyam number. It should look like UDYAM-MH-26-0012345."
    if f["bank_code"]:
        if f["bank_country"] == "IN" and not I.valid_ifsc(f["bank_code"]): p["bank_code"] = f"{f['bank_code']} is not a valid IFSC. It has 11 characters and the fifth is always zero."
        elif f["bank_country"] == "IN" and (e := bank_problem(f)): p["bank_code"] = e
        if f["bank_country"] != "IN":
            if not I.valid_swift(f["bank_code"]): p["bank_code"] = f"{f['bank_code']} is not a valid SWIFT code. It has 8 or 11 characters."
            elif squash(f["bank_code"])[4:6] != f["bank_country"]: p["bank_code"] = f"This SWIFT code belongs to a bank in {I.BANK_COUNTRIES.get(squash(f['bank_code'])[4:6], 'another country')}, not {I.BANK_COUNTRIES[f['bank_country']]}."
    if f["account_number"]:
        if f["bank_country"] == "IN" and not re.fullmatch(r"\d{8,18}", squash(f["account_number"])): p["account_number"] = "An Indian account number has 8 to 18 digits."
        elif len(set(squash(f["account_number"]))) < 2: p["account_number"] = "Enter the account number printed on your cheque or statement."
        elif f["bank_country"] != "IN" and (e := abroad.account_problem(f["bank_country"], I.BANK_COUNTRIES[f["bank_country"]], f["account_number"])): p["account_number"] = e
    if f.get("bank_local") and f["bank_country"] != "IN" and (e := abroad.local_problem(f["bank_country"], f["bank_local"])): p["bank_local"] = e
    return p


def phone_problem(f):
    """The number has to be real enough to ring: bank changes are confirmed on it."""
    d = re.sub(r"\D", "", f["phone"]); full = "Enter the full phone number, with area or country code."
    if len(set(d)) < 3: return "This does not look like a real phone number. " + full
    if home(f) and (f["phone"].startswith("+91") or not f["phone"].startswith("+")):
        n = d[2:] if f["phone"].startswith("+91") or len(d) == 12 and d[:2] == "91" else d.lstrip("0")
        return None if len(n) == 10 and n[0] != "0" else "An Indian phone number has 10 digits, with the area code for a landline."
    return None if 8 <= len(d) <= 15 else full


def bank_problem(f):
    """Does this IFSC belong to the bank the vendor chose?"""
    c = squash(f["bank_code"])[:4]; real, chosen = banks.bank_of(c), banks.LISTED.get(f["bank_name"])
    if c in banks.MERGED: old, new = banks.MERGED[c]; return f"{old} is now part of {new} and its old codes no longer work. Enter the new IFSC from your {new} cheque book or passbook."
    if chosen and c != f["bank_name"]: return f"This IFSC belongs to {real or 'a different bank'}, but you selected {chosen}. The IFSC of any {chosen} branch starts with {f['bank_name']}."


def check_form(f, kind="new"):
    need = [k for k, n in fields(f, kind).items() if n == "must"]
    gone = [k for k in need if not f[k] and k != "payee"]  # a missing explanation of the payee is judged with the bank account
    bad, out = format_problems(f), []
    names = [label(k, f) if not k.startswith("d_") else "the declarations" for k in gone]; names = list(dict.fromkeys(names))
    out.append(check("complete", "Required information", "vendor", f"Missing: {listed(names)}.", " ".join(filter(None, [f"Fill in: {listed(fill)}." if (fill := [n for n in names if n != "the declarations"]) else "", "Read and accept the declarations." if "the declarations" in names else ""])), gone) if gone else check("complete", "Required information", "pass", f"All {len(need)} required answers received."))
    pan_ok, gst_ok = home(f) and I.valid_pan(f["pan"]), home(f) and f["tax_id"] and "tax_id" not in bad
    for k, e in bad.items():
        if k == "tax_id" and pan_ok: e += " " + I.gstin_slip(f["tax_id"], f["pan"]) + ""
        if k == "pan" and gst_ok: e += f" The GSTIN is valid and contains PAN {I.pan_in(f['tax_id'])}."
        out.append(check("format", f"Format of {label(k, f)}", "vendor", e, e, (["country"] if k == "tax_id" and not home(f) else ["bank_name"] if k == "bank_code" and bank_problem(f) else []) + [k], ["bank"] if k == "bank_code" and squash(f[k])[:4] in banks.MERGED and f["bank_country"] == "IN" else [], field=k))
    if not bad: out.append(check("format", "Number formats", "pass", f"All numbers follow the {I.COUNTRIES[f['country']][0]} format" + (", and the GSTIN check character is valid." if gst_ok else ".")))
    if f["email"].split("@")[-1].lower() in FREE_MAIL and f["entity_type"] == "company": out.append(check("mail", "Email address", "info", "The company uses a free email provider. Noted for information."))
    return out


def file_documents(f, docs, kind="new"):
    """Files are sorted by what they are, not by the slot they were dropped in. Returns (evidence by type, {type: slot}, checks)."""
    wanted = documents(f, kind); need, out, by = [k for k, (n, _) in wanted.items() if n == "must"], [], {}
    what = lambda d: "incorporation" if d["values"]["doc_type"] == "licence" and "licence" not in wanted and "incorporation" in wanted else d["values"]["doc_type"]
    for slot, d in docs.items():
        if slot == "support":  # theirs to add, never ours to judge
            out.append(check("support", "Supporting document", "info", "It could not be opened." if d.get("error") else "Attached by the vendor. Kept for the reviewer, and not used for the decision.")); continue
        if d.get("error"): out.append(check("unreadable", Doc(slot), "vendor", d["error"], f"Upload your {doc(slot)} again, without a password." if "password" in d["error"] else f"Upload a clearer copy of your {doc(slot)}.", docs=[slot])); continue
        t = what(d)
        if slot != "extra" and t in wanted and (t not in by or slot == t): by[t] = slot
    unread = {s for s, d in docs.items() if d.get("error")}
    moved = [t for t, s in by.items() if s != t and not (t in docs and not docs[t].get("error") and what(docs[t]) == t)]
    for t in need:
        if t in by or t in unread: continue
        if t in docs:
            k = docs[t]["values"]["doc_type"]; seen = f"your {doc(k)}" if k in DOCS and k != "extra" else "a different document"
            out.append(check("wrong_document", Doc(t), "vendor", f"The file uploaded as {doc(t)} is {'a ' + doc(k) if k in DOCS and k != 'extra' else 'something else'}.", f"Upload your {doc(t)}: {DOCS[t][1][0].lower() + DOCS[t][1][1:] if t != 'pan' else 'PAN card copy'}. The file we received for this was {seen}.", docs=[t]))
        else: out.append(check("missing_document", Doc(t), "vendor", f"The {doc(t)} has not been provided.", f"Upload your {doc(t)}. {wanted[t][1]}", docs=[t]))
    if moved: out.append(check("refiled", "Documents re-filed", "info", f"The {listed(doc(t) for t in moved)} uploaded under a different heading and re-filed automatically."))
    if not any(c["status"] == "vendor" for c in out): out.insert(0, check("documents", "Required documents", "pass", f"All {len(need)} required documents received and recognised."))
    keys = {"tax": ["tax_id", "legal_name"], "pan": ["pan", "legal_name"], "bank": ["account_holder", "account_number", "bank_code"], "msme": ["udyam"], "payee_letter": ["legal_name", "payee"]}
    ghosts = [(t, k) for t, s in by.items() for k in keys.get(t, []) if docs[s]["values"][k] and k not in docs[s]["boxes"]]
    if ghosts: out.append(check("traceable", "Values found on the page", "person", "Some extracted values could not be located on the " + listed(dict.fromkeys(doc(t) for t, _ in ghosts)) + ". Manual comparison required."))
    return {t: docs[s]["values"] for t, s in by.items()}, by, out


def check_dates(ev, today=None):
    today, out = today or date.today(), []
    for t, v in ev.items():
        until = parse_date(v.get("valid_until"))
        if not until: continue
        day = f"{date.fromisoformat(until).day} {date.fromisoformat(until):%B %Y}"
        if until < today.isoformat(): out.append(check("expired", Doc(t), "vendor", f"The {doc(t)} expired on {day}.", f"Your {doc(t)} expired on {day}. Upload the current one.", docs=[t]))
        elif until < (today + timedelta(days=30)).isoformat(): out.append(check("expiring", Doc(t), "info", f"Valid, expiring on {day}. Request the renewal before that date."))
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
        return [check("no_identity", "Valid tax identity", "reject", f"Neither the {what} is valid, and no document shows a valid one. The business cannot be verified." if home(f) else f"The {what} is not valid, and no document shows a valid one. The business cannot be verified.")]
    if not home(f): return [check("identity", "Tax identity", "info", f"Tax number format verified for {I.COUNTRIES[f['country']][0]}. Vendors outside India require manual sign-off.")]
    out, pan = [], f["pan"] if I.valid_pan(f["pan"]) else None
    if f["no_tax_id"] == "yes": out.append(check("no_gstin", "No GSTIN", "info", f"{f['legal_name'] or 'The vendor'} has declared that it is not registered for GST. The PAN is confirmed in place of the GSTIN.", **({"condition": "Invoices from this vendor must not charge GST."} if ev.get("declaration") else {})))
    elif not f["tax_id"] or I.valid_tax_id("IN", f["tax_id"]): out.append(check("identity", "PAN inside the GSTIN", "info", "Pending a valid GSTIN."))
    elif pan:
        inside = I.pan_in(f["tax_id"])
        if inside == squash(pan): out.append(check("identity", "PAN inside the GSTIN", "pass", f"The GSTIN contains PAN {inside}, which matches the PAN provided."))
        else:
            k1, k2 = (kind_name(I.PAN_KIND.get(p[3], "other")) for p in (inside, squash(pan)))
            out.append(check("identity", "PAN inside the GSTIN", "vendor", f"The GSTIN belongs to PAN {inside} ({k1}), but the PAN given is {pan} ({k2}). Both numbers are valid but belong to different businesses.",
                             f"Your GSTIN and PAN belong to two different businesses. The GSTIN contains PAN {inside}, and you entered PAN {pan}. Provide the GSTIN, PAN and documents of the business that will invoice us.", ["legal_name", "entity_type", "tax_id", "pan"], ["tax", "pan"]))
    if pan:
        k = I.PAN_KIND.get(squash(pan)[3], "other")
        if k != f["entity_type"] and f["entity_type"]: out.append(check("entity", "Type of business", "vendor", f"The form says {kind_name(f['entity_type'])}, but the PAN is registered to a {kind_name(k)}.", f"You chose {kind_name(f['entity_type'])}, but your PAN belongs to a {kind_name(k)}. Correct the entry or send the matching document.", ["entity_type", "pan"], ["pan"]))
        elif f["entity_type"]: out.append(check("entity", "Type of business", "pass", f"The PAN confirms {kind_name(k)}."))
    st, near = I.state_of(f["tax_id"]) if f["tax_id"] and not I.valid_tax_id("IN", f["tax_id"]) else None, I.pin_states(f["postcode"])
    if st and near:
        if st in near: out.append(check("state", "State and PIN code", "pass", f"The GSTIN and PIN code are both in {st}."))
        else: out.append(check("state", "State and PIN code", "vendor", f"The GSTIN is for {st}, but PIN {f['postcode']} is in {' or '.join(near)}.", f"Your GSTIN is for {st}, but your address is in {' or '.join(near)}. Give the GSTIN for the place you will supply from, or correct the address.", ["address", "city", "postcode", "tax_id"], ["tax"]))
    return out


def _name_check(id, title, f, shown, slot, other=None):
    """other is the name on the tax registration, when a different paper is being checked."""
    if not I.has_latin(f["legal_name"]): return check(id, title, "info", f"The {doc(slot)} shows {shown}. Compared once the name is entered in English letters.")
    if was(shown, f): return check(id, title, "pass", f"The {doc(slot)} shows {shown}, the earlier name of the business.")
    how = "exact" if matches(shown, f["legal_name"]) else same_name(f["legal_name"], shown)
    if how == "exact": return check(id, title, "pass", f"The {doc(slot)} shows {shown}.")
    if how == "near":
        differ = difference(f["legal_name"], shown)
        if other and matches(other, shown): return check(id, title, "info", f"The {doc(slot)} shows {shown}, the same as the tax registration.")
        if slot == "tax": return check(id, title, "vendor", f"The form says {f['legal_name']}, the {doc(slot)} says {shown}. The difference is {differ}.", f"Your {doc(slot)} shows the name {shown}, and you entered {f['legal_name']}. Enter the name exactly as shown, or send the document for the right business.", ["legal_name"], [slot])
        return check(id, title, "vendor", f"The {doc(slot)} shows {shown}, the application says {f['legal_name']}. They differ by {differ}.", f"The name on your {doc(slot)} ({shown}) does not match the name you entered ({f['legal_name']}). Check both, re-enter the name carefully, or upload the correct document.", ["legal_name"], [slot], near=True)
    extra = " The names are similar but refer to different legal entities." if how == "kind" else ""
    return check(id, title, "vendor", f"The form says {f['legal_name']}, the {doc(slot)} says {shown}.{extra}", f"The name on your {doc(slot)} ({shown}) is not the legal name you entered ({f['legal_name']}). Send the document for the right business, or correct the name.", ["legal_name"], [slot])


def compare(f, ev):
    out = []
    if t := ev.get("tax"):
        lab = I.COUNTRIES[f["country"]][1]
        if not t["tax_id"]: out.append(check("tax_number", "Tax number on document", "person", "No tax number could be read from the tax registration."))
        elif f["tax_id"] and canon(t["tax_id"]) != canon(f["tax_id"]):
            sure = " The number on the document matches your PAN." if home(f) and not I.valid_tax_id("IN", t["tax_id"]) and I.pan_in(t["tax_id"]) == squash(f["pan"]) else ""
            out.append(check("tax_number", "Tax number on document", "vendor", f"The form says {f['tax_id']}, the tax registration says {t['tax_id']}.", f"You entered {lab} {f['tax_id']}, but your document shows {t['tax_id']}.{sure} Correct the form or send the right document.", ["tax_id"], ["tax"]))
        elif f["tax_id"]: out.append(check("tax_number", "Tax number on document", "pass", "The tax registration shows the same number."))
        out.append(_name_check("tax_name", "Name on tax registration", f, t["legal_name"], "tax") if t["legal_name"] else check("tax_name", "Name on tax registration", "person", "No legal name could be read from the tax registration."))
        s = (t["status"] or "").lower()
        if any(w in s for w in ("cancel", "suspend", "inactive", "revoked")): out.append(check("tax_status", "Registration status", "reject", f"The tax registration is marked {t['status']}. An active registration is required."))
        elif s: out.append(check("tax_status", "Registration status", "pass", f"Marked {t['status']} on the document."))
        if home(f) and f["postcode"] and (pins := re.findall(r"\b\d{6}\b", t["address"] or "")):
            out.append(check("address", "Registered address", "pass", f"The tax registration shows PIN {f['postcode']} too.") if f["postcode"] in pins else check("address", "Registered address", "info", f"The tax registration shows PIN {pins[0]}, the form says {f['postcode']}. Noted for information."))
    if p := ev.get("pan"):
        if not p["pan"]: out.append(check("pan_number", "PAN on document", "person", "No PAN could be read from the PAN document."))
        elif f["pan"] and canon(p["pan"]) != canon(f["pan"]): out.append(check("pan_number", "PAN on document", "vendor", f"The form says {f['pan']}, the document says {p['pan']}.", f"You entered PAN {f['pan']}, but your document shows {p['pan']}. Correct the form or send the right document.", ["pan"], ["pan"]))
        elif f["pan"]: out.append(check("pan_number", "PAN on document", "pass", "The PAN document shows the same number."))
        if p["legal_name"]: out.append(_name_check("pan_name", "Name on PAN", f, p["legal_name"], "pan", (ev.get("tax") or {}).get("legal_name")))
        else: out.append(check("pan_name", "Name on PAN", "person", "No name could be read from the PAN document. Compare it by hand."))
    if m := ev.get("msme"):
        if canon(m["udyam"]) != canon(f["udyam"]): out.append(check("msme", "MSME status", "vendor", f"The form says {f['udyam']}, the certificate says {m['udyam'] or 'nothing readable'}.", "Your Udyam number does not match your certificate. Correct the entry or send the matching document.", ["udyam"], ["msme"]))
        elif (m["enterprise_type"] or "").lower() in ("micro", "small"): out.append(check("msme", "MSME status", "pass", f"Registered as a {m['enterprise_type'].lower()} enterprise.", condition=f"Payment due within 45 days under agreed written terms, or 15 days without (MSMED Act, {m['enterprise_type'].lower()} enterprise)."))
        else: out.append(check("msme", "MSME status", "info", f"Enterprise type is {m['enterprise_type'] or 'not readable'}. Statutory payment terms apply to micro and small enterprises only."))
    for t, v in ev.items():  # every other paper must at least be about this vendor
        if t in CORE: continue
        if not v["legal_name"]: out.append(check("paper_name", Doc(t), "person", f"No business name could be read from the {doc(t)}. Manual check required."))
        elif is_vendor(v["legal_name"], f) or (f["trade_name"] and matches(v["legal_name"], f["trade_name"])) or matches(v["legal_name"], (ev.get("tax") or {}).get("legal_name")): out.append(check("paper_name", Doc(t), "pass", f"Issued to {v['legal_name']}."))
        elif same_name(v["legal_name"], f["legal_name"]) == "near": out.append(check("paper_name", Doc(t), "vendor", f"Issued to {v['legal_name']}, the application says {f['legal_name']}. They differ by {difference(f['legal_name'], v['legal_name'])}.", f"The name on your {doc(t)} ({v['legal_name']}) does not match the name you entered ({f['legal_name']}). Check both, re-enter the name carefully, or upload the correct document.", ["legal_name"], [t], near=True))
        else: out.append(check("paper_name", Doc(t), "vendor", f"The {doc(t)} is for {v['legal_name']}, not {f['legal_name']}.", f"Your {doc(t)} is for {v['legal_name']}. Send the one for {f['legal_name']}.", docs=[t]))
    return out + check_dates(ev) or [check("compare", "Form against documents", "info", "No valid documents to compare yet.")]


EDITORS = ("photo", "gimp", "canva", "illustrator", "inkscape", "coreldraw", "ilovepdf", "smallpdf", "sejda", "pdfescape")


def check_history(docs):
    """Recorded for information only. Does not affect the decision."""
    hits = [(doc(s), d["made_with"]) for s, d in docs.items() if any(e in (d.get("made_with") or "").lower() for e in EDITORS)]
    return [check("history", "File history", "info", "Last saved with editing software: " + listed(f"{t} ({m})" for t, m in hits) + ". Noted for information.")] if hits else []


def check_bank(f, ev, branch=None):
    """branch: what the branch list says about this IFSC. None if no such branch, {} if it was not looked up."""
    out, b = [], ev.get("bank"); tax_name = (ev.get("tax") or {}).get("legal_name")
    if tax_name and (same_name(tax_name, f["legal_name"]) == "near" or not I.has_latin(f["legal_name"])): f = f | {"legal_name": tax_name, "account_holder": tax_name if f["account_holder"] == f["legal_name"] else f["account_holder"]}  # the vendor is being asked to correct the spelling
    same = lambda k, x, y: account(x) == account(y) if k == "account_number" else canon(x) == canon(y)
    if b:
        for k in ("account_number", "bank_code"):
            lab = label(k, f)
            if not b[k]: out.append(check("bank_" + k, lab, "person", f"No {low(lab)} could be read from the proof of account."))
            elif f[k] and not same(k, b[k], f[k]): out.append(check("bank_" + k, lab, "vendor", f"The form says {f[k]}, the proof of account says {b[k]}.", f"The {low(lab)} you entered ({f[k]}) is not the one on your bank document ({b[k]}). Correct the entry or send the matching document.", [k], ["bank"]))
        if not out: out.append(check("bank_numbers", "Account details", "pass", "The account number and bank code match the proof of account."))
        if b["account_holder"] and f["account_holder"] and not matches(b["account_holder"], f["account_holder"]) and not (owns_account(b["account_holder"], f) and owns_account(f["account_holder"], f)):
            out.append(check("bank_holder", "Account holder on document", "vendor", f"The form says {f['account_holder']}, the proof of account says {b['account_holder']}.", f"You entered {f['account_holder']} as the account holder, but your bank document shows {b['account_holder']}. Correct the entry or send the matching document.", ["account_holder", "payee", "payee_reason"], ["bank"]))
        if not b["account_holder"]: out.append(check("holder_missing", "Name on proof of account", "vendor", "The proof of account does not show whose account it is.", "Your bank document does not show the name of the account holder. Upload a cheque with your name printed on it, a bank letter, or the first page of a statement.", docs=["bank"]))
    else: out.append(check("bank_numbers", "Account details", "info", "Awaiting valid proof of account."))
    if f["bank_country"] == "IN" and I.valid_ifsc(f["bank_code"]) and branch != {} and not bank_problem(f):
        if branch: out.append(check("branch", "Bank branch", "pass", f"{squash(f['bank_code'])} is {banks.describe(branch)}." + (f" The vendor gave {f['bank_other']}, {f['bank_branch']} branch." if f["bank_name"] == "other" else "")))
        else: out.append(check("branch", "Bank branch", "vendor", f"No bank branch in India has the IFSC {f['bank_code']}.", f"No bank branch has the IFSC {f['bank_code']}. Copy it again from your cheque book or passbook. If your bank recently changed its codes, use the new one.", ["bank_name", "bank_code"], ["bank"]))
    holder = (b or {}).get("account_holder") or ("" if b else f["account_holder"])
    if holder and owns_account(holder, f):
        why = f" Accepted: a sole proprietor may be paid in their own name." if f["entity_type"] == "proprietor" and f["trade_name"] and matches(holder, f["legal_name"]) and same_name(holder, f["trade_name"]) == "no" else ""
        out.append(check("holder", "Account belongs to the vendor", "pass", f"The account is in the name of {holder}.{why}"))
    elif holder and f["payee"] in ("finance", "group") and (l := ev.get("payee_letter")):
        if not l["payee"] or not matches(l["payee"], holder): out.append(check("payee_letter", "Payment authorisation letter", "vendor", f"The letter names {l['payee'] or 'nobody readable'}, but the account belongs to {holder}.", f"Your letter asks us to pay {l['payee'] or 'a company we could not read'}, but the account is in the name of {holder}. They must be the same.", ["account_holder"], ["payee_letter", "bank"]))
        else: out.append(check("third_party", "Third-party payee", "person", f"Payment is directed to {holder}, declared as {PAYEE[f['payee']][0].lower() + PAYEE[f['payee']][1:]}. The letter, form and account agree. Confirmation by phone is required before approval.", condition=f"Pay {holder}, not {f['legal_name']}."))
    elif holder:
        said = f" Reason given: {f['payee_reason']}." if f["payee_reason"] else ""
        close, near = same_name(holder, f["legal_name"]) == "kind", nearly_owns(holder, f)
        if near: out.append(check("near_name", "Account belongs to the vendor", "vendor", f"The proof of account is in the name of {holder}, and the vendor is {f['legal_name']}. They differ by {difference(f['legal_name'], holder)}. It may be a slip, or another business.", f"The account holder on your bank document ({holder}) does not match your legal name ({f['legal_name']}). Check both, re-enter the details carefully, or upload a bank document in the name of your business.", ["legal_name", "account_holder"], ["bank"], near=True)); holder = ""
        if holder: out.append(check("holder", "Account belongs to the vendor", "person" if f.get("_old") else "vendor", f"The account is in the name of {holder}, but the vendor is {f['legal_name']} ({kind_name(f['entity_type'])}). " + ("The names are similar but refer to different legal entities." if close else "The account must be in the name of the business.") + said,
                                    f"The bank account is in the name of {holder}. We can only pay an account in the name of {f['legal_name']}. Enter an account in that name, and upload a cancelled cheque, bank letter or statement for it.", ["account_holder", *(["bank_name"] if f["bank_country"] == "IN" else []), "account_number", "bank_code"], ["bank"], near=True))
    if f["bank_country"] != f["country"]:
        out.append(check("bank_country", "Country of the bank", "person", f"The vendor is in {I.COUNTRIES[f['country']][0]}, but the account is in {I.BANK_COUNTRIES[f['bank_country']]}. Reason given: {f['bank_country_reason'] or 'none'}."))
    if f.get("_old") and account(f["_old"]["account_number"]) == account(f["account_number"]): out.append(check("same_account", "New account", "vendor", "The account provided is already on record.", "The account you provided is already on record. Enter the new account number.", ["account_number", "bank_code"], ["bank"]))
    return out


# =====================================================================  WHEN THE VENDOR SAYS THAT NOTHING IS WRONG
# A difference is not always a mistake. These are the ones a vendor may explain instead of correcting.
EXPLAINABLE = {"tax_name", "pan_name", "paper_name", "near_name", "bank_holder", "holder", "entity", "state"}
EXPLAIN = {"renamed": "Our business has changed its name", "short": "Our name is shortened or spelt differently on a document", "other": "Another reason"}


def check_explanation(e, f, proved):
    """An explanation is tested, never simply believed. A change of name is settled by check_rename, once the outside records have answered."""
    said = f" The vendor wrote: \"{e['text']}\"" if e["text"] else ""
    if e["why"] != "renamed": return check("explained", "Vendor's explanation", "person", f"The vendor says the details are correct. {EXPLAIN[e['why']]}.{said}")
    if proved: return check("name_change", "Change of name", "info", f"The business was called {e['old']} before. The document attached shows both names, so documents in the earlier name are accepted as belonging to {f['legal_name']}.{said}")
    return check("name_proof", "Change of name", "vendor", f"The vendor says the business was called {e['old']} before, but the document attached does not show both names.{said}",
                 f"The document you attached does not show both names. Upload the certificate of name change, or any official document that shows both {e['old']} and {f['legal_name']}.", docs=["extra"], near=True)


def check_rename(f, x):
    """Two outside records, one PAN. The tax register has the new name and the PAN record has the earlier one, so the change
    is proved without relying on a document that the vendor sent."""
    t, p, old, new = x["tax"], x.get("pan") or {}, f["_was"], f["legal_name"]
    if t["state"] == "found" and p.get("state") == "found" and matches(t.get("legal_name"), new) and matches(p.get("legal_name"), old):
        return check("renamed", "Change of name", "pass", f"The tax register shows {t['legal_name']} and the PAN record shows {p['legal_name']}, for the same PAN. The change of name is confirmed. Source: {p['source']}.")
    why = f"The PAN record shows {p['legal_name']}, so it does not confirm the earlier name." if p.get("state") == "found" else "The PAN record could not confirm the earlier name."
    return check("renamed", "Change of name", "person", f"The document attached shows that {new} was called {old} before. {why}")


# =====================================================================  CREDIBILITY
def check_known(f, vendors, staff, earlier, kind="new", self_id=None, waiting=()):
    """waiting: applications received before this one that are still open."""
    out, num = [], account(f["account_number"])
    phone = re.sub(r"\D", "", f["phone"])[-10:]
    for v in vendors:
        if v["vendor_id"] == self_id: continue
        same_tax, same_pan = f["tax_id"] and canon(v["tax_id"]) == canon(f["tax_id"]), f["pan"] and v["pan"] and canon(v["pan"]) == canon(f["pan"])
        same_acct = num and account(v["account_number"]) == num and canon(v["bank_code"]) == canon(f["bank_code"])
        same_phone = len(phone) == 10 and re.sub(r"\D", "", v["phone"])[-10:] == phone
        if v["status"] == "blocked":
            links = [n for n, hit in (("tax number", same_tax), ("PAN", same_pan), ("bank account", same_acct)) if hit]
            if links: out.append(check("blocked", "Link to a blocked vendor", "reject", f"Uses the same {listed(links)} as {v['legal_name']} ({v['vendor_id']}). {v['note']}.", links=links))
            elif who := next((p for p in people(f) if any(matches(p, o) for o in names_in(v.get("owners")))), None): out.append(check("blocked_owner", "Link to a blocked vendor", "person", f"{who} has the same name as an owner of {v['legal_name']} ({v['vendor_id']}), which is blocked. {v['note']}."))
            elif same_phone: out.append(check("blocked_phone", "Link to a blocked vendor", "person", f"Uses the same phone number as {v['legal_name']} ({v['vendor_id']}), which is blocked."))
        elif kind == "bank_change" and same_acct: out.append(check("shared_account", "Account used by another vendor", "person", f"This account already belongs to {v['legal_name']} ({v['vendor_id']}), a different business."))
        elif same_tax:
            change = "" if same_acct else " The application gives a different bank account from the one on record. Process this as a bank account change on the existing vendor."
            out.append(check("existing", "Already a vendor", "person", f"{v['legal_name']} is already registered as {v['vendor_id']}.{change}", vendor=v["vendor_id"]))
        elif same_acct and not same_pan and not third_party(f): out.append(check("shared_account", "Account used by another vendor", "person", f"This bank account already belongs to {v['legal_name']} ({v['vendor_id']}), a different business."))
        elif same_pan: out.append(check("same_group", "Second registration", "info", f"Same PAN as {v['vendor_id']}. Registered in another state."))
    for r in earlier:
        if f["tax_id"] and canon(r["tax_id"]) == canon(f["tax_id"]): out.append(check("retry", "Previous application", "person", f"An earlier application with this tax number was rejected: {r['reason']}.")); break
    for o in waiting:
        if canon(o["tax_id"] or o["pan"]) and canon(o["tax_id"] or o["pan"]) == canon(f["tax_id"] or f["pan"]):
            same = num and account(o["account_number"]) == num and canon(o["bank_code"]) == canon(f["bank_code"]) and o["email"].lower() == f["email"].lower()
            if same: out.append(check("duplicate", "Another open application", "reject", f"{o['legal_name']} already has an open application ({o['ref']}) with the same tax number, bank account and email. That application continues and this one is closed.", first=o["ref"]))
            else: out.append(check("twin", "Another open application", "person", f"{o['legal_name']} already has an open application ({o['ref']}) with the same tax number, but the bank account or the email is different."))
            break
        if num and account(o["account_number"]) == num and canon(o["bank_code"]) == canon(f["bank_code"]) and not (f["pan"] and canon(o["pan"]) == canon(f["pan"])) and not third_party(f): out.append(check("shared_account", "Account used in another application", "person", f"This bank account is also given in the open application of {o['legal_name']} ({o['ref']}), a different business.")); break
    if not any(c["status"] in ("reject", "person") for c in out): out.insert(0, check("known", "Known vendors", "pass", f"No match with {len(vendors)} existing or blocked vendors."))
    return out + check_staff(f, staff, num, phone)


def names_in(text): return [n.strip() for n in re.split(r"[,;\n]+", text or "") if n.strip()]
def people(f): return list(dict.fromkeys(names_in(f["owners"]) + [n for n in (f["contact_name"], f["sign_name"], f["legal_name"] if f["entity_type"] == "proprietor" else "") if n]))


def check_staff(f, staff, num, phone):
    """Family links are fine when declared. What matters is whether the declaration agrees with our own records."""
    hit = next(((s, w) for s in staff for w, same in (("bank account", num and account(s["account_number"]) == num), ("phone number", len(phone) == 10 and re.sub(r"\D", "", s["phone"])[-10:] == phone)) if same), None)
    if f["staff_link"] == "yes":
        s = next((s for s in staff if matches(f["staff_name"], s["name"])), None)
        who = f"{f['staff_name']} ({s['role']})" if s else f["staff_name"]
        if hit and not matches(hit[0]["name"], f["staff_name"]): return [check("staff", "Employee relationship", "person", f"Declared: {f['staff_name']}. However, the {hit[1]} belongs to {hit[0]['name']} ({hit[0]['role']}), who was not declared.")]
        return [check("staff", "Employee relationship", "info", f"Declared: {who} is their {f['staff_relation'].lower() or 'relative'}." + ("" if s else " Name not found in staff records."), condition=f"{f['staff_name']} must not take part in orders, approvals or payments for this vendor.")]
    if hit: return [check("staff", "Employee relationship", "person", f"No relationship was declared, but staff records show the same {hit[1]} for {hit[0]['name']} ({hit[0]['role']}).")]
    if s := next((s for s in staff for p in people(f) if matches(p, s["name"])), None): return [check("staff", "Employee relationship", "person", f"No relationship was declared, but {s['name']} on the application has the same name as an employee ({s['role']}).")]
    return [check("staff", "Employee relationship", "pass", f"No relationship declared, and none found in staff records.")]


def check_outside(f, x):
    t, b, w, p, out = x["tax"], x["bank"], x["watch"], x.get("pan") or {"state": "n/a"}, []
    say = lambda s, d: f"{d} Source: {s['source']}."
    if t["state"] == "found":
        if any(q in (t.get("status") or "").lower() for q in ("cancel", "suspend", "inactive")): out.append(check("register_status", "Tax register", "reject", say(t, f"The register shows this registration as {t['status']}.")))
        elif not t.get("legal_name"): out.append(check("register_name", "Tax register", "info" if not home(f) else "person", say(t, "The number is registered and active, but the register does not share the name.")))
        elif is_vendor(t["legal_name"], f): out.append(check("register_name", "Tax register", "pass", say(t, f"Registered to {t['legal_name']}, {(t.get('status') or 'status not given').lower()}.")))
        else: out.append(check("register_name", "Tax register", "person", say(t, f"The register lists this number as {t['legal_name']}, not {f['legal_name']}.")))
    elif t["state"] == "missing": out.append(check("register_missing", "Tax register", "person", say(t, "The register has no such number. Verify the document with the issuing authority.")))
    if not f["tax_id"] and p["state"] == "found":
        if is_vendor(p.get("legal_name"), f): out.append(check("register_name", "PAN record", "pass", say(p, f"The PAN belongs to {p['legal_name']}.")))
        else: out.append(check("register_name", "PAN record", "person", say(p, f"The PAN belongs to {p.get('legal_name') or 'a name that was not given'}, not {f['legal_name']}.")))
    elif not f["tax_id"] and p["state"] == "missing": out.append(check("register_missing", "PAN record", "person", say(p, "There is no record of this PAN. Verify the PAN card with the vendor.")))
    if f.get("_was") and p["state"] not in ("off", "down"): out.append(check_rename(f, x))
    if b["state"] == "valid":
        if not b["name"]: out.append(check("bank_no_name", "Name at the bank", "person", say(b, "The account exists, but the bank did not return a name.")))
        elif owns_account(b["name"], f): out.append(check("bank_real_name", "Name at the bank", "pass", say(b, f"The bank has this account under {b['name']}" + (", the earlier name of the business." if was(b["name"], f) else ".")), early=was(b["name"], f)))
        elif third_party(f) and matches(b["name"], f["account_holder"]): out.append(check("bank_real_name", "Name at the bank", "pass", say(b, f"The bank has this account under {b['name']}, the company they asked us to pay.")))
        elif nearly_owns(b["name"], f): out.append(check("near_name", "Name at the bank", "vendor", say(b, f"The bank has this account under {b['name']}, and the vendor is {f['legal_name']}. They differ by {difference(f['legal_name'], b['name'])}. It may be a slip, or another business."),
                                                         "The account details you entered do not match the bank's records. Re-enter them carefully, exactly as printed on your bank document, and upload a recent bank letter or statement.", ["account_holder", "account_number", "bank_code"], ["bank"], near=True))
        else: out.append(check("bank_real_name", "Name at the bank", "person", say(b, f"The bank has this account under {b['name']}, not {f['account_holder']}." + (" The names are alike, but they are two different legal entities." if same_name(b["name"], f["legal_name"]) == "kind" else "") + (" The proof of account shows the applicant's name. Possible misuse of company identity." if owns_account(f["account_holder"], f) else ""))))
    elif b["state"] == "invalid": out.append(check("bank_invalid", "Name at the bank", "vendor", say(b, f"The bank has no account {f['account_number']} at {f['bank_code']}."), f"Your bank does not recognise account {f['account_number']} with code {f['bank_code']}. Check both and send a fresh cancelled cheque or bank letter.", ["account_number", "bank_code"], ["bank"]))
    elif b["state"] == "bad_ifsc": out.append(check("bank_invalid", "Name at the bank", "vendor", say(b, f"The IFSC {f['bank_code']} does not exist."), f"The IFSC {f['bank_code']} does not exist. Correct it.", ["bank_code"], ["bank"]))
    elif b["state"] == "blocked": out.append(check("bank_blocked", "Name at the bank", "person", say(b, f"The bank will not accept payments to this account ({b['why'].replace('_', ' ').lower()}).")))
    if w["state"] == "hit": h = w["hits"][0]; out.append(check("sanctions", "Sanctions lists", "person", say(w, f"{h['name']} matches {h['listed']} on a sanctions list ({h['source']}).{' The entry: ' + h['about'] + '.' if h['about'] else ''} Identity details to be compared before any decision.")))
    elif w["state"] == "clear": out.append(check("sanctions", "Sanctions lists", "pass", say(w, f"No match for {listed(w['names'])}.")))
    off = [n for n, s in (("tax register", t), ("PAN record", p), ("bank account", b)) if s["state"] == "off"]
    if off: out.append(check("outside_off", "Outside records", "person", f"The {listed(off)} could not be checked automatically, because no verification service is connected. " + ("They need" if len(off) > 1 else "It needs") + " to be confirmed by hand."))
    silent = [(n, s["why"]) for n, s in (("tax register", t), ("PAN record", p), ("bank", b), ("sanctions list", w)) if s["state"] == "down"]
    if silent: out.append(check("outside_down", "No answer", "person", f"No answer from the {listed('the ' + n if i else n for i, (n, _) in enumerate(silent))}: {silent[0][1]}. Verification is incomplete. Run the checks again later, or verify manually."))
    return out


# =====================================================================  DECISION
# When several checks fail, the most serious one leads. The rest are still listed.
WORRIES = {  # id: (headline, who settles it, what they do)
    "no_identity": ("No valid tax identity", "Vendor", "They can apply again with a valid GSTIN or PAN."),
    "blocked": ("Linked to a blocked vendor", "Compliance", "Record retained by Compliance."),
    "tax_status": ("Tax registration is not active", "Vendor", "They can apply again once the registration is active."),
    "register_status": ("Not active on the tax register", "Vendor", "They can apply again once the registration is active."),
    "duplicate": ("Duplicate application", "Vendor", "The vendor continues with the first application."),
    "sanctions": ("Possible sanctions match", "Compliance", "Compare the birth date and address with the list entry. If you cannot tell, ask the owner for a photo ID. Pay nothing until it is cleared."),
    "existing": ("Existing vendor", "Procurement", "Update the existing record instead."),
    "retry": ("Previously rejected", "Compliance", "Compare with the earlier submission."),
    "shared_account": ("Bank account belongs to another vendor", "Compliance", "Establish how the two businesses are connected."),
    "blocked_owner": ("Shares an owner with a blocked vendor", "Compliance", "Compare the owner's PAN or date of birth with the blocked vendor's record."),
    "blocked_phone": ("Shares a phone with a blocked vendor", "Compliance", "Establish how the two businesses are connected."),
    "staff": ("Undeclared relationship with an employee", "Compliance", "Confirm the relationship with the employee and the vendor separately."),
    "holder": ("Bank account not in the vendor's name", "Compliance", "Request an account in the name of the business, or evidence for this one."),
    "bank_real_name": ("Bank record shows a different account holder", "Compliance", "Do not pay this account. Contact the company using contact details from another source."),
    "bank_blocked": ("Account restricted by the bank", "Compliance", "Request a different account in the name of the business."),
    "bank_no_name": ("Account holder not confirmed by the bank", "Procurement", "Confirm the account holder by phone using contact details from another source."),
    "register_name": ("Tax register shows a different name", "Compliance", "Contact the company using contact details from another source."),
    "register_missing": ("Not found on the tax register", "Compliance", "Verify the number on the official register."),
    "renamed": ("Change of name not confirmed", "Compliance", "Confirm the new name and the bank account by phone using contact details from another source. Then approve."),
    "name_proof": ("Document does not show the earlier name", "Compliance", "Confirm the earlier name and the bank account by phone using contact details from another source. Then approve."),
    "explained": ("Vendor has explained a difference", "Procurement", "Read the explanation and confirm it with the vendor by phone. Approve only if it is the same business."),
    "near_name": ("Account name does not match", "Procurement", "The vendor has already been asked once. Confirm the exact name with the bank or by phone using contact details from another source. Approve only if it is the same business."),
    "bank_country": ("Bank account is in another country", "Compliance", "Assess the reason given and request evidence if needed."),
    "third_party": ("Payment to a third party", "Procurement", "Confirm the arrangement by phone using contact details from another source."),
    "traceable": ("A value could not be confirmed on the page", "Procurement", "Compare the document with the form."),
    "identity": ("GSTIN and PAN belong to different businesses",), "wrong_document": ("Incorrect document",), "holder_missing": ("Proof of account shows no name",), "branch": ("IFSC does not exist",), "missing_document": ("Required document missing",), "unreadable": ("Document cannot be read",),
    "expired": ("Document expired",), "complete": ("Required information missing",), "format": ("Invalid or incomplete details",), "entity": ("Type of business does not match the PAN",), "tax_number": ("Tax number does not match the document",),
    "pan_number": ("PAN does not match the document",), "tax_name": ("Name does not match the tax registration",), "pan_name": ("Name does not match the PAN",), "bank_account_number": ("Account number does not match",),
    "bank_bank_code": ("Bank code does not match",), "bank_holder": ("Account holder does not match",), "payee_letter": ("Letter names a different company",), "bank_invalid": ("The bank does not recognise this account",),
    "same_account": ("Account has not changed",), "state": ("GSTIN and address are in different states",), "msme": ("MSME details do not match",), "paper_name": ("Document issued to another business",),
    "twin": ("Another application is open", "Procurement", "Ask the business which application is theirs, using contact details from another source. Continue with that one and reject the other."),
    "rounds": ("Three unsuccessful submissions", "Procurement", ""), "outside_off": ("Manual verification required", "Procurement", "Look up the GSTIN on gst.gov.in, and confirm the account holder with the bank or a small test payment. Then approve."), "outside_down": ("External verification unavailable", "Procurement", "Run the checks again, or verify manually."),
    "bank_change": ("Phone confirmation required", "Procurement", ""), "signoff": ("Manual sign-off required", "Procurement", ""),
}
PRIORITY = list(WORRIES)


def decide(f, checks, round_no, policy, kind="new", allowance=0):
    rank = lambda c: PRIORITY.index(c["id"]) if c["id"] in PRIORITY else 99
    pick = lambda s: sorted((c for c in checks if c["status"] == s), key=rank)
    clean = not pick("vendor") and not pick("reject"); actions = {}
    if kind == "bank_change" and clean:
        actions["bank_change"] = f"Call {f['legal_name']} on {f['_old']['phone']}, the number we had before this request. Do not use a number from the request."
        checks.append(check("bank_change", "Phone confirmation", "person", f"The documents and bank record agree. Confirmation by phone on {f['_old']['phone']}, the number on file, is required for every change of bank account."))
    if kind == "new" and clean:
        if not home(f): actions["signoff"] = "Confirm the company on its national register, then approve."; checks.append(check("signoff", "Vendor outside India", "person", "All available checks passed. The bank account must be confirmed manually for vendors outside India."))
    if pick("vendor") and round_no >= policy["max_rounds"] + allowance:
        actions["rounds"] = f"Call {f['contact_name'] or 'the vendor'} on {f['phone'] or 'the number given'}, then ask again if needed."
        checks.append(check("rounds", "Attempts", "person", f"Unresolved after {round_no} submissions. Contact the vendor by phone."))
    rejects, persons, asks = pick("reject"), pick("person"), pick("vendor")
    status = "rejected" if rejects else "pending" if persons or asks else "approved"
    lead = (rejects or persons or asks or [None])[0]
    waiting = None if status != "pending" else "us" if persons else "vendor"
    conditions = [c["facts"]["condition"] for c in checks if c["facts"].get("condition")]
    if status == "approved": headline, reason, owner, action = "All checks passed", f"The application, documents, tax register and bank records match for {f['legal_name']}." if f["tax_id"] else f"The application, documents, PAN record and bank records match for {f['legal_name']}.", "Procurement", "Vendor is active and can receive purchase orders."
    if status == "approved" and f.get("_was"): reason += f" The change of name from {f['_was']} is confirmed by the tax register and the PAN record."
    if status != "approved":
        w = WORRIES.get(lead["id"], (lead["title"],)); headline, reason = w[0], lead["detail"]
        owner, action = ("Vendor", "Awaiting the vendor's reply.") if waiting == "vendor" else (w[1] if len(w) > 1 else "Procurement", actions.get(lead["id"]) or (w[2] if len(w) > 2 else "Review the evidence."))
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
    if d["status"] == "approved": return {"message": mail(f"Registration approved: {f['legal_name']}", f"Your registration as a vendor of {us} has been approved. You can now receive purchase orders. Payments will be made to the account ending {f['account_number'][-4:]}.\n\nIf your bank details change, submit a bank account change request. We will confirm the change by calling {f['phone']}."), "vendor_note": None}
    if d["waiting_on"] == "vendor":
        n = len(d["asks"]); items = "\n".join(f"{i}. {a['text']}" for i, a in enumerate(d["asks"], 1))
        return {"message": mail(f"Action required: your {what}", f"Thank you for submitting your {what} for {f['legal_name'] or 'your business'}. To continue, we need the following:\n\n{items}\n\nPlease respond using this secure link. The rest of your application has been saved.\n[link]"), "vendor_note": None}
    if d["status"] == "rejected" and lead["id"] in ("tax_status", "register_status"): return {"message": mail("Your vendor registration", "We are unable to approve your registration because your tax registration is not active. You may apply again once it has been reinstated."), "vendor_note": None}
    if d["status"] == "rejected" and lead["id"] == "duplicate": return {"message": mail("You already have an open application", f"{f['legal_name']} already has an open application with us. The application number is {lead['facts']['first']}.\n\nPlease continue with that application, using the link we sent to this email address. This second application has been closed."), "vendor_note": None}
    if d["status"] == "rejected" and lead["id"] == "no_identity":
        need = "a valid GSTIN or PAN" if home(f) else f"a valid {I.COUNTRIES[f['country']][1]}"
        return {"message": mail("Your vendor registration", f"We are unable to process your registration because no valid tax number was provided on the form or in the documents.\n\nYou may apply again with {need} and a legible copy of the corresponding document."), "vendor_note": None}
    if d["status"] == "rejected": return {"message": {"to": "Compliance (internal)", "subject": f"Application rejected: {f['legal_name']}", "body": f"The {what} from {f['legal_name']} was rejected.\n\n{lead['detail']}\n\nDo not disclose the reason to the vendor."},
                                          "vendor_note": mail("Your vendor registration", f"Thank you for your interest in supplying {us}. We are unable to approve your registration.\n\nIf you have questions about this decision, please reply to this email.")}
    return {"message": {"to": f"{d['owner']} (internal)", "subject": f"Review required: {f['legal_name']}", "body": f"The {what} from {f['legal_name']} requires review.\n\n{lead['detail']}\n\nNext step: {d['action']}\n\nThe vendor has been informed only that a review is in progress."},
            "vendor_note": mail(f"Your {what} is under review", f"Thank you for submitting your {what} for {f['legal_name']}. It is being reviewed by our team as part of our standard process. No action is needed from you at this stage.\n\n" + ("Payments will continue to your existing account until the review is complete." if kind == "bank_change" else "Please do not begin work or dispatch goods until your registration is approved."))}


# =====================================================================  the claim against evidence table
def matrix(f, ev, x=None, kind="new"):
    """One row per claim. Each cell is what that source says and whether it agrees."""
    rows, t, p, b = [], ev.get("tax") or {}, ev.get("pan") or {}, ev.get("bank") or {}
    g, k, n = ((x or {}).get(s) or {} for s in ("tax", "bank", "pan"))
    def row(title, claim, cells, how=lambda a, b: canon(a) == canon(b)):
        rows.append({"label": title, "claim": claim or "", "cells": {c: {"value": v, "ok": bool(how(v, claim)), "was": title in ("Legal name", "Account holder") and was(v, f)} for c, v in cells.items() if v}})
    name = lambda a, b: is_vendor(a, f)
    if kind == "new":
        row("Legal name", f["legal_name"], {"tax": t.get("legal_name"), "pan": p.get("legal_name"), "outside": g.get("legal_name") or n.get("legal_name")}, name)
        if f["no_tax_id"] != "yes": row(label("tax_id", f), f["tax_id"], {"tax": t.get("tax_id"), "outside": {"found": f["tax_id"], "missing": "Not found"}.get(g.get("state"))})
        if home(f): row("PAN", f["pan"], {"tax": I.pan_in(t["tax_id"]) if len(squash(t.get("tax_id"))) == 15 else None, "pan": p.get("pan"), "outside": {"found": f["pan"], "missing": "Not found"}.get(n.get("state"))})
    row("Account holder", f["account_holder"], {"bank": b.get("account_holder"), "outside": k.get("name")}, lambda a, c: matches(a, c) or owns_account(a, f) and owns_account(c, f))
    row(label("account_number", f), f["account_number"], {"bank": b.get("account_number"), "outside": {"valid": f["account_number"], "invalid": "Not found"}.get(k.get("state"))}, lambda a, c: account(a) == account(c))
    row(label("bank_code", f), f["bank_code"], {"bank": b.get("bank_code")})
    return rows
