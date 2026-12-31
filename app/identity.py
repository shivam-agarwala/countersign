"""What identity numbers say about themselves. Pure functions, no lookups.

GSTIN, 15 characters: state code (2) + PAN (10) + registration count (1) + Z + check character.
PAN, 10 characters: the 4th letter is the kind of holder (C company, F firm or LLP, P person).
So a GSTIN already contains facts that must agree with everything else the vendor sends.
"""
import re, unicodedata
from .util import squash

STATES = {"01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand", "06": "Haryana", "07": "Delhi", "08": "Rajasthan",
          "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim", "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura", "17": "Meghalaya",
          "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh", "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu",
          "27": "Maharashtra", "29": "Karnataka", "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry", "35": "Andaman and Nicobar Islands",
          "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh"}
# Which GST state codes a PIN code can belong to, by its first two digits. Border regions list every possibility, so a valid address is never refused.
_PIN = {"11": "07", "12": "06", "13": "06", "14": "03", "15": "03", "16": "03 04 06", "17": "02", "18": "01", "19": "01 38", "20": "09", "21": "09", "22": "09", "23": "09", "24": "09 05", "25": "09", "26": "05 09",
        "27": "09", "28": "09", "30": "08", "31": "08", "32": "08", "33": "08", "34": "08", "36": "24 26", "37": "24", "38": "24", "39": "24 26", "40": "27 30", "41": "27", "42": "27", "43": "27", "44": "27",
        "45": "23", "46": "23", "47": "23", "48": "23", "49": "22", "50": "36", "51": "37", "52": "37", "53": "37 34", "56": "29", "57": "29", "58": "29", "59": "29", "60": "33 34", "61": "33", "62": "33", "63": "33", "64": "33",
        "67": "32 34", "68": "32 31", "69": "32", "70": "19", "71": "19", "72": "19", "73": "19 11", "74": "19 35", "75": "21", "76": "21", "77": "21", "78": "18", "79": "12 13 14 15 16 17", "80": "10", "81": "10 20", "82": "20 10", "83": "20", "84": "10", "85": "10"}
ENTITY = {"company": "Private or public company", "firm": "Partnership or LLP", "proprietor": "Sole proprietor", "other": "Other"}
PAN_KIND = {"C": "company", "F": "firm", "P": "proprietor"}
def _plain_key(s): return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()


