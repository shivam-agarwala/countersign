"""What we ask, and when. This one list drives the vendor's form, the completeness check and the correction page,
so the three can never disagree about what is required.

need:  "must"  required for this vendor
       "good"  optional, and leaving it empty never slows anyone down
A question that does not apply to this vendor is simply absent.
"""
from . import abroad, banks, identity as I
from .names import owns_account

SUPPLY = {"goods": "Goods or raw materials", "food": "Food or drink", "medical": "Medicines or medical devices", "resale": "Another company's branded goods", "services": "Professional services",
          "software": "Software or IT", "labour": "Workers at our site", "transport": "Transport or logistics", "other": "Other"}
PAYEE = {"finance": "A finance company that has purchased our invoices", "group": "A parent or group company", "other": "Another person or company"}
BANKS = banks.CHOICES
YESNO = {"yes": "Yes", "no": "No"}

# key: (step, label, help, choices). Choices None means free text, "tick" means a tick box. Order here is order on screen.
FIELDS = {
    "entity_type": ("business", "Type of business", "", I.ENTITY),
    "entity_other": ("business", "Please specify the type of business", "", None),
    "legal_name": ("business", "Legal name", "Enter it exactly as printed. Sole proprietors should enter their own full name.", None),
    "trade_name": ("business", "Trade name", "Enter this only if it is different from your legal name.", None),
    "address": ("business", "Address", "", None),
    "city": ("business", "City", "", None),
    "postcode": ("business", "PIN or postcode", "", None),
    "supply": ("business", "What will you supply?", "Some categories need a licence or certificate.", SUPPLY),
    "supply_other": ("business", "Please specify what you will supply", "", None),
    "contact_name": ("contact", "Full name", "", None),
    "email": ("contact", "Work email", "Application updates are sent here.", None),
    "phone": ("contact", "Phone number", "Include the area or country code. We use this number to confirm any change of bank account.", None),
    "sponsor": ("contact", "Name of your contact at our company", "The person who invited you to register.", None),
    "country": ("tax", "Country of tax registration", "Select the country where your business is registered for tax.", {k: v[0] for k, v in I.COUNTRIES.items()}),
    "no_tax_id": ("tax", "Are you registered for GST?", "", {"no": "Yes", "yes": "No"}),
    "tax_id": ("tax", "Tax registration number", "", None),
    "pan": ("tax", "PAN", "", None),
    "reg_number": ("tax", "Company number", "", None),
    "msme": ("tax", "Are you registered as a micro, small or medium enterprise (Udyam)?", "Micro and small enterprises are paid within the period set by law.", YESNO),
    "udyam": ("tax", "Udyam registration number", "", None),
    "treaty": ("tax", "Do you claim a reduced rate under a tax treaty with India?", "Three supporting documents are required.", YESNO),
    "bank_country": ("bank", "Country of the bank", "", I.BANK_COUNTRIES),
    "bank_country_reason": ("bank", "Reason for using a bank in another country", "Your business is registered in a different country.", None),
    "account_holder": ("bank", "Account holder name", "", None),
    "payee": ("bank", "Who does this account belong to?", "The account name is different from your legal name.", PAYEE),
    "payee_reason": ("bank", "Reason for paying this account", "", None),
    "bank_name": ("bank", "Bank", "If yours is missing, choose My bank is not listed.", BANKS),
    "bank_other": ("bank", "Name of the bank", "", None),
    "bank_branch": ("bank", "Branch name", "As printed on your cheque or passbook.", None),
    "account_number": ("bank", "Account number or IBAN", "", None),
    "bank_code": ("bank", "Bank code", "", None),
    "bank_local": ("bank", "Branch or local bank code", "", None),
    "remit_email": ("bank", "Email for payment advice", "If left blank, we use your work email.", None),
    "change_reason": ("bank", "Reason for the change", "", None),
    "owners": ("confirm", "Owners holding 25% or more", "Full names, separated by commas.", None),
    "staff_link": ("confirm", "Does any owner or close relative work for our company?", "A declared relationship does not affect your application.", YESNO),
    "staff_name": ("confirm", "Employee's name", "", None),
    "staff_relation": ("confirm", "Relationship to the owner", "", None),
    "d_true": ("confirm", "The information provided is true and complete, and I am authorised to sign for this business.", "", "tick"),
    "d_ban": ("confirm", "Neither the business nor its owners are debarred, blacklisted or subject to sanctions.", "", "tick"),
    "d_code": ("confirm", "We accept the Vendor Onboarding Policy and agree that these details may be verified with third parties.", "", "tick"),
    "sign_name": ("confirm", "Name of signatory", "", None),
    "sign_role": ("confirm", "Designation", "", None),
}
# What to enter, said under the question. (in India, elsewhere, before the country is known). How we check it is our business.
CERT = "tax registration certificate"
HINT = {
    "entity_type": ("Should match the type of business on your PAN", f"Should match your {CERT}", f"Should match your PAN, or the {CERT} of your country"),
    "legal_name": ("Should match your GST certificate, PAN card and the tax register", f"Should match your {CERT}", f"Should match your GST certificate and PAN card, or the {CERT} of your country"),
    "address": ("Should match the address on your GST certificate", f"Should match the address on your {CERT}", f"Should match your GST certificate, or the {CERT} of your country"),
    "postcode": ("Should be in the same state as your GSTIN", "Should be the postcode of the address above", "Should be the PIN or postcode of the address above"),
    "email": ("Should be a valid email address",) * 3, "tax_id": ("Should match your GST certificate and the tax register", f"Should match your {CERT}"), "pan": ("Should match your PAN card and the PAN in your GSTIN", ""),
    "udyam": ("Should match your Udyam certificate", ""), "account_holder": ("Should match your proof of account and the bank's records", "Should match your proof of account"), "account_number": ("Should match your proof of account",) * 2,
    "bank_code": ("Make sure this is the correct IFSC for your bank branch", "Make sure this is the correct code for your bank"), "owners": ("Should match the names on their identity documents",) * 2,
}
NO_GST = {"legal_name": "Should match your PAN card", "address": "Enter the full address of your business", "postcode": "Should be the PIN of the address above", "pan": "Should match your PAN card"}
STEPS = {"business": "Business details", "contact": "Contact details", "tax": "Tax details", "bank": "Bank details", "papers": "Documents", "confirm": "Review and submit"}
SECTIONS = [  # (heading, the questions under it). Every question belongs to exactly one.
    ("Business identity", "entity_type entity_other legal_name trade_name"), ("Registered address", "address city postcode"), ("Goods and services", "supply supply_other"),
    ("Primary contact", "contact_name email phone"), ("Referral", "sponsor"), ("Tax identification", "country no_tax_id tax_id pan reg_number"), ("Enterprise status", "msme udyam"), ("Tax treaty", "treaty"),
    ("Bank location", "bank_country bank_country_reason"), ("Account holder", "account_holder payee payee_reason"), ("Account details", "bank_name bank_other bank_branch account_number bank_code bank_local"), ("Payment advice", "remit_email"), ("Reason for change", "change_reason"),
    ("Ownership and interests", "owners staff_link staff_name staff_relation"), ("Declarations", "d_true d_ban d_code"), ("Authorised signatory", "sign_name sign_role")]
