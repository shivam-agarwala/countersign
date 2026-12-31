"""How a bank account is identified outside India. IFSC exists only in India.

  IBAN       about 80 countries put bank, branch and account into one number with check digits. Its length is fixed per country.
  SWIFT      names the bank, and its fifth and sixth letters are the country. Needed for any payment from India.
  local code a few countries add their own bank or branch code, such as the routing number in the United States.

Lengths are from the published IBAN register."""
import re
from .util import squash

IBAN = {c: int(n) for c, n in (x.split() for x in ("AL 28, AD 24, AT 20, AZ 28, BH 22, BE 16, BA 20, BR 29, BG 22, CR 22, HR 21, CY 28, CZ 24, DK 18, DO 28, EE 20, EG 29, FI 18, FR 27, GE 22, DE 22, GI 23, GR 27, GT 28, HU 28, IS 26, IE 22, IL 23, IT 27, JO 30, KZ 20, KW 30, LV 21, LB 28, LI 21, LT 20, LU 20, MK 19, MT 31, MR 27, MU 30, MD 24, MC 27, ME 22, NL 18, NO 15, PK 24, PS 29, PL 28, PT 25, QA 29, RO 24, SM 27, LC 32, ST 25, SA 24, RS 22, SK 24, SI 19, ES 24, SE 24, CH 21, TL 23, TN 24, TR 26, AE 23, GB 22, VA 22, VG 24, UA 29, SC 31, IQ 23, BY 28, SV 28, LY 25, SD 18, BI 27, DJ 27, RU 33, SO 23, NI 28, MN 20, OM 23, YE 30, HN 28").split(", "))}
RECENT = {"BI", "BY", "DJ", "GB", "HN", "IQ", "LY", "MN", "NI", "RU", "SD", "SO", "SV", "TL", "YE"}  # an ordinary account number is accepted here too
LOCAL = {  # name, number of digits, needed?
    "US": ("Routing number (ABA)", (9,), True), "GB": ("Sort code", (6,), True), "AU": ("BSB code", (6,), True), "CA": ("Institution and transit number", (8, 9), True),
    "CN": ("CNAPS code", (12,), False), "JP": ("Bank and branch code", (7,), False), "ZA": ("Branch code", (6,), False), "BD": ("Routing number", (9,), False), "LK": ("Bank and branch code", (7,), False)}
OTHER = "Branch or local bank code"


def wants_iban(c): return c in IBAN and c not in RECENT
def local_label(c): return LOCAL.get(c, (OTHER,))[0]
def local_needed(c, account): return c in LOCAL and LOCAL[c][2] and not squash(account).startswith(c)  # a British IBAN already contains the sort code
def account_label(c): return "IBAN" if wants_iban(c) else "IBAN or account number" if c in IBAN else "CLABE" if c == "MX" else "Account number"
def account_example(c): return f"{c} and {IBAN[c] - 2} more characters" if wants_iban(c) else "18 digits" if c == "MX" else ""


def account_problem(c, name, value):
    from .identity import BANK_COUNTRIES, is_iban, valid_iban
    v = squash(value)
    if is_iban(v):
        if v[:2] != c and v[:2] in IBAN: return f"This IBAN starts with {v[:2]}, which is {BANK_COUNTRIES.get(v[:2], 'another country')}, not {name}."
        if c in IBAN and len(v) != IBAN[c]: return f"An IBAN from {name} has {IBAN[c]} characters. This one has {len(v)}."
        if c in IBAN and not valid_iban(v): return "This IBAN has a mistyped character. Its check digits do not fit."
    elif wants_iban(c): return f"Banks in {name} use an IBAN, which starts with {c} and has {IBAN[c]} characters."
    if c == "MX" and not re.fullmatch(r"\d{18}", v): return "A CLABE has 18 digits."
    return None if re.fullmatch(r"[0-9A-Z]{4,34}", v) else "Enter the account number as printed on your bank document."


def local_problem(c, value):
    v = squash(value)
    if c not in LOCAL: return None if re.fullmatch(r"[0-9A-Z]{2,15}", v) else "Enter the code as printed on your bank document."
    what, sizes, _ = LOCAL[c]
    if not v.isdigit() or len(v) not in sizes: return f"A {what[0].lower() + what[1:] if what[1:2].islower() else what} has {' or '.join(map(str, sizes))} digits."
    if c == "US" and sum(int(d) * w for d, w in zip(v, (3, 7, 1) * 3)) % 10: return "This routing number has a mistyped digit."
