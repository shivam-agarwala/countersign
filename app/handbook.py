"""What the team can read about how applications are handled: the process, the rules and the questions people ask.

Every rule and answer names the test vendors that prove it. The numbers are not shown on the pages. The automated tests use
them to check that each vendor really ends the way the page says, so if a rule changes and the page does not, a test fails."""
from . import pipeline, questions as Q, rules as R, store
from .testpacks import CASES

# stage: (what the system does, what is checked, what happens if something is wrong)
STAGE = {
    "form": ("Checks the form", "All required details are filled in, and the tax numbers, IFSC, phone number and email are valid.", "The vendor is asked to correct the details."),
    "read": ("Reads the documents", "Every uploaded file is read and identified, including scans and photographs. AI helps to read a document when the text is unclear.", "The vendor is asked to upload the correct document or a clearer copy."),
    "identity": ("Confirms the tax identity", "The PAN entered by the vendor is the same as the PAN in the GSTIN. The type of business and the state also match.", "The vendor is asked to correct the GSTIN or the PAN. If both are invalid, the application is rejected."),
    "compare": ("Compares the form and documents", "The names and numbers in the form match the documents. The documents have not expired, and the tax registration is active.", "The vendor is asked to correct the form or upload the right document, or to explain why the details are right. If the tax registration is cancelled, the application is rejected."),
    "bank": ("Checks the bank account", "The bank account is in the vendor's name and matches the proof of account. The IFSC belongs to a real branch.", "The vendor is asked to correct the details, or to give an account in the name of the business. If the name is still different, a reviewer decides."),
    "known": ("Searches our own records", "The vendor, its owners, phone number and bank account are compared with our existing vendors, blocked vendors and employees.", "If the PAN, tax number or bank account belongs to a blocked vendor, the application is rejected. A duplicate application is closed. Any other match is sent to a reviewer."),
    "outside": ("Confirms with outside records", "The tax register and the bank confirm the vendor's details, and the vendor is not on a sanctions list.", "If the name is slightly different, the vendor is asked to check it. If the details do not match or cannot be confirmed, a reviewer decides. If the tax registration is cancelled, the application is rejected."),
    "decide": ("Decides the result", "The results of all the checks are looked at together. If everything is fine, the vendor is approved.", "Depending on the problem, the application is sent back to the vendor, sent to a reviewer or rejected."),
}
# When a reviewer decides. (situation, reason, examples)
PERSON = [
    ("The payment could go to the wrong account", "Once a payment is made, it is difficult to recover. A reviewer confirms the bank account by phone before the first payment.", ["The bank has the account under another name", "The payment goes to a finance company or parent company", "Two vendors use the same bank account", "An existing vendor changes its bank account"]),
    ("The details match a blocked vendor, an employee or a sanctions list", "Two people can have the same name, and one office can share a phone number. For example, an owner named Harish Moorthy may not be the Harish Moorthy who owned a blocked company. A reviewer confirms this before a decision is made.", ["An owner or phone number matches a blocked vendor", "The bank account or phone number belongs to an employee", "A name is on a sanctions list", "A rejected vendor applies again"]),
    ("The details could not be confirmed with outside records", "A vendor is approved only when we are sure about the details. If we do not have confirmation from the tax register or the bank, a reviewer verifies the details first, so that payments are not made wrongly.", ["The tax register or the bank does not respond after three attempts", "The GSTIN is not found on the tax register", "The vendor is outside India"]),
    ("The vendor is unable to complete the application", "If the vendor cannot provide the required details or documents after repeated submissions, a reviewer calls them to understand the problem and help them complete the application.", ["Something is still missing or incorrect after three submissions", "The name is still different after the vendor was asked to correct it"]),
]
TEAMS = [("Procurement", "Handles applications where a detail has to be confirmed. Examples are an overseas vendor, a change of bank account, or a payment to a finance company."), ("Compliance", "Handles applications where there is a risk of fraud or a conflict of interest. Examples are a bank account in another name, or a match with a blocked vendor, an employee or a sanctions list.")]


def process(): return {"stages": [{"id": i, "group": g} | dict(zip(("title", "checks", "wrong"), STAGE[i])) for i, _, g in pipeline.STAGES], "person": [dict(zip(("when", "why", "examples"), x)) for x in PERSON], "teams": TEAMS}