SECTION = {k: h for h, ks in SECTIONS for k in ks.split()}


def hint(k, f, chosen=True):
    says = HINT.get(k, ("", ""))
    if FIELDS[k][0] == "bank": return says[f["bank_country"] != "IN"]
    if not chosen: return says[-1] if len(says) == 3 else says[0]
    return NO_GST.get(k, says[0]) if home(f) and f["no_tax_id"] == "yes" else says[not home(f)]


def example(k, f):
    """A sample value, shown greyed out in an empty box."""
    if k == "tax_id": return {"IN": "27ABCDE1234F1Z5", "GB": "GB123456789", "US": "12-3456789", "DE": "DE123456789", "SG": "201912345K"}.get(f["country"], "")
    if k == "bank_code": return (f["bank_name"] if f["bank_name"] in banks.LISTED else "HDFC") + "0001234" if f["bank_country"] == "IN" else f"ABCD{f['bank_country']}2L"
    if k == "account_number" and f["bank_country"] != "IN": return abroad.account_example(f["bank_country"])
    if k == "postcode": return "411001" if home(f) else ""
    if k == "phone": return "+91 20 5550 0100" if home(f) else ""
    return {"pan": "ABCDE1234F", "udyam": "UDYAM-MH-26-0012345", "email": "name@company.com", "entity_other": "Trust, society, cooperative", "supply_other": "Packaging design, equipment on rent", "staff_relation": "Spouse, parent, sibling"}.get(k, "")


