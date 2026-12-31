"""What the team can read about how applications are handled: the process, the rules and the questions people ask.

Every rule and answer names the test vendors that prove it. The numbers are not shown on the pages. The automated tests use
them to check that each vendor really ends the way the page says, so if a rule changes and the page does not, a test fails."""
from . import pipeline, questions as Q, rules as R, store
from .testpacks import CASES

# stage: (what the system does, what is checked, what happens if something is wrong)
STAGE = {
    "form": ("Checks the form", "Every required answer is present and looks real: tax numbers, IFSC, phone and email.", "The vendor is asked to correct it."),
    "read": ("Reads the documents", "Each file is opened, read and recognised, scans and photographs included. AI reads a page only when the built-in reader is unsure.", "The vendor is asked for the right document or a clearer copy."),
    "identity": ("Confirms the tax identity", "The PAN inside the GSTIN, the type of business and the state all agree.", "The vendor is asked which one is right. With no valid GSTIN or PAN at all, the application is rejected."),
    "compare": ("Compares the form and documents", "Names and numbers on the form match every document. Documents are in date, and the tax registration is active.", "The vendor corrects the form or sends the right document. A cancelled registration is rejected."),
    "bank": ("Checks the bank account", "The account is in the vendor's own name, matches the proof of account, and the branch exists.", "A slip goes back to the vendor. Somebody else's account goes to a reviewer."),
    "known": ("Searches our own records", "The vendor, its owners, phone and account are compared with our vendors, blocked vendors and employees.", "The PAN, tax number or account of a blocked vendor is rejected. Any other link goes to a reviewer."),
    "outside": ("Confirms with outside records", "The tax register, the bank and the sanctions lists confirm the details.", "A reviewer decides. A cancelled registration is rejected, and a slip goes back to the vendor."),
    "decide": ("Decides", "Everything found so far. With nothing open, the vendor is approved.", "The most serious finding decides: the vendor corrects it, a reviewer decides, or the application is rejected."),
}
# Why a person and not a rule. (when, why it cannot be automatic, examples)
PERSON = [
    ("Money could reach the wrong account", "A payment is hard to get back once it is sent. Somebody confirms the account by phone before the first one.", ["The bank has the account under another name", "Payment goes to a finance or parent company", "Two vendors use one account", "An existing vendor changes its account"]),
    ("A link may be innocent", "Names repeat and phones are shared. A match is a reason to look, not proof. Only a person can tell a coincidence from fraud.", ["An owner or phone also belongs to a blocked vendor", "An employee may be behind the vendor", "A name is on a sanctions list", "A rejected applicant applies again"]),
    ("Nobody outside has confirmed it", "No answer is not a yes. Approving on papers alone would trust the one thing a fraudster can prepare.", ["The tax register or the bank does not answer", "The GSTIN is not on the register", "The business has no GSTIN", "The vendor is outside India"]),
    ("The vendor is stuck", "Another automatic message will not help. A phone call will.", ["Three submissions with something still open", "A name still differs after the vendor was asked"]),
]
TEAMS = [("Procurement", "Decides when something has to be confirmed or an exception approved: a missing confirmation, a payment to another company, an overseas vendor."), ("Compliance", "Decides when there may be fraud or a conflict of interest: a different account holder, a link to a blocked vendor or an employee, a sanctions match.")]


def process(): return {"stages": [{"id": i, "group": g} | dict(zip(("title", "checks", "wrong"), STAGE[i])) for i, _, g in pipeline.STAGES], "person": [dict(zip(("when", "why", "examples"), x)) for x in PERSON], "teams": TEAMS}


