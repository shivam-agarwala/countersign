"""What we ask, and when. This one list drives the vendor's form, the completeness check and the correction page,
so the three can never disagree about what is required.

need:  "must"  required for this vendor
       "good"  optional, and leaving it empty never slows anyone down
A question that does not apply to this vendor is simply absent.
"""
from . import identity as I
from .names import owns_account

SUPPLY = {"goods": "Goods or raw materials", "food": "Food or drink", "medical": "Medicines or medical devices", "resale": "Another company's branded goods", "services": "Professional services",
          "software": "Software or IT", "labour": "Workers at our site", "transport": "Transport or logistics"}
PAYEE = {"finance": "A finance company we sold our invoices to", "group": "Our parent or sister company", "other": "Someone else"}
SECURITY = {"certified": "ISO 27001 or SOC 2 certificate", "policy": "Our own written security policy", "none": "Nothing formal yet"}
YESNO = {"no": "No", "yes": "Yes"}

# key: (step, label, help, choices). Choices None means free text, "tick" means a tick box.
FIELDS = {
    "country": ("business", "Country of registration", "Decides which numbers and papers we ask for.", {k: v[0] for k, v in I.COUNTRIES.items()}),
    "legal_name": ("business", "Legal name", "Exactly as on your tax registration. For a sole proprietor, this is your own name.", None),
    "trade_name": ("business", "Trade name, if different", "The name customers know you by.", None),
    "entity_type": ("business", "Type of business", "", I.ENTITY),
    "supply": ("business", "What will you supply?", "Some goods need a licence, so this decides which papers we ask for.", SUPPLY),
    "reg_number": ("business", "Company number", "From your company register.", None),
    "address": ("business", "Registered address", "Building, street and area.", None),
    "city": ("business", "City", "", None),
    "postcode": ("business", "PIN or postcode", "", None),
    "contact_name": ("contact", "Your name", "The person we should ask if something is missing.", None),
    "email": ("contact", "Work email", "", None),
    "phone": ("contact", "Phone", "We call this number before we ever pay a changed bank account.", None),
    "website": ("contact", "Website", "", None),
    "started": ("contact", "Year the business started", "", None),
    "sponsor": ("contact", "Who at our company asked you to register?", "", None),
    "no_tax_id": ("tax", "Are you registered for GST?", "Small suppliers may not need to be. Tell us and we will handle it.", {"no": "Yes, registered", "yes": "No, not registered"}),
    "tax_id": ("tax", "Tax registration number", "", None),
    "pan": ("tax", "PAN", "10 characters. It is also our fallback if the GSTIN has a mistake in it.", None),
    "treaty": ("tax", "Do you claim a lower tax rate under a treaty with India?", "If yes, we need three tax papers before we can apply it.", YESNO),
    "msme": ("tax", "Are you registered as a micro or small enterprise?", "If yes, the law sets how quickly we must pay you.", YESNO),
    "udyam": ("tax", "Udyam number", "Starts with UDYAM.", None),
    "account_holder": ("bank", "Account holder name", "Exactly as your bank has it.", None),
    "payee": ("bank", "This name is not your business name. Whose account is it?", "Some reasons are perfectly normal. We only need to know which.", PAYEE),
    "payee_reason": ("bank", "Why should we pay them?", "One sentence is enough.", None),
    "bank_country": ("bank", "Country of the bank", "", I.BANK_COUNTRIES),
    "bank_country_reason": ("bank", "Why is the account in a different country?", "One sentence is enough.", None),
    "account_number": ("bank", "Account number or IBAN", "", None),
    "bank_code": ("bank", "Bank code", "", None),
    "remit_email": ("bank", "Email for payment advice", "Left empty, we use your work email.", None),
    "change_reason": ("bank", "Why is the account changing?", "", None),
    "owners": ("confirm", "Who owns the business?", "Everyone with a quarter or more, separated by commas.", None),
    "staff_link": ("confirm", "Does an owner or close relative work for us?", "Yes is fine. It does not count against you. It only keeps that person out of buying decisions.", YESNO),
    "staff_name": ("confirm", "Who works for us?", "", None),
    "staff_relation": ("confirm", "How are they related to you?", "", None),
    "handles_data": ("confirm", "Will you handle our customers' or staff's personal data?", "", YESNO),
    "security": ("confirm", "How do you protect data?", "", SECURITY),
    "sign_name": ("confirm", "Name of the person signing", "", None),
    "sign_role": ("confirm", "Their role", "", None),
    "d_true": ("confirm", "Everything here is true, and I may sign for this business.", "", "tick"),
    "d_ban": ("confirm", "Neither the business nor its owners are banned, blacklisted or under sanctions.", "", "tick"),
    "d_code": ("confirm", "We accept the supplier code of conduct, and you may check these details with outside services.", "", "tick"),
}
STEPS = {"business": "Your business", "contact": "Contact", "tax": "Tax", "bank": "Getting paid", "papers": "Documents", "confirm": "Confirm"}

