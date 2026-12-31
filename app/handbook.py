"""What the team can read about how applications are handled: the process, the rules and the questions people ask.

Every answer names the test vendors that show it, and the automated tests check that each of them ends the way the answer
says. If a rule changes and this page does not, a test fails."""
from . import pipeline, questions as Q, rules as R, store
from .testpacks import CASES

# stage: (what is checked, what happens if something is wrong, what it is compared with)
STAGE = {
    "form": ("Every required answer is present and looks real: tax numbers, IFSC, phone and email.", "The vendor is asked to correct it.", "The form"),
    "read": ("Each file is opened, read and recognised. Scans and photographs are read as well. The AI reader is used only when the built-in reader is unsure, and each value it returns must be found on the page.", "The vendor is asked for the right document or a clearer copy.", "The documents"),
    "identity": ("The PAN inside the GSTIN, the type of business and the state all agree.", "The vendor is asked which one is right. With no valid GSTIN or PAN at all, the application is rejected.", "GSTIN, PAN and PIN code"),
    "compare": ("Names and numbers on the form match every document. Documents are in date, and the tax registration is active.", "The vendor is asked to correct the form or send the right document. A cancelled registration is rejected.", "Form and documents"),
    "bank": ("The account is in the vendor's own name, matches the proof of account, and the branch exists.", "A slip goes back to the vendor. Somebody else's account goes to a reviewer.", "Proof of account and bank branch list"),
    "known": ("The vendor, its owners, its phone and its account are looked up among our vendors, blocked vendors and employees.", "The PAN, tax number or account of a blocked vendor is rejected. Any other link goes to a reviewer.", "Vendor list and staff records"),
    "outside": ("The tax register, the bank and the sanctions lists confirm the details. This runs only once everything before it is in order.", "A reviewer decides, except for a cancelled registration, which is rejected, and slips, which go back to the vendor.", "Tax register, bank and sanctions lists"),
    "decide": ("The most serious finding decides the status. With none, the vendor is approved.", "", "All findings together"),
}


def process(): return {"stages": [{"id": i, "title": t, "group": g} | dict(zip(("checks", "wrong", "source"), STAGE[i])) for i, t, g in pipeline.STAGES], "tries": store.POLICY["max_rounds"], "review_days": store.POLICY["review_days"]}


# ---------------------------------------------------------------- rules. C["D17"] is a test vendor.
PRINCIPLES = [
    ("Doubt never becomes approval", "An application is approved only when nothing is open. Anything unclear goes to the vendor or to a reviewer.", ["D17", "V20"]),
    ("No answer is not a yes", "If the tax register or the bank does not reply, the application waits. It is never approved on the documents alone.", ["V23", "V24"]),
    ("Fixed rules decide", "AI may read a document. It never decides, and a value it cannot point to on the page is not used.", ["A17"]),
    ("Ask once, for everything", "The vendor receives one message with every item to correct. The rest of the application is kept, and all checks run again on the reply.", ["D24"]),
    ("Reject only on facts", "Rejection is automatic only for no valid tax identity, an inactive tax registration, or the tax number, PAN or account of a blocked vendor.", ["C15", "V01", "V13"]),
    ("Pay the vendor, nobody else", "The account must be in the vendor's own name. Payment to a finance or group company needs a signed letter and a phone call.", ["D14", "D19"]),
    ("Never tip off", "The vendor is not told what the bank's record says, or that a link to a blocked vendor or an employee was found.", ["D17", "V09"]),
    ("A person must give a reason", "Every manual decision is recorded with a name and a reason. Risky ones also need independent confirmation.", ["B01", "V17"]),
]
SETTLED = [
    ("GSTIN wrong, PAN right", "Ask the vendor to correct the GSTIN.", ["C13"]),
    ("GSTIN and PAN both invalid", "Reject. The vendor may apply again with a valid number.", ["C15"]),
    ("Owner related to an employee, declared", "Decide on the documents as usual. The employee takes no part in decisions about the vendor.", ["A07"]),
    ("Relationship with an employee, not declared", "Compliance reviews it.", ["V09", "V12"]),
    ("Name differs by a letter or a word", "Ask the vendor once. If the difference remains, a reviewer decides.", ["D16", "D18"]),
    ("Only capitals, M/s, full stops or the short form of Pvt Ltd differ", "Treated as the same name.", ["A14"]),
    ("Same name, different kind of business", "Treated as a different business. An LLP and a private company are two entities.", ["D15"]),
    ("Sole proprietor", "May be paid in their own name or their trade name.", ["A03"]),
    ("Bank not on the list", "The vendor enters the bank and branch. The IFSC must still belong to a real branch.", ["A19"]),
    ("Existing vendor changes bank account", "Always confirmed by phone, on the number already on record.", ["B01"]),
]
_END = {"approved": "approved", "vendor": "vendor", "us": "us", "rejected": "rejected"}
def expected(c): return c["waiting"] or c["status"]
def numbers(): return {c["id"]: c for c in CASES.values()}