# ---------------------------------------------------------------- rules. The last item of each is the test vendors that prove it.
OUTCOMES = [
    ("approved", ["All required details and documents are provided", "The details match across the form and all the documents", "The tax register and the bank confirm the details"]),
    ("vendor", ["A detail or document is missing, incorrect or expired", "The vendor can correct it on their own", "All corrections are requested in one message"]),
    ("us", ["The payment could go to the wrong account", "The details match a blocked vendor, an employee or a sanctions list", "The details could not be confirmed with outside records"]),
    ("rejected", ["The GSTIN and the PAN are both invalid", "The tax registration is cancelled or suspended", "The PAN, tax number or bank account belongs to a blocked vendor", "The same business already has an open application"]),
]
PRINCIPLES = [
    ("Approval", "An application is approved only when all the details are confirmed.", ["D17", "V20"]),
    ("Confirmation from outside records", "If the tax register or the bank does not respond, the system tries again. The application is not approved until the details are confirmed.", ["V23", "V24"]),
    ("Verification", "Every application is verified using the same fixed set of rules. These rules are listed on this page and in the FAQs.", ["A17"]),
    ("Payments", "The bank account must be in the vendor's name. Payment to a finance company or parent company needs a signed letter and confirmation by phone.", ["D14", "D19"]),
    ("Information shared with the vendor", "The vendor is told what to correct. Details from the bank's records, or a match with another vendor or an employee, are not shared with them.", ["D17", "V09"]),
    ("Reviewer decisions", "The reviewer gives a reason for every decision, and it is saved with the application. If a payment could be at risk, the reviewer also confirms that the details were verified separately.", ["B01", "V17"]),
]
EDGES = [  # situation, how it ends, how it is handled, and the test vendors that prove it. Shown in four groups, by result
    ("Business has changed its name, and the PAN card and bank still show the earlier name", "approved", "The vendor attaches the name change certificate. The tax register shows the new name and the PAN record shows the earlier one, for the same PAN, so the change is confirmed.", ["D09"]),
    ("Small business is not registered for GST", "approved", "The form asks for a signed declaration in place of the GST certificate. The PAN record and the bank confirm the vendor.", ["V25"]),
    ("Sole proprietor is paid into a personal account", "approved", "The owner and the business are the same person in law, so the account is accepted.", ["A03"]),
    ("Existing vendor registers from another state", "approved", "The PAN is the same and the GSTIN is new, so it is added as a second registration and not treated as a duplicate.", ["A06"]),
    ("Owner is related to our employee and has declared it", "approved", "The application is decided on its documents, and the employee is kept out of decisions about this vendor.", ["A07"]),
    ("Tax register or bank does not respond", "approved", "The system tries again by itself, and approves only after the details are confirmed.", ["V23"]),
    ("Documents are uploaded in the wrong places, or all in one file", "approved", "Each page is identified from its contents and placed under the correct heading.", ["A05", "A18"]),
    ("Bank document has an unfamiliar layout", "approved", "AI reads the document, and every value it reads must be found on the page.", ["A17"]),
    ("Company gives a director's personal account", "vendor", "The company and the director are separate in law. The vendor is asked for an account in the company's name.", ["D14"]),
    ("Private company gives the account of an LLP with the same name", "vendor", "They are two different legal entities. The vendor is asked for the private company's own account.", ["D15"]),
    ("Name differs by one letter or one word", "vendor", "The vendor is asked to correct the name, or to explain it with proof.", ["D06", "D16", "D17"]),
    ("Business says it changed its name, but the certificate does not show it", "vendor", "The vendor is asked for a document that shows both names.", ["D13"]),
    ("GSTIN and PAN are both valid, but belong to two businesses", "vendor", "A GSTIN contains the PAN of its owner, so the difference is found immediately. The vendor is asked for the correct number.", ["D01"]),
    ("Real company's documents with someone else's bank account", "us", "All the documents agree, but the bank shows another name. Compliance contacts the company before any payment is made.", ["V17"]),
    ("Existing vendor asks to change its bank account", "us", "This is a common type of fraud. The change is confirmed on the phone number already on record.", ["B01"]),
    ("Owner is related to our employee and has not declared it", "us", "The bank account matches our staff records. Compliance checks for a conflict of interest.", ["V09", "V11"]),
    ("Only the owner's name or the phone number matches a blocked vendor", "us", "Two people can have the same name, so Compliance confirms the match before a decision is made.", ["V03", "V04"]),
    ("Blocked vendor applies again under a new name", "rejected", "The PAN or the bank account is the same as the blocked vendor's. The vendor is not told the reason.", ["V01", "V02"]),
    ("GST certificate says active, but the registration is cancelled", "rejected", "The tax register is more up to date than the certificate, so the register is followed.", ["V14"]),
    ("Same business applies twice", "rejected", "The second application is closed as a duplicate, and the vendor continues with the first one.", ["V06"]),
]
def expected(c): return c["waiting"] or c["status"]
def numbers(): return {c["id"]: c for c in CASES.values()}