DOCS = {  # slot: (name, what counts)
    "tax": ("tax registration", "GST certificate, or VAT or tax registration in your country"),
    "pan": ("PAN document", "PAN card copy"),
    "bank": ("proof of bank account", "Cancelled cheque, bank letter or the top of a statement"),
    "msme": ("Udyam certificate", "Shows whether you are micro, small or medium"),
    "declaration": ("declaration of no GST registration", "Signed, on your letterhead"),
    "incorporation": ("incorporation certificate", "Or a trade licence, where that is what your country issues"),
    "payee_letter": ("letter about who we pay", "Names your business and the company that should receive the money"),
    "licence": ("trade licence", "For food: FSSAI. For medicines: the drug licence"),
    "dealer": ("dealer authorisation", "From the brand you resell"),
    "labour": ("provident fund and state insurance registration", "Covers the workers you send"),
    "insurance": ("insurance certificate", "Covers work done at our site"),
    "trc": ("tax residency certificate", "From your own tax office"),
    "form41": ("Form 41", "Earlier called Form 10F"),
    "nope": ("declaration of no permanent office in India", "Signed, on your letterhead"),
    "quality": ("quality or security certificate", "ISO or similar"),
    "extra": ("supporting document", "Whatever we asked for"),
}


def home(f): return f["country"] == "IN"
def third_party(f): return bool(f["payee"]) and not owns_account(f["account_holder"], f)


def fields(f, kind="new"):
    """{field: need} for this vendor, in the order they are asked."""
    if kind == "bank_change": out = {"account_holder": "must", "bank_country": "must", "account_number": "must", "bank_code": "must", "change_reason": "must"}
    else:
        abroad, body = not home(f), f["entity_type"] in ("company", "firm")
        out = {k: "must" for k in ("country", "legal_name")} | {"trade_name": "good"} | {k: "must" for k in ("entity_type", "supply")}
        if body: out["reg_number"] = "must" if abroad else "good"
        out |= {k: "must" for k in ("address", "city", "postcode", "contact_name", "email", "phone")} | {k: "good" for k in ("website", "started", "sponsor")}
        if home(f): out["no_tax_id"] = "must"
        if f["no_tax_id"] != "yes": out["tax_id"] = "must"
        if home(f): out |= {"pan": "must", "msme": "must"}
        else: out["treaty"] = "must"
        if f["msme"] == "yes": out["udyam"] = "must"
        out["account_holder"] = "must"
    if f["account_holder"] and f["legal_name"] and not owns_account(f["account_holder"], f):
        out["payee"] = "must"
        if f["payee"] in ("group", "other"): out["payee_reason"] = "must"
    if kind != "bank_change":
        out["bank_country"] = "must"
        if f["bank_country"] != f["country"]: out["bank_country_reason"] = "must"
        out |= {"account_number": "must", "bank_code": "must", "remit_email": "good"}
        if not home(f): out["owners"] = "must"
        out["staff_link"] = "must"
        if f["staff_link"] == "yes": out |= {"staff_name": "must", "staff_relation": "must"}
        if f["supply"] in ("services", "software", "labour"):
            out["handles_data"] = "must"
            if f["handles_data"] == "yes": out["security"] = "must"
        out |= {k: "must" for k in ("sign_name", "sign_role", "d_true", "d_ban", "d_code")}
    return {k: out[k] for k in FIELDS if k in out}


def documents(f, kind="new"):
    """{slot: (need, why we ask this vendor)}"""
    out = {}
    if kind != "bank_change":
        if f["no_tax_id"] != "yes": out["tax"] = ("must", "Shows your legal name and that the registration is active.")
        if home(f): out["pan"] = ("must", "Compared with the PAN inside your GSTIN.")
    out["bank"] = ("must", "Shows the account belongs to you.")
    if third_party(f) and f["payee"] in ("finance", "group"): out["payee_letter"] = ("must", "You asked us to pay another company.")
    if kind == "bank_change": return out
    if f["msme"] == "yes": out["msme"] = ("must", "You are registered as a micro or small enterprise.")
    if f["no_tax_id"] == "yes": out["declaration"] = ("must", "You are not registered for GST.")
    if not home(f) and f["entity_type"] in ("company", "firm"): out["incorporation"] = ("must", "Your business is registered outside India.")
    if f["supply"] in ("food", "medical"): out["licence"] = ("must", f"You supply {SUPPLY[f['supply']].lower()}.")
    if f["supply"] == "resale": out["dealer"] = ("must", "You resell another company's brand.")
    if f["supply"] == "labour": out |= {"labour": ("must", "Your workers will be at our site."), "insurance": ("must", "Your workers will be at our site.")}
    if f["treaty"] == "yes": out |= {k: ("must", "You claim a lower tax rate under a treaty.") for k in ("trc", "form41", "nope")}
    out["quality"] = ("good", "Adds confidence. Never required.")
    return out


def label(k, f=None):
    """Some labels depend on the country."""
    if f and k == "tax_id": return I.COUNTRIES[f["country"]][1]
    if f and k == "reg_number": return I.COUNTRIES[f["country"]][4]
    if f and k == "bank_code": return "IFSC" if f["bank_country"] == "IN" else "SWIFT code"
    if f and k == "account_number": return "Account number" if f["bank_country"] == "IN" else "IBAN or account number"
    if f and k == "postcode": return "PIN code" if home(f) else "Postcode"
    return FIELDS[k][1]