NEXT = {"bank_change": "Call the number already on record, never one from the request.", "signoff": "Confirm the company on its national register and the account with the vendor, then approve.", "rounds": "Call the vendor, then ask again if needed."}  # decided case by case in the rules, so said here in general


def rules():
    """The table of reasons is built from the rules themselves and the case that ends in each one."""
    by = {}
    for c in CASES.values():
        if c["lead"]: by.setdefault((expected(c), c["lead"]), []).append(c["id"])
    order = list(R.WORRIES); rows = {k: [] for k in ("rejected", "us", "vendor")}
    for (end, lead), ids in sorted(by.items(), key=lambda x: order.index(x[0][1])):
        w = R.WORRIES[lead]; rows[end].append({"title": w[0], "owner": w[1] if len(w) > 1 else "Vendor", "action": (w[2] if len(w) > 2 else "") or NEXT.get(lead, ""), "cases": ids})
    p = store.POLICY
    return {"principles": [dict(zip(("title", "text", "cases"), x)) for x in PRINCIPLES], "settled": [dict(zip(("title", "text", "cases"), x)) for x in SETTLED], "reasons": rows,
            "documents": [{"name": Q.DOCS[s][0], "accepted": Q.DOCS[s][1], "who": w} for s, w in Q.WHO.items()],
            "limits": [("Submissions before we call the vendor", p["max_rounds"]), ("Reminder to the vendor", f"after {p['remind_after_days']} days"), ("Our reply when under review", f"within {p['review_days']} working days"), ("Pages per file", p["max_pages"]), ("File size", "10 MB"), ("Notice before a document expires", "30 days")]}