WHY = {  # why a reviewer is needed for each reason
    "sanctions": "Many people share the same name. The date of birth and address have to be compared.", "existing": "A second record for the same vendor could lead to a double payment.", "retry": "The vendor may have changed only the detail that was rejected earlier.",
    "shared_account": "The two vendors may belong to the same group, or it may be fraud.", "blocked_owner": "It may be a different person with the same name.", "blocked_phone": "The phone number may be shared, or may have belonged to someone else earlier.",
    "staff": "There may be a conflict of interest that was not declared.", "holder": "The payment would go to someone other than the vendor.", "near_name": "The vendor was asked to correct the name, and it is still different.",
    "bank_real_name": "The proof of account shows one name and the bank's records show another.", "bank_blocked": "The bank does not accept payments to this account.", "bank_no_name": "The bank could not confirm who owns the account.",
    "register_name": "The vendor may be using the tax number of another company.", "register_missing": "The certificate may be false, or the tax register may not be updated yet.", "bank_country": "Some groups of companies do this for a valid reason, but it is also a common sign of fraud.",
    "third_party": "The payment goes to another company, so the arrangement has to be confirmed.", "traceable": "A value was read that could not be found on the document.", "rounds": "The vendor could not complete the application after three submissions and may need help.",
    "outside_off": "The details have not been confirmed with the tax register or the bank.", "outside_down": "The service did not respond after three attempts, so the details are not confirmed.",
    "bank_change": "Fraudsters often send a false request to change a vendor's bank account.", "renamed": "The certificate shows both names, but the PAN record does not confirm the earlier one.", "name_proof": "The vendor was asked for proof of the earlier name, and the document still does not show it.", "explained": "The vendor has explained a difference, and the explanation has to be confirmed.", "twin": "The bank account or the email is different from the first application, so one of them may not be genuine.", "signoff": "Bank accounts outside India cannot be confirmed automatically.",
}
NEXT = {"bank_change": "Call the vendor on the phone number already on record. Do not use a number given in the request.", "signoff": "Confirm the company on its national register and the account with the vendor, then approve.", "rounds": "Call the vendor to understand the problem, and ask for the details again if needed.", "near_name": "Confirm the exact name with the bank or by phone. Approve only if it is the same business."}  # decided case by case in the rules, so said here in general
LATER = {"explained", "name_proof", "renamed", "outside_down", "twin"}  # reasons that reach a reviewer only after the vendor or the system has tried
FIX = [  # what goes back to the vendor, in the vendor's order
    ("On the form", {"complete", "format", "branch", "state", "identity", "entity", "same_account"}), ("With a document", {"missing_document", "wrong_document", "unreadable", "expired", "holder_missing", "paper_name", "payee_letter"}),
    ("Form and documents differ", {"tax_number", "tax_name", "pan_number", "pan_name", "bank_account_number", "bank_bank_code", "bank_holder", "msme", "near_name", "bank_invalid", "holder", "name_proof"})]


def rules():
    """The reasons come from the rules themselves and from the test vendor that ends in each one."""
    by = {}
    for c in CASES.values():
        if c["lead"]: by.setdefault((expected(c), c["lead"]), []).append(c["id"])
    keys = {c["id"]: k for k, c in CASES.items()}; order = list(R.WORRIES); w = lambda i: R.WORRIES[i]; ends = lambda e: sorted((i for x, i in by if x == e), key=order.index); p = store.POLICY
    return {"outcomes": OUTCOMES, "principles": [dict(zip(("title", "text", "cases"), x)) for x in PRINCIPLES], "edges": [dict(zip(("title", "end", "text", "cases"), x)) | {"tests": [{"id": i, "key": keys[i]} for i in x[3]]} for x in EDGES], "teams": TEAMS,
            "person": [{"title": w(i)[0], "owner": w(i)[1], "why": WHY[i], "action": NEXT.get(i) or w(i)[2], "cases": by.get(("us", i), [])} for i in sorted({*ends("us"), *LATER}, key=order.index)],
            "vendor": [{"title": t, "items": [w(i)[0] for i in ends("vendor") if i in ids]} for t, ids in FIX],
            "documents": [{"name": Q.DOCS[s][0], "accepted": Q.DOCS[s][1], "who": x} for s, x in Q.WHO.items()],
            "limits": [("Submissions before we call the vendor", p["max_rounds"]), ("Reminder to the vendor", f"after {p['remind_after_days']} days"), ("Our reply when under review", f"within {p['review_days']} working days"), ("Pages per file", p["max_pages"]), ("File size", "10 MB")]}


