"""The test vendors. group: which check they exercise. star: one of the four headline edge cases for a short demo."""
PACKS = [
    ("01_clean", "Everything agrees", "A packaging company with matching papers.", "straight", "Approved", False),
    ("03_owner_named_account", "Account in the owner's name", "Looks like a mismatch. For a sole proprietor it is correct. The cheque is a scan.", "straight", "Approved", False),
    ("12_declared_family", "Owner is married to our employee", "They said so. The papers are fine, so the vendor is fine.", "straight", "Approved, with a condition", False),
    ("05_wrong_document", "Wrong document, then fixed", "The tax paper was uploaded twice. The vendor is asked for one thing.", "completeness", "Pending, vendor", True),
    ("16_gstin_typo", "GSTIN wrong, PAN right", "The PAN keeps it alive while they correct one character.", "completeness", "Pending, vendor", False),
    ("17_no_identity", "GSTIN and PAN both wrong", "Nothing valid anywhere, typed or on paper.", "completeness", "Rejected, may reapply", False),
    ("10_expired_licence", "Expired food licence", "A snack supplier with last year's licence.", "completeness", "Pending, vendor", False),
    ("07_wrong_country_format", "Wrong country format", "Says United Kingdom, gives an Indian tax number.", "completeness", "Pending, vendor", False),
    ("02_two_businesses", "Two businesses in one form", "GSTIN and PAN are both valid. They belong to different businesses.", "consistency", "Pending, vendor", True),
    ("06_company_personal_account", "Company paid personally", "A private company gives a director's own account.", "consistency", "Pending, us", False),
    ("11_finance_company", "Paid through a finance company", "They sold their invoices. An honest reason for a different name.", "consistency", "Pending, us", False),
    ("15_offshore_account", "Account in another country", "A German company with an account in Mauritius.", "consistency", "Pending, us", False),
    ("04_linked_to_blocked", "Clean papers, known account", "Every document agrees. The bank account belongs to a blocked vendor.", "credibility", "Rejected", True),
    ("08_stolen_identity", "Stolen identity", "A real company's papers, sent by someone else. Only the bank knows.", "credibility", "Pending, us", True),
    ("13_hidden_family", "Hidden link to our employee", "They said no. Our payroll has the same account.", "credibility", "Pending, us", False),
    ("14_sanctioned_owner", "Owner on a sanctions list", "The company is clean. One of its owners is not.", "credibility", "Pending, us", False),
    ("09_register_down", "Tax register is down", "A perfect vendor, and no answer from outside. Must not be approved yet.", "credibility", "Pending, us", False),
]
KEYS = {p[0] for p in PACKS}