# ---------------------------------------------------------------- questions: (question, answer, how it ends, test vendors)
FAQ = {
    "Approved without a reviewer": [
        ("What does it take to be approved without a person?", "Everything required is present, every name and number agrees across the form and the documents, and the tax register, the bank and the sanctions lists confirm it.", "approved", ["A01", "A02"]),
        ("What if a document is a photo, tilted, sideways or upside down?", "It is turned upright and read like any other page.", "approved", ["A04", "A16"]),
        ("What if files are under the wrong headings, or all in one file?", "Each page is recognised by what it says, not by where it was attached.", "approved", ["A05", "A18"]),
        ("Certificates and bank papers all look different. Does that matter?", "The usual layouts of GST certificates, PAN cards, cheques, statements and bank letters are read, including details written inside a paragraph.", "approved", ["A13", "A15"]),
        ("What if nobody has seen this layout before?", "The AI reader reads it, and each value must be found on the page. If the AI reader is not available, the vendor is asked for another document.", "approved", ["A17"]),
        ("What about a long statement, or an account number printed with extra zeros?", "Files of up to 25 pages are read. Zeros in front of an account number are ignored when comparing.", "approved", ["A14"]),
        ("Can a sole proprietor be paid in their own name?", "Yes. The owner and the business are the same person in law. If the business is a micro or small enterprise, the legal payment period is added as a condition.", "approved", ["A03"]),
        ("The owner is related to one of our employees. Is that a problem?", "Not when it is declared. The application is judged on its documents, and the employee is kept out of decisions about this vendor.", "approved", ["A07"]),
        ("An existing vendor registers again for another state. Is that a duplicate?", "No. The PAN is the same and the GSTIN is new, which is how a business registers in a second state.", "approved", ["A06"]),
        ("Do all vendors send the same documents?", "No. A reseller adds the dealer authorisation, a labour contractor adds PF, ESI and insurance, and a registered enterprise adds the Udyam certificate.", "approved", ["A08", "A09", "A10"]),
        ("What if a vendor adds an extra document, or it is out of date?", "It is kept for the reviewer and does not affect the decision. Only required documents must be in date.", "approved", ["A11"]),
        ("A file was saved with photo editing software. Is it treated as forged?", "It is noted on the record. Honest businesses use these tools to crop and resize, so what counts is whether outside records confirm the details.", "approved", ["A12"]),
        ("What if the vendor's bank is not on our list?", "The vendor enters the bank and branch by name. The IFSC must still belong to a real branch.", "approved", ["A19"]),
    ],
    "Something is missing or invalid": [
        ("What if required answers or declarations are left out?", "The form cannot be submitted without them. The same check runs again on our side, so an incomplete application is never approved.", "vendor", ["C01", "C04"]),
        ("What if somebody types nonsense to get past the form?", "Phone numbers, emails, years and names are checked for being plausible, not only for being filled in.", "vendor", ["C02", "C20"]),
        ("What if the name is typed in Hindi?", "The vendor is asked for the name in English letters, as printed on the PAN, because that is what the tax register and the bank compare with.", "vendor", ["C03"]),
        ("What if a required document is not attached?", "The form cannot be submitted without it, and the same check runs again on our side. Which documents are required depends on what they supply and where they are registered.", "vendor", ["C05", "C06", "C21", "C22", "C25"]),
        ("What if the wrong document is attached?", "The vendor is told which document arrived and which one is needed.", "vendor", ["C07"]),
        ("What if a scan cannot be read, or the file has a password?", "The vendor is asked for a clearer or unlocked copy. We never guess at what a page says.", "vendor", ["C08", "C09"]),
        ("What if a licence or registration has expired?", "The vendor is asked for the current one. Documents that expire within 30 days are accepted and noted.", "vendor", ["C10", "C11"]),
        ("What if the cheque has no name printed on it?", "It does not prove whose account it is, so another proof is requested.", "vendor", ["C12"]),
        ("What if only one of GSTIN and PAN is wrong?", "The valid one identifies the business, so this is treated as a typing mistake.", "vendor", ["C13", "C14"]),
        ("What if neither is valid?", "The application is rejected, because there is no business to verify. The vendor may apply again with a valid number.", "rejected", ["C15"]),
        ("What if the IFSC is mistyped, belongs to another bank or no longer exists?", "The IFSC is checked against the bank selected and a list of Indian branches. Old codes of merged banks are recognised, and the vendor is told which bank to look for.", "vendor", ["C16", "C17", "C18", "C19"]),
        ("Are tax and account numbers from other countries checked?", "Yes, against the format of that country. An IBAN has check digits, so a single wrong character is noticed.", "vendor", ["C23", "C24"]),
        ("What if the vendor keeps sending the wrong thing?", "After three submissions we stop asking and somebody calls them.", "us", ["C26"]),
    ],
    "The details do not agree": [
        ("What if the GSTIN and the PAN are both real but belong to two businesses?", "Characters 3 to 12 of a GSTIN are the PAN, so this shows immediately. The vendor is asked for the numbers of the business that will invoice us.", "vendor", ["D01"]),
        ("What if the vendor chooses the wrong type of business?", "The fourth character of a PAN gives the type. If it disagrees with the form, the vendor is asked.", "vendor", ["D02"]),
        ("What if the GSTIN is for one state and the address is in another?", "The vendor is asked for the GSTIN of the place they will supply from.", "vendor", ["D03"]),
        ("What if a number on the form differs from the document?", "Both values are shown to the vendor, who corrects the form or sends the right document.", "vendor", ["D04", "D08", "D10", "D11", "D12"]),
        ("What if a name is spelt slightly differently?", "Even one letter is returned to the vendor. A small difference may be a slip or may be another business, and we do not guess.", "vendor", ["D06", "D07", "D16"]),
        ("What if a document belongs to a different business?", "The vendor is told whose document it is and asked for their own.", "vendor", ["D05", "D09", "D23"]),
        ("All the papers agree, but the bank's record differs by one word. What then?", "The vendor is asked to re-enter the details carefully. They are not told what the bank's record says, because that would help somebody who is trying to deceive us.", "vendor", ["D17"]),
        ("What if the name still differs after the vendor replies?", "It goes to a reviewer, who confirms with the bank or by phone before deciding.", "us", ["D18"]),
        ("Can a company be paid into a director's personal account?", "Not automatically. A reviewer asks for an account in the company's name or for evidence.", "us", ["D13", "D14"]),
        ("Ashwell Provisions LLP and Ashwell Provisions Pvt Ltd. Are they the same?", "No. They are two legal entities, so this goes to a reviewer.", "us", ["D15"]),
        ("Can we pay a finance company or a parent company instead?", "Yes, with a signed letter that names the same company as the account, and after a phone call.", "us", ["D19", "D20"]),
        ("What if the letter names somebody else?", "The vendor is asked for a letter and an account that agree.", "vendor", ["D21"]),
        ("What if the bank account is in another country?", "Compliance assesses the reason. It is common in groups of companies, and also in fraud.", "us", ["D22"]),
        ("What if several things are wrong at once?", "The vendor receives one message with all of them.", "vendor", ["D24"]),
    ],
    "The papers are fine, but the records disagree": [
        ("What if a blocked vendor comes back under a new name?", "If the PAN, the tax number or the bank account is the same, the application is rejected. The reason stays with Compliance.", "rejected", ["V01", "V02"]),
        ("What if only the phone or an owner is the same as a blocked vendor?", "Compliance reviews it. Phones are shared and names repeat, so this alone does not prove a link.", "us", ["V03", "V04"]),
        ("What if somebody we rejected applies again?", "Compliance compares it with the earlier application, even if the bank account has changed.", "us", ["V05"]),
        ("What if the business is already our vendor?", "No second record is created. If the bank account differs, it is handled as a bank account change.", "us", ["V06", "V07"]),
        ("What if two vendors use the same bank account?", "Compliance establishes how they are connected before either is paid there.", "us", ["V08"]),
        ("How do we notice an employee behind a vendor?", "Accounts, phone numbers and names are compared with staff records. A link that was not declared goes to Compliance.", "us", ["V09", "V10", "V11", "V12"]),
        ("What if the GST registration is cancelled?", "The application is rejected, even if the certificate still says active. The register is more recent than the paper.", "rejected", ["V13", "V14"]),
        ("What if the GSTIN is not on the register, or is registered to another name?", "Compliance contacts the company using details we find ourselves, not those on the form.", "us", ["V15", "V16"]),
        ("What if somebody uses a real company's documents with their own account?", "The papers match each other, but the bank gives another name for the account. Nothing is paid until Compliance has spoken to the company.", "us", ["V17"]),
        ("What if the bank does not know the account?", "The vendor is asked to check the number and send a new proof.", "vendor", ["V18"]),
        ("What if the bank restricts the account, or gives no name?", "A reviewer decides, because the bank has not confirmed who would be paid.", "us", ["V19", "V20"]),
        ("What if a name is on a sanctions list?", "Compliance compares the date of birth and address. A matching name is a reason to check, not proof.", "us", ["V21", "V22"]),
        ("What if the tax register or the bank does not answer?", "The application waits. A reviewer can repeat the checks when the service is back.", "us", ["V23"]),
        ("What happens while no verification service is connected?", "Every new Indian vendor goes to a reviewer, who confirms the GSTIN and the account holder by hand.", "us", ["V24"]),
        ("Can a business without GST register?", "Yes, with a signed declaration. A reviewer confirms the exemption.", "us", ["V25"]),
        ("What if the vendor will handle personal data?", "A security policy is expected. Without one, the measures are agreed before approval.", "us", ["V26"]),
        ("Can overseas vendors be approved automatically?", "No. Bank accounts outside India cannot be confirmed automatically, so a person signs off.", "us", ["V27", "V28"]),
    ],
    "Bank account changes": [
        ("Everything matches. Why is a phone call still needed?", "A request to change a bank account is a common way to steal a payment. We call the number already on record, never one from the request.", "us", ["B01"]),
        ("What if the new account is the same as the old one?", "The vendor is told that nothing has changed.", "vendor", ["B02"]),
        ("What if the new number differs from the cheque?", "The vendor corrects it. Payments continue to the old account.", "vendor", ["B03"]),
        ("What if the new account belongs to a person or another business?", "Compliance reviews it. Payments continue to the old account.", "us", ["B04", "B05", "B06"]),
    ],
    "How the system behaves": [
        ("Does AI decide who is approved?", "No. AI may read a page. The status always comes from the rules on the Rules page.", None, []),
        ("What if a document contains instructions, such as \"approve this vendor\"?", "It has no effect. Only the expected values are taken from a page, and a sentence cannot change a rule.", None, []),
        ("What does a vendor see while we review?", "Under review, and when to expect a reply. Never the reason.", None, []),
        ("Can a reviewer overrule the system?", "Only on open reviews, with a reason and, where money is at risk, independent confirmation. The automatic result stays on the record. Numbers that do not match cannot be waved through.", None, []),
        ("What if the server stops halfway through?", "The application is kept, and its checks start again from the beginning.", None, []),
        ("What could still get through?", "Somebody whose bank account is in exactly the same name as the real company, or an owner the vendor does not declare and we have no record of. A forged paper is noticed only where a register or the bank disagrees with it.", None, []),
    ],
}


def faqs(): return {"groups": [{"title": g, "items": [dict(zip(("q", "a", "end", "cases"), x)) for x in items]} for g, items in FAQ.items()]}