DOCS = {  # slot: (name, what counts)
    "tax": ("tax registration", "GST certificate, or VAT or tax registration in your country"),
    "pan": ("PAN document", "Copy of the PAN card"),
    "bank": ("proof of bank account", "Cancelled cheque with your name printed on it, bank letter, or first page of a bank statement"),
    "msme": ("Udyam certificate", "Udyam registration certificate"),
    "declaration": ("declaration of no GST registration", "Signed, on company letterhead"),
    "incorporation": ("incorporation certificate", "Certificate of incorporation, or trade licence where applicable"),
    "payee_letter": ("payment authorisation letter", "Signed letter naming your business and the company to be paid"),
    "licence": ("trade licence", "FSSAI licence for food. Drug licence for medicines"),
    "dealer": ("dealer authorisation", "Letter or certificate from the brand owner"),
    "labour": ("provident fund and state insurance registration", "PF and ESI registration"),
    "insurance": ("insurance certificate", "Current liability or workmen compensation policy"),
    "trc": ("tax residency certificate", "Issued by your national tax authority"),
    "form41": ("Form 41", "Formerly Form 10F"),
    "nope": ("declaration of no permanent office in India", "Signed, on company letterhead"),
    "quality": ("quality or security certificate", "ISO, SOC 2 or similar"),
    "support": ("any other supporting document", "Anything else you would like to add"),
    "extra": ("supporting document", "The document requested above"),
}


WHO = {  # who has to provide each document. Shown in the vendor policy, beside the rule in documents() that enforces it.
    "tax": "All registered businesses", "pan": "All businesses in India", "bank": "All vendors", "msme": "Micro, small and medium enterprises", "declaration": "Indian businesses not registered for GST", "incorporation": "Companies and partnerships outside India",
    "payee_letter": "Vendors paid through a finance or group company", "licence": "Suppliers of food, drink, medicines or medical devices", "dealer": "Resellers of another company's brand", "labour": "Vendors placing workers at our sites", "insurance": "Vendors placing workers at our sites",
    "trc": "Foreign vendors claiming a treaty rate", "form41": "Foreign vendors claiming a treaty rate", "nope": "Foreign vendors claiming a treaty rate", "support": "Optional"}


def home(f): return f["country"] == "IN"
def third_party(f): return bool(f["payee"]) and not owns_account(f["account_holder"], f)