# ---------------------------------------------------------------- questions: (question, answer, how it ends, test vendors)
FAQ = {
    "Approved without a reviewer": [
        ("When is a vendor approved without a reviewer?", "When all the required details and documents are provided, the details match across the form and the documents, and the tax register and the bank confirm them.", "approved", ["A01", "A02"]),
        ("What if a document is a photo, tilted, sideways or upside down?", "It is turned upright and read like any other page.", "approved", ["A04", "A16"]),
        ("What if files are under the wrong headings, or all in one file?", "Every page is identified from its contents and placed under the correct heading.", "approved", ["A05", "A18"]),
        ("Certificates and bank papers all look different. Does that matter?", "The usual layouts of GST certificates, PAN cards, cheques, statements and bank letters are read, including details written inside a paragraph.", "approved", ["A13", "A15"]),
        ("What if a document has an unfamiliar layout?", "AI is used to read it, and every value has to be found on the page. If the AI reader is not available, the vendor is asked for another document.", "approved", ["A17"]),
        ("What about a long statement, or an account number printed with extra zeros?", "Files of up to 25 pages are read. Zeros in front of an account number are ignored when comparing.", "approved", ["A14"]),
        ("Can a sole proprietor be paid in their own name?", "Yes. The owner and the business are the same person in law. If the business is a micro or small enterprise, the legal payment period is added as a condition.", "approved", ["A03"]),
        ("The owner is related to one of our employees. Is that a problem?", "Not when it is declared. The application is judged on its documents, and the employee is kept out of decisions about this vendor.", "approved", ["A07"]),
        ("An existing vendor registers again for another state. Is that a duplicate?", "No. The PAN is the same and the GSTIN is new, which is how a business registers in a second state.", "approved", ["A06"]),
        ("Do all vendors send the same documents?", "No. A reseller adds the dealer authorisation, a labour contractor adds PF, ESI and insurance, and a registered enterprise adds the Udyam certificate.", "approved", ["A08", "A09", "A10"]),
        ("What if a vendor adds an extra document, or it is out of date?", "It is kept for the reviewer and does not affect the decision. Only required documents must be in date.", "approved", ["A11"]),
        ("A file was saved with photo editing software. Is it treated as forged?", "No. Many businesses use such software to crop or resize a file. It is noted on the application, and the details are confirmed with outside records.", "approved", ["A12"]),
        ("What if the vendor's bank is not on our list?", "The vendor enters the bank and branch by name. The IFSC must still belong to a real branch.", "approved", ["A19"]),
    ],
    "Something is missing or invalid": [
        ("What if required answers or declarations are left out?", "The form cannot be submitted without them. The same check runs again on our side, so an incomplete application is never approved.", "vendor", ["C01", "C04"]),
        ("What if someone enters false details to complete the form?", "A phone number must be complete, a name must have letters, and the email domain must be able to receive email.", "vendor", ["C02"]),
        ("What if the name is typed in Hindi?", "The vendor is asked for the name in English letters, as printed on the PAN, because that is what the tax register and the bank compare with.", "vendor", ["C03"]),
        ("What if a required document is not attached?", "The form cannot be submitted without it, and the same check runs again on our side. Which documents are required depends on what they supply and where they are registered.", "vendor", ["C05", "C06", "C20", "C21", "C24"]),
        ("What if the wrong document is attached?", "The vendor is told which document arrived and which one is needed.", "vendor", ["C07"]),
        ("What if a scan cannot be read, or the file has a password?", "The vendor is asked for a clearer copy, or a file without a password.", "vendor", ["C08", "C09"]),
        ("What if a licence or registration has expired?", "The vendor is asked for the current one. Documents that expire within 30 days are accepted and noted.", "vendor", ["C10", "C11"]),
        ("What if the cheque has no name printed on it?", "The cheque does not show who owns the account, so the vendor is asked for another proof of account.", "vendor", ["C12"]),
        ("What if only one of GSTIN and PAN is wrong?", "The valid one identifies the business, so this is treated as a typing mistake.", "vendor", ["C13", "C14"]),
        ("What if neither is valid?", "The application is rejected, because there is no business to verify. The vendor may apply again with a valid number.", "rejected", ["C15"]),
        ("What if the IFSC is mistyped, belongs to another bank or no longer exists?", "The IFSC is checked against the bank selected and a list of Indian branches. Old codes of merged banks are recognised, and the vendor is told which bank to look for.", "vendor", ["C16", "C17", "C18", "C19"]),
        ("Are tax and account numbers from other countries checked?", "Yes, against the format of that country. An IBAN has check digits, so a single wrong character is noticed.", "vendor", ["C22", "C23"]),
        ("What if the vendor sends the wrong details repeatedly?", "After three submissions, a reviewer calls the vendor to help them complete the application.", "us", ["C25"]),
    ],
    "The details do not agree": [
        ("What if the GSTIN and the PAN are both real but belong to two businesses?", "Characters 3 to 12 of a GSTIN are the PAN, so the difference is found immediately. The vendor is asked for the numbers of the business that will invoice us.", "vendor", ["D01"]),
        ("What if the vendor chooses the wrong type of business?", "The fourth character of a PAN gives the type. If it disagrees with the form, the vendor is asked.", "vendor", ["D02"]),
        ("What if the GSTIN is for one state and the address is in another?", "The vendor is asked for the GSTIN of the place they will supply from.", "vendor", ["D03"]),
        ("What if a number on the form differs from the document?", "Both values are shown to the vendor, who corrects the form or sends the right document.", "vendor", ["D04", "D08", "D10", "D11", "D12"]),
        ("What if a name is spelt slightly differently?", "The vendor is asked to correct it, even if only one letter is different. It may be a typing mistake, or it may be a different business.", "vendor", ["D06", "D07", "D16"]),
        ("What if a document belongs to a different business?", "The vendor is told whose document it is and asked for their own.", "vendor", ["D05", "D22"]),
        ("What if the documents match, but the name in the bank's records is slightly different?", "The vendor is asked to re-enter the details carefully. They are not told which name the bank has, because this could help someone who is attempting fraud.", "vendor", ["D17"]),
        ("What if the vendor's details are right and an old document is wrong?", "The vendor can say so, give the reason and attach proof. If the business changed its name and the certificate shows both names, documents in the earlier name are accepted. The application is approved if the tax register shows the new name and the PAN record shows the earlier one.", "approved", ["D09"]),
        ("What if the vendor says the name changed but cannot prove it?", "The vendor is asked for a document that shows both names. If the second document does not show them either, a reviewer decides.", "vendor", ["D13"]),
        ("What if the name still differs after the vendor replies?", "It goes to a reviewer, who confirms with the bank or by phone before deciding.", "us", ["D18"]),
        ("Can a company be paid into a director's personal account?", "No. The vendor is asked for an account in the company's name.", "vendor", ["D14"]),
        ("Ashwell Provisions LLP and Ashwell Provisions Pvt Ltd. Are they the same?", "No. They are two legal entities, so the vendor is asked for an account of the company that applied.", "vendor", ["D15"]),
        ("Can we pay a finance company or a parent company instead?", "Yes, with a signed letter that names the same company as the account, and after a phone call.", "us", ["D19"]),
        ("What if the letter names somebody else?", "The vendor is asked for a letter and an account that agree.", "vendor", ["D20"]),
        ("What if the bank account is in another country?", "Compliance assesses the reason. It is common in groups of companies, and also in fraud.", "us", ["D21"]),
        ("What if several things are wrong at once?", "The vendor receives one message with all of them.", "vendor", ["D23"]),
    ],
    "The documents match, but the records do not": [
        ("What if a blocked vendor comes back under a new name?", "If the PAN, the tax number or the bank account is the same, the application is rejected. The reason stays with Compliance.", "rejected", ["V01", "V02"]),
        ("What if only the phone or an owner is the same as a blocked vendor?", "Compliance reviews it. Two people can have the same name and phone numbers can be shared, so this has to be confirmed.", "us", ["V03", "V04"]),
        ("What if a rejected vendor applies again?", "Compliance compares it with the earlier application, even if the bank account has changed.", "us", ["V05"]),
        ("What if the same business applies twice?", "If the tax number, bank account and email are the same, the second application is closed and the vendor continues with the first. If the bank account or the email is different, a reviewer finds out which one is genuine.", "rejected", ["V06"]),
        ("What if the business is already our vendor?", "No second record is created. If the bank account differs, it is handled as a bank account change.", "us", ["V07"]),
        ("What if two vendors use the same bank account?", "Compliance establishes how they are connected before either is paid there.", "us", ["V08"]),
        ("How do we notice an employee behind a vendor?", "Accounts, phone numbers and names are compared with staff records. A link that was not declared goes to Compliance.", "us", ["V09", "V10", "V11", "V12"]),
        ("What if the GST registration is cancelled?", "The application is rejected, even if the certificate still says active. The tax register is more up to date than the certificate.", "rejected", ["V13", "V14"]),
        ("What if the GSTIN is not on the register, or is registered to another name?", "Compliance contacts the company using details we find ourselves, not those on the form.", "us", ["V15", "V16"]),
        ("What if someone uses a real company's documents with their own bank account?", "The documents match each other, but the bank has the account under a different name. No payment is made until Compliance has contacted the company.", "us", ["V17"]),
        ("What if the bank does not know the account?", "The vendor is asked to check the number and send a new proof.", "vendor", ["V18"]),
        ("What if the bank restricts the account, or gives no name?", "A reviewer decides, because the bank has not confirmed who would be paid.", "us", ["V19", "V20"]),
        ("What if a name is on a sanctions list?", "Compliance compares the date of birth and address. Many people share the same name, so a match has to be confirmed.", "us", ["V21", "V22"]),
        ("What if the tax register or the bank does not answer?", "The system tries up to three times. If there is still no answer, a reviewer runs the checks again when the service is available. An application is never approved without confirmation.", "approved", ["V23"]),
        ("What happens while no verification service is connected?", "Every new Indian vendor goes to a reviewer, who confirms the GSTIN and the account holder by hand.", "us", ["V24"]),
        ("Can a business without GST register?", "Yes, with a signed declaration. The PAN record is checked in place of the tax register.", "approved", ["V25"]),
        ("Can overseas vendors be approved automatically?", "No. Bank accounts outside India cannot be confirmed automatically, so a reviewer gives the final approval.", "us", ["V26", "V27"]),
    ],
    "Bank account changes": [
        ("Everything matches. Why is a phone call still needed?", "A request to change a bank account is a common type of fraud. We call the phone number already on record, and not a number given in the request.", "us", ["B01"]),
        ("What if the new account is the same as the old one?", "The vendor is told that nothing has changed.", "vendor", ["B02"]),
        ("What if the new number differs from the cheque?", "The vendor corrects it. Payments continue to the old account.", "vendor", ["B03"]),
        ("What if the new account belongs to a person or another business?", "Compliance reviews it. Payments continue to the old account.", "us", ["B04", "B05", "B06"]),
    ],
    "How the system behaves": [
        ("What if two open applications have the same bank account?", "The second one goes to Compliance, who finds out how the two businesses are connected.", None, []),
        ("Does AI decide who is approved?", "No. AI only helps to read documents. The decision is made by the fixed set of rules on the Rules page.", None, []),
        ("What if a document contains instructions, such as \"approve this vendor\"?", "It has no effect. Only the required details, such as the name and account number, are taken from a document.", None, []),
        ("What does a vendor see while we review?", "The vendor sees that the application is under review and when to expect a reply. The reason is not shared.", None, []),
        ("Can a reviewer overrule the system?", "A reviewer can decide any application that is under review, and has to give a reason. The original result stays on record. If two numbers do not match, the vendor has to correct them first.", None, []),
        ("What if the server stops halfway through?", "The application is kept, and its checks start again from the beginning.", None, []),
        ("What are the limits of these checks?", "The checks cannot find an owner whom the vendor has not declared and who is not in our records. A forged document is found only when its details do not match the tax register or the bank. A bank account opened in exactly the same name as a real company would also pass.", None, []),
    ],
}


def faqs(): return {"groups": [{"title": g, "items": [dict(zip(("q", "a", "end", "cases"), x)) for x in items]} for g, items in FAQ.items()]}