# ---------------------------------------------------------------- rules. The last item of each is the test vendors that prove it.
OUTCOMES = [
    ("approved", ["Every required answer and document is present", "Every name and number agrees across the form and the documents", "The tax register, the bank and the sanctions lists confirm it"]),
    ("vendor", ["A detail or document is wrong, unclear or out of date", "The vendor can put it right without our help", "Everything is asked in one message, and all checks run again on the reply"]),
    ("us", ["Money could reach the wrong account", "There may be a link to a blocked vendor, an employee or a sanctions list", "Nobody outside could confirm the details"]),
    ("rejected", ["GSTIN and PAN are both invalid", "The tax registration is cancelled or suspended", "The PAN, tax number or bank account belongs to a blocked vendor"]),
]
PRINCIPLES = [
    ("Doubt never becomes approval", "An application is approved only when nothing is open.", ["D17", "V20"]),
    ("No answer is not a yes", "If the tax register or the bank does not reply, the application waits.", ["V23", "V24"]),
    ("Fixed rules decide, not AI", "AI may read a document. It never decides, and a value it cannot point to on the page is not used.", ["A17"]),
    ("Pay the vendor, nobody else", "The account must be in the vendor's own name. Any exception needs a signed letter and a phone call.", ["D14", "D19"]),
    ("Never tip off", "The vendor is not told what the bank's record says, or that a link to somebody was found.", ["D17", "V09"]),
    ("A person must give a reason", "Every manual decision is recorded with a name and a reason. Where money is at risk, the reviewer also confirms that it was verified independently.", ["B01", "V17"]),
]
SETTLED = [  # situation, how it ends, what we do and why
    ("GSTIN is wrong, PAN is right", "vendor", "The PAN identifies the business, so this is treated as a typing mistake.", ["C13"]),
    ("GSTIN and PAN are both invalid", "rejected", "There is no business to verify. The vendor may apply again.", ["C15"]),
    ("Name differs by one letter or one word", "vendor", "It may be a slip or another business. We ask once. If the difference remains, a reviewer decides.", ["D16"]),
    ("Only capitals, M/s, full stops or Pvt Ltd differ", "approved", "Treated as the same name.", ["A14"]),
    ("Same name, but an LLP and a private company", "us", "They are two legal entities, so the money could reach somebody else.", ["D15"]),
    ("Sole proprietor is paid in their own name", "approved", "The owner and the business are the same person in law.", ["A03"]),
    ("Owner is related to an employee and says so", "approved", "Judged on its documents. The employee takes no part in decisions about this vendor.", ["A07"]),
    ("Owner is related to an employee and does not say so", "us", "Compliance looks into the conflict of interest.", ["V09"]),
    ("Bank is not on our list", "approved", "The vendor enters the bank and branch. The IFSC must still belong to a real branch.", ["A19"]),
    ("Existing vendor changes its bank account", "us", "Always confirmed by phone, on the number already on record.", ["B01"]),
]
def expected(c): return c["waiting"] or c["status"]
def numbers(): return {c["id"]: c for c in CASES.values()}


WHY = {  # what a reviewer settles: why it cannot be decided automatically
    "sanctions": "Many people share a name. Only a person can compare the birth date and address.", "existing": "A second record could lead to paying twice.", "retry": "Only the rejected detail may have been changed.",
    "shared_account": "It may be one group of companies, or fraud.", "blocked_owner": "Names repeat, so it may be a different person.", "blocked_phone": "Phones are shared and reassigned, so this alone proves nothing.",
    "staff": "It may be a conflict of interest, or a coincidence.", "holder": "Money would go to somebody other than the vendor.", "near_name": "The vendor was asked and the difference is still there.",
    "bank_real_name": "The papers and the bank disagree about who would be paid.", "bank_blocked": "The bank does not accept payments to this account.", "bank_no_name": "Nobody has confirmed who would be paid.",
    "register_name": "Somebody may be using another company's number.", "register_missing": "The certificate may be false, or the register may be behind.", "bank_country": "Common in groups of companies, and also in fraud.",
    "third_party": "The money goes to another company, so both sides must agree to it.", "traceable": "A value was read that cannot be seen on the page.", "rounds": "Another message will not help. A phone call will.",
    "outside_off": "Nobody outside has confirmed these details yet.", "outside_down": "No answer is not a yes.", "no_gstin": "There is no register that can confirm the exemption.",
    "bank_change": "A false request to change an account is a common way to steal a payment.", "signoff": "Bank accounts outside India cannot be confirmed automatically.",
}
NEXT = {"bank_change": "Call the number already on record, never one from the request.", "signoff": "Confirm the company on its national register and the account with the vendor, then approve.", "rounds": "Call the vendor, then ask again if needed.", "near_name": "Confirm the exact name with the bank or by phone. Approve only if it is the same business."}  # decided case by case in the rules, so said here in general
FIX = [  # what goes back to the vendor, in the vendor's order
    ("On the form", {"complete", "format", "branch", "state", "identity", "entity", "same_account"}), ("With a document", {"missing_document", "wrong_document", "unreadable", "expired", "holder_missing", "paper_name", "payee_letter"}),
    ("Form and documents differ", {"tax_number", "tax_name", "pan_number", "pan_name", "bank_account_number", "bank_bank_code", "bank_holder", "msme", "near_name", "bank_invalid"})]