def fields(f, kind="new"):
    """{field: need} for this vendor, in the order they are asked."""
    if kind == "bank_change": out = {"account_holder": "must", "bank_country": "must", "account_number": "must", "bank_code": "must", "change_reason": "must"}
    else:
        foreign, body = not home(f), f["entity_type"] in ("company", "firm")
        out = {k: "must" for k in ("country", "legal_name")} | {"trade_name": "good"} | {k: "must" for k in ("entity_type", "supply")}
        if f["entity_type"] == "other" and "entity_other" in f: out["entity_other"] = "must"
        if f["supply"] == "other" and "supply_other" in f: out["supply_other"] = "must"
        if body and foreign: out["reg_number"] = "must"
        out |= {k: "must" for k in ("address", "city", "postcode", "contact_name", "email", "phone")} | {k: "good" for k in ("sponsor",)}
        if home(f): out["no_tax_id"] = "must"
        if f["no_tax_id"] != "yes": out["tax_id"] = "must"
        if home(f): out |= {"pan": "must", "msme": "must"}
        else: out["treaty"] = "must"
        if f["msme"] == "yes": out["udyam"] = "must"
        out["account_holder"] = "must"
    if f["bank_country"] == "IN":
        out["bank_name"] = "must"
        if f["bank_name"] == "other": out |= {"bank_other": "must", "bank_branch": "must"}
    else: out["bank_other"] = "must"
    if f["account_holder"] and f["legal_name"] and not owns_account(f["account_holder"], f):
        out["payee"] = "must"
        if f["payee"] in ("group", "other"): out["payee_reason"] = "must"
    if f["bank_country"] != "IN" and "bank_local" in f: out["bank_local"] = "must" if abroad.local_needed(f["bank_country"], f["account_number"]) else "good"
    if kind != "bank_change":
        out["bank_country"] = "must"
        if f["bank_country"] != f["country"]: out["bank_country_reason"] = "must"
        out |= {"account_number": "must", "bank_code": "must", "remit_email": "good"}
        if not home(f) or body: out["owners"] = "must"
        out["staff_link"] = "must"
        if f["staff_link"] == "yes": out |= {"staff_name": "must", "staff_relation": "must"}
        out |= {k: "must" for k in ("sign_name", "sign_role", "d_true", "d_ban", "d_code")}
    return {k: out[k] for k in FIELDS if k in out}


def documents(f, kind="new"):
    """{slot: (need, why we ask this vendor)}"""
    out = {}
    if kind != "bank_change":
        if f["no_tax_id"] != "yes": out["tax"] = ("must", "Confirms your legal name and active registration.")
        if home(f): out["pan"] = ("must", "Confirms your tax identity.")
    out["bank"] = ("must", "It shows that the account belongs to your business.")
    if third_party(f) and f["payee"] in ("finance", "group"): out["payee_letter"] = ("must", "Required because payment goes to another company.")
    if kind == "bank_change": return out
    if f["msme"] == "yes": out["msme"] = ("must", "Required for registered enterprises.")
    if f["no_tax_id"] == "yes": out["declaration"] = ("must", "Required because you are not registered for GST.")
    if not home(f) and f["entity_type"] in ("company", "firm"): out["incorporation"] = ("must", "Required for companies registered outside India.")
    if f["supply"] in ("food", "medical"): out["licence"] = ("must", f"Required for suppliers of {SUPPLY[f['supply']].lower()}.")
    if f["supply"] == "resale": out["dealer"] = ("must", "Required for resellers.")
    if f["supply"] == "labour": out |= {"labour": ("must", "Required for work at our sites."), "insurance": ("must", "Required for work at our sites.")}
    if f["treaty"] == "yes": out |= {k: ("must", "Required to apply a treaty rate.") for k in ("trc", "form41", "nope")}
    out["support"] = ("good", "")
    return out


def label(k, f=None):
    """Some labels depend on the country."""
    if f and k == "tax_id": return I.COUNTRIES[f["country"]][1]
    if f and k == "reg_number": return I.COUNTRIES[f["country"]][4]
    if f and k == "bank_code": return "IFSC" if f["bank_country"] == "IN" else "SWIFT code"
    if f and k == "account_number": return "Account number" if f["bank_country"] == "IN" else abroad.account_label(f["bank_country"])
    if f and k == "bank_local": return abroad.local_label(f["bank_country"])
    if f and k == "postcode": return "PIN code" if home(f) else "Postcode"
    return FIELDS[k][1]