COUNTRIES = {  # name, what the tax number is called, pattern, the pattern in words, what the company number is called
    "IN": ("India", "GSTIN", r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]", "15 characters, such as 27ABCDE1234F1Z5", "Company number (CIN or LLPIN)"),
    "GB": ("United Kingdom", "VAT number", r"GB(\d{9}|\d{12})", "GB followed by 9 or 12 digits", "Companies House number"),
    "US": ("United States", "EIN", r"\d{9}", "9 digits, such as 12-3456789", "State registration number"),
    "AE": ("United Arab Emirates", "TRN", r"\d{15}", "15 digits", "Trade licence number"),
    "SG": ("Singapore", "UEN", r"(\d{8,9}[A-Z]|[TSR]\d{2}[A-Z]{2}\d{4}[A-Z])", "9 or 10 characters ending in a letter", "UEN"),
    "AU": ("Australia", "ABN", r"\d{11}", "11 digits", "ACN"),
    "DE": ("Germany", "VAT number", r"DE\d{9}", "DE followed by 9 digits", "Commercial register number"),
    "FR": ("France", "VAT number", r"FR[0-9A-Z]{2}\d{9}", "FR, two characters, then 9 digits", "SIREN"),
    "NL": ("Netherlands", "VAT number", r"NL\d{9}B\d{2}", "NL, 9 digits, B, then 2 digits", "KvK number"),
    "IE": ("Ireland", "VAT number", r"IE\d[0-9A-Z]\d{5}[A-Z]{1,2}", "IE followed by 8 or 9 characters", "CRO number"),
}
EU = {"DE", "FR", "NL", "IE"}
# Every other country is accepted too. We do not know the format of its tax numbers, so a reviewer checks those by hand.
_REST = """
    AF Afghanistan | AL Albania | DZ Algeria | AD Andorra | AO Angola | AG Antigua and Barbuda | AR Argentina | AM Armenia |
    AU Australia | AT Austria | AZ Azerbaijan | BS Bahamas | BH Bahrain | BD Bangladesh | BB Barbados | BY Belarus |
    BE Belgium | BZ Belize | BJ Benin | BM Bermuda | BT Bhutan | BO Bolivia | BA Bosnia and Herzegovina | BW Botswana |
    BR Brazil | VG British Virgin Islands | BN Brunei | BG Bulgaria | BF Burkina Faso | BI Burundi | KH Cambodia | CM Cameroon |
    CA Canada | CV Cape Verde | KY Cayman Islands | CF Central African Republic | TD Chad | CL Chile | CN China | CO Colombia |
    KM Comoros | CG Congo | CD Congo, Democratic Republic | CR Costa Rica | CI Côte d'Ivoire | HR Croatia | CU Cuba | CY Cyprus |
    CZ Czechia | DK Denmark | DJ Djibouti | DM Dominica | DO Dominican Republic | EC Ecuador | EG Egypt | SV El Salvador |
    GQ Equatorial Guinea | ER Eritrea | EE Estonia | SZ Eswatini | ET Ethiopia | FJ Fiji | FI Finland | FR France |
    GA Gabon | GM Gambia | GE Georgia | DE Germany | GH Ghana | GI Gibraltar | GR Greece | GD Grenada |
    GT Guatemala | GG Guernsey | GN Guinea | GW Guinea-Bissau | GY Guyana | HT Haiti | HN Honduras | HK Hong Kong |
    HU Hungary | IS Iceland | ID Indonesia | IR Iran | IQ Iraq | IE Ireland | IM Isle of Man | IL Israel |
    IT Italy | JM Jamaica | JP Japan | JE Jersey | JO Jordan | KZ Kazakhstan | KE Kenya | KI Kiribati |
    KP North Korea | KR South Korea | KW Kuwait | KG Kyrgyzstan | LA Laos | LV Latvia | LB Lebanon | LS Lesotho |
    LR Liberia | LY Libya | LI Liechtenstein | LT Lithuania | LU Luxembourg | MO Macao | MG Madagascar | MW Malawi |
    MY Malaysia | MV Maldives | ML Mali | MT Malta | MH Marshall Islands | MR Mauritania | MU Mauritius | MX Mexico |
    FM Micronesia | MD Moldova | MC Monaco | MN Mongolia | ME Montenegro | MA Morocco | MZ Mozambique | MM Myanmar |
    NA Namibia | NR Nauru | NP Nepal | NL Netherlands | NZ New Zealand | NI Nicaragua | NE Niger | NG Nigeria |
    MK North Macedonia | NO Norway | OM Oman | PK Pakistan | PW Palau | PS Palestine | PA Panama | PG Papua New Guinea |
    PY Paraguay | PE Peru | PH Philippines | PL Poland | PT Portugal | PR Puerto Rico | QA Qatar | RO Romania |
    RU Russia | RW Rwanda | KN Saint Kitts and Nevis | LC Saint Lucia | VC Saint Vincent and the Grenadines | WS Samoa | SM San Marino | ST São Tomé and Príncipe |
    SA Saudi Arabia | SN Senegal | RS Serbia | SC Seychelles | SL Sierra Leone | SG Singapore | SK Slovakia | SI Slovenia |
    SB Solomon Islands | SO Somalia | ZA South Africa | SS South Sudan | ES Spain | LK Sri Lanka | SD Sudan | SR Suriname |
    SE Sweden | CH Switzerland | SY Syria | TW Taiwan | TJ Tajikistan | TZ Tanzania | TH Thailand | TL Timor-Leste |
    TG Togo | TO Tonga | TT Trinidad and Tobago | TN Tunisia | TR Türkiye | TM Turkmenistan | TV Tuvalu | UG Uganda |
    UA Ukraine | AE United Arab Emirates | GB United Kingdom | US United States | UY Uruguay | UZ Uzbekistan | VU Vanuatu | VA Vatican City |
    VE Venezuela | VN Vietnam | YE Yemen | ZM Zambia | ZW Zimbabwe
"""
for _c in sorted((x.strip() for x in _REST.replace("\n", " ").split("|")), key=lambda x: _plain_key(x[3:])):
    COUNTRIES.setdefault(_c[:2], (_c[3:], "Tax registration number", r"[0-9A-Z]{4,20}", "4 to 20 letters and digits", "Company registration number"))