def rules():
    """The reasons come from the rules themselves and from the test vendor that ends in each one."""
    by = {}
    for c in CASES.values():
        if c["lead"]: by.setdefault((expected(c), c["lead"]), []).append(c["id"])
    order = list(R.WORRIES); w = lambda i: R.WORRIES[i]; ends = lambda e: sorted((i for x, i in by if x == e), key=order.index); p = store.POLICY
    return {"outcomes": OUTCOMES, "principles": [dict(zip(("title", "text", "cases"), x)) for x in PRINCIPLES], "settled": [dict(zip(("title", "end", "text", "cases"), x)) for x in SETTLED], "teams": TEAMS,
            "person": [{"title": w(i)[0], "owner": w(i)[1], "why": WHY[i], "action": NEXT.get(i) or w(i)[2], "cases": by["us", i]} for i in ends("us")],
            "vendor": [{"title": t, "items": [w(i)[0] for i in ends("vendor") if i in ids]} for t, ids in FIX],
            "documents": [{"name": Q.DOCS[s][0], "accepted": Q.DOCS[s][1], "who": x} for s, x in Q.WHO.items()],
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
        ("What if somebody types nonsense to get past the form?", "A phone number must be complete, a name must have letters, and the email domain must be able to receive email.", "vendor", ["C02"]),
        ("What if the name is typed in Hindi?", "The vendor is asked for the name in English letters, as printed on the PAN, because that is what the tax register and the bank compare with.", "vendor", ["C03"]),
        ("What if a required document is not attached?", "The form cannot be submitted without it, and the same check runs again on our side. Which documents are required depends on what they supply and where they are registered.", "vendor", ["C05", "C06", "C20", "C21", "C24"]),
        ("What if the wrong document is attached?", "The vendor is told which document arrived and which one is needed.", "vendor", ["C07"]),
        ("What if a scan cannot be read, or the file has a password?", "The vendor is asked for a clearer or unlocked copy. We never guess at what a page says.", "vendor", ["C08", "C09"]),
        ("What if a licence or registration has expired?", "The vendor is asked for the current one. Documents that expire within 30 days are accepted and noted.", "vendor", ["C10", "C11"]),
        ("What if the cheque has no name printed on it?", "It does not prove whose account it is, so another proof is requested.", "vendor", ["C12"]),
        ("What if only one of GSTIN and PAN is wrong?", "The valid one identifies the business, so this is treated as a typing mistake.", "vendor", ["C13", "C14"]),
        ("What if neither is valid?", "The application is rejected, because there is no business to verify. The vendor may apply again with a valid number.", "rejected", ["C15"]),
        ("What if the IFSC is mistyped, belongs to another bank or no longer exists?", "The IFSC is checked against the bank selected and a list of Indian branches. Old codes of merged banks are recognised, and the vendor is told which bank to look for.", "vendor", ["C16", "C17", "C18", "C19"]),
        ("Are tax and account numbers from other countries checked?", "Yes, against the format of that country. An IBAN has check digits, so a single wrong character is noticed.", "vendor", ["C22", "C23"]),
        ("What if the vendor keeps sending the wrong thing?", "After three submissions we stop asking and somebody calls them.", "us", ["C25"]),
    ],
    "The details do not agree": [
        ("What if the GSTIN and the PAN are both real but belong to two businesses?", "Characters 3 to 12 of a GSTIN are the PAN, so this shows immediately. The vendor is asked for the numbers of the business that will invoice us.", "vendor", ["D01"]),
        ("What if the vendor chooses the wrong type of business?", "The fourth character of a PAN gives the type. If it disagrees with the form, the vendor is asked.", "vendor", ["D02"]),
        ("What if the GSTIN is for one state and the address is in another?", "The vendor is asked for the GSTIN of the place they will supply from.", "vendor", ["D03"]),
        ("What if a number on the form differs from the document?", "Both values are shown to the vendor, who corrects the form or sends the right document.", "vendor", ["D04", "D08", "D10", "D11", "D12"]),
        ("What if a name is spelt slightly differently?", "Even one letter is returned to the vendor. A small difference may be a slip or may be another business, and we do not guess.", "vendor", ["D06", "D07", "D16"]),
        ("What if a document belongs to a different business?", "The vendor is told whose document it is and asked for their own.", "vendor", ["D05", "D09", "D22"]),
        ("All the papers agree, but the bank's record differs by one word. What then?", "The vendor is asked to re-enter the details carefully. They are not told what the bank's record says, because that would help somebody who is trying to deceive us.", "vendor", ["D17"]),
        ("What if the name still differs after the vendor replies?", "It goes to a reviewer, who confirms with the bank or by phone before deciding.", "us", ["D18"]),
        ("Can a company be paid into a director's personal account?", "Not automatically. A reviewer asks for an account in the company's name or for evidence.", "us", ["D13", "D14"]),
        ("Ashwell Provisions LLP and Ashwell Provisions Pvt Ltd. Are they the same?", "No. They are two legal entities, so this goes to a reviewer.", "us", ["D15"]),
        ("Can we pay a finance company or a parent company instead?", "Yes, with a signed letter that names the same company as the account, and after a phone call.", "us", ["D19"]),
        ("What if the letter names somebody else?", "The vendor is asked for a letter and an account that agree.", "vendor", ["D20"]),
        ("What if the bank account is in another country?", "Compliance assesses the reason. It is common in groups of companies, and also in fraud.", "us", ["D21"]),
        ("What if several things are wrong at once?", "The vendor receives one message with all of them.", "vendor", ["D23"]),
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
        ("Can overseas vendors be approved automatically?", "No. Bank accounts outside India cannot be confirmed automatically, so a person signs off.", "us", ["V26", "V27"]),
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