COUNTRIES = {"IN": COUNTRIES["IN"]} | dict(sorted(((k, v) for k, v in COUNTRIES.items() if k != "IN"), key=lambda x: _plain_key(x[1][0])))
BANK_COUNTRIES = {k: v[0] for k, v in COUNTRIES.items()}
_A = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin_check_char(first14):
    total = 0
    for i, ch in enumerate(first14):
        n = _A.index(ch) * (2 if i % 2 else 1); total += n // 36 + n % 36
    return _A[(36 - total % 36) % 36]


def valid_tax_id(country, value):
    """None if fine, otherwise a sentence saying what is wrong."""
    name, label, pattern, shape, _ = COUNTRIES[country]; v = squash(value)
    if not re.fullmatch(pattern, v):
        other = next((c for c in ("IN", "GB", "DE", "FR", "NL", "IE") if c != country and re.fullmatch(COUNTRIES[c][2], v)), None)
        extra = f" It has the format of {'an Indian GSTIN' if other == 'IN' else 'a ' + COUNTRIES[other][0] + ' ' + COUNTRIES[other][1]}." if other else ""
        return f"{value} is not a valid {name} {label}. It should be {shape}.{extra}"
    if country == "IN":
        if v[:2] not in STATES: return f"{value} starts with {v[:2]}, which is not a state code."
        if gstin_check_char(v[:14]) != v[14]: return f"The last character of {value} does not fit the rest, so at least one character is mistyped."
    if country == "AU":
        if sum((int(d) - (i == 0)) * w for i, (d, w) in enumerate(zip(v, (10, 1, 3, 5, 7, 9, 11, 13, 15, 17, 19)))) % 89: return f"The digits of {value} do not add up, so at least one is mistyped."
    return None


def gstin_slip(gstin, pan):
    """A wrong GSTIN beside a right PAN: say which part to look at, so the vendor does not have to guess."""
    v = squash(gstin)
    if len(v) != 15: return f"A GSTIN has 15 characters. This one has {len(v)}."
    if v[2:12] == squash(pan): return "The PAN inside it is right, so the mistake is in the first two digits or the last three characters."
    return f"Characters 3 to 12 should be your PAN, {squash(pan)}. They read {v[2:12]}."


def valid_pan(v): return bool(re.fullmatch(r"[A-Z]{3}[ABCFGHJLPT][A-Z]\d{4}[A-Z]", squash(v)))
def pan_in(gstin): return squash(gstin)[2:12]
def state_of(gstin): return STATES.get(squash(gstin)[:2])
def pin_states(pin): return [STATES[c] for c in _PIN.get(squash(pin)[:2], "").split()] if re.fullmatch(r"\d{6}", squash(pin)) else []


def valid_ifsc(v): return bool(re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", squash(v)))
def valid_swift(v): return bool(re.fullmatch(r"[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?", squash(v)))
def is_iban(v): return bool(re.match(r"[A-Z]{2}\d{2}[A-Z0-9]{8,}$", squash(v)))
def valid_iban(v): v = squash(v); return is_iban(v) and int("".join(str(_A.index(c)) for c in v[4:] + v[:4])) % 97 == 1


_WORDS = {"PVT": "PRIVATE", "LTD": "LIMITED", "CO": "COMPANY", "AND": "", "THE": "", "INCORPORATED": "INC"}
_KIND = {"PRIVATE", "LIMITED", "LLP", "INC", "LLC", "PLC", "GMBH", "BV", "SAS", "SA", "AG", "PTE", "PTY", "FZE", "FZCO", "FZ"}


def _plain(s):
    """Accents dropped, other scripts kept, everything else turned into spaces."""
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s or "")) if not "\u0300" <= c <= "\u036f").upper()
    return re.sub(r"[^A-Z0-9 \u0250-\uffff]", " ", re.sub(r"\bM/S\b\.?|\bMESSRS\b|^\s*M(?:R|RS|S|ISS)\.? (?=\S)", "", s).replace(".", "").replace("&", " "))
def name_words(s): return [w for w in (_WORDS.get(w, w) for w in _plain(s).split()) if w]
def has_latin(s): return bool(re.search(r"[A-Z].*[A-Z]", _plain(s)))
def name_key(s): return " ".join(name_words(s))
def core_name(s): return " ".join(w for w in name_words(s) if w not in _KIND)
