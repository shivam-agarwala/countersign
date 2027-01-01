"""Builds the sample submissions: one JSON form plus PDFs per vendor.
Every document is a plain made-up layout, marked fictional, and does not copy any official form."""
import io, json, random, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PIL import Image, ImageFilter
import pypdfium2 as pdfium
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor, black
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from app.identity import gstin_check_char, _A
from app import banks

OUT = Path(__file__).resolve().parent.parent / "samples"; W, H = A4


def gstin(state, pan): s = f"{state}{pan}1Z"; return s + gstin_check_char(s)


REGISTRY = {}


def register(v, bank_name=None, status="Active", more=(), tax_name=None, bank=None, known=True, **extra):
    """What the outside world would say about this made-up vendor."""
    main = {"account": v["account_number"], "name": None if bank_name == "" else (bank_name or v["account_holder"]).upper()} | (bank or {})
    REGISTRY[v["tax_id"] or v["pan"]] = ({} if not known else {"tax": {"state": "found", "legal_name": tax_name or v["legal_name"], "trade_name": v["trade_name"], "status": status}} if v["tax_id"] else {"pan": {"state": "found", "legal_name": v["legal_name"]}}) | {"banks": [main] + [{"account": n, "name": m.upper()} for n, m in more]} | extra


def sheet(path, title, rows, sub="", size=(W, H), closing=None, producer=None, lock=None):
    w, h = size; c = canvas.Canvas(str(path), pagesize=size, invariant=1, encrypt=lock)
    if producer: c.setProducer(producer)
    c.setFillColor(HexColor("#eef1f5")); c.rect(0, h - 26, w, 26, stroke=0, fill=1)
    c.setFillColor(HexColor("#55617a")); c.setFont("Helvetica", 8.5); c.drawString(40, h - 17, "Fictional test document. Not issued by any authority or bank.")
    c.setFillColor(black); c.setFont("Helvetica-Bold", 17); c.drawString(40, h - 66, title)
    c.setFont("Helvetica", 9.5); c.drawString(40, h - 82, sub)
    y = h - 122
    for k, v in rows:
        c.setFont("Helvetica", 10); c.setFillColor(HexColor("#55617a")); c.drawString(40, y, k)
        c.setFont("Helvetica-Bold", 11); c.setFillColor(black); c.drawString(215, y, v)
        c.setStrokeColor(HexColor("#d5dbe3")); c.line(40, y - 9, w - 40, y - 9); y -= 29
    if closing: c.setFont("Helvetica-Oblique", 10); c.drawRightString(w - 40, 46, closing)
    c.save()


def tax(p, v, name=None, status="Active", kind=None):
    sheet(p, "GST registration details", [("Registration number", v["tax_id"]), ("Legal name", name or v["legal_name"]), ("Trade name", v["trade_name"] or v["legal_name"]),
          ("Constitution of business", kind or {"company": "Private Limited Company", "firm": "Partnership or LLP", "proprietor": "Proprietorship"}[v["entity_type"]]),
          ("Principal place", f"{v['address']}, {v['city']} {v['postcode']}"), ("Registration status", status)], "Goods and services tax")


def pan(p, v, lock=None): sheet(p, "Permanent Account Number details", [("PAN", v["pan"]), ("Name", v["legal_name"])], "Income tax", (W, 320), lock=lock)


def cheque(p, v, producer=None):
    c_rows = [("Account holder", v["account_holder"].upper()), ("Account number", v["account_number"]), ("IFSC" if v["bank_country"] == "IN" else "SWIFT", v["bank_code"])]
    sheet(p, "Cancelled cheque", c_rows, "Pay ____________________  CANCELLED  ____________________", (W, 330), "Authorised signatory", producer)


def layout(p, items, size=(W, H), pages=1):
    """Text placed the way real papers place it: unlabelled names, numbered rows, values under labels."""
    c = canvas.Canvas(str(p), pagesize=size, invariant=1)
    for n in range(pages):
        c.setFont("Helvetica", 7); c.setFillColor(HexColor("#55617a")); c.drawString(30, size[1] - 12, "Fictional test document. Not issued by any authority or bank."); c.setFillColor(black)
        for x, y, t, *s in items if n == 0 else [(30, 60 + 15 * i, f"{i + 1:02d}/11/26", 9) for i in range(30)] + [(110, 60 + 15 * i, f"NEFT TRANSFER {n}{i:02d}", 9) for i in range(30)] + [(430, 60 + 15 * i, f"{(n * 37 + i * 911) % 9000 + 500}.00", 9) for i in range(30)]:
            c.setFont("Helvetica", s[0] if s else 10); c.drawString(x, size[1] - y, t)
        c.showPage()
    c.save()


def gst_form(p, v, until="Not Applicable"):
    rows = [("Legal Name", [v["legal_name"].upper()]), ("Trade Name, if any", [v["trade_name"]]), ("Additional trade names, if any", []), ("Constitution of Business", ["Private Limited Company"]), ("Address of Principal Place of", [v["address"], f"{v['city']}, {v['postcode']}"]), ("Date of Liability", ["01/07/2019"])]
    items = [(230, 50, "Goods and Services Tax", 12), (215, 80, "Registration Certificate", 13), (150, 115, f"Registration Number :{v['tax_id']}", 12)]
    for i, (k, vals) in enumerate(rows): y = 160 + i * 34; items += [(40, y, f"{i + 1}."), (70, y, k)] + [(290, y + j * 13, t) for j, t in enumerate(vals)] + ([(70, y + 13, "Business")] if "Place" in k else [])
    items += [(40, 364, "7."), (70, 364, "Period of Validity"), (290, 364, "From"), (330, 364, "01/07/2019"), (410, 364, "To"), (440, 364, until), (40, 398, "8."), (70, 398, "Type of Registration"), (290, 398, "Regular")]
    layout(p, items)


def pan_card(p, v, name=None): layout(p, [(30, 40, "INCOME TAX DEPARTMENT", 11), (290, 40, "GOVT. OF INDIA", 11), (30, 75, (name or v["legal_name"]).upper(), 11), (30, 105, "01/07/2019"), (30, 135, "Permanent Account Number", 9), (30, 155, v["pan"], 13)], (420, 220))
def leaf(p, v, name=True): layout(p, [(20, 30, "TEST BANK LTD", 12), (20, 45, "Main Branch"), (20, 60, f"RTGS / NEFT IFSC : {v['bank_code']}", 8), (20, 90, "Pay"), (440, 90, "or Bearer"), (20, 115, "Rupees"), (200, 125, "CANCELLED", 20), (20, 155, "A/c No."), (75, 155, v["account_number"], 12), (20, 185, "Payable at par at all branches", 8)] + ([(320, 155, "For " + v["account_holder"].upper(), 9)] if name else []) + [(400, 200, "Authorised signatory", 8)], (560, 250))
def statement(p, v, pages=1): layout(p, [(30, 40, "TEST BANK LTD", 12), (30, 75, "Account Name"), (140, 75, ": M/S. " + v["account_holder"].upper()), (30, 90, "Address"), (140, 90, f": {v['address']}, {v['city']}"), (30, 105, "Account Number"), (140, 105, f": 0000{v['account_number']}"), (30, 120, "IFS Code"), (140, 120, f": {v['bank_code']}"), (30, 150, "Account Statement from 1 Nov 2026 to 30 Nov 2026"), (30, 180, "Date"), (110, 180, "Narration"), (430, 180, "Amount"), (30, 200, "02/11/26"), (110, 200, "INSURANCE PREMIUM"), (430, 200, "4,500.00")], pages=pages)
def bank_letter(p, v): layout(p, [(30, 40, "TEST BANK LTD", 12), (30, 80, "To whomsoever it may concern"), (30, 115, f"This is to certify that M/s {v['account_holder']} is maintaining"), (30, 130, f"a current account bearing number {v['account_number']} with this branch,"), (30, 145, f"IFSC {v['bank_code']}. The account is active."), (30, 210, "Branch Manager")], (W, 260))


def welcome(p, v): layout(p, [(40, 50, "Welcome to business banking", 14), (40, 95, f"Dear {v['contact_name']}, the new current account is open and ready to use."), (40, 125, f"It is held by {v['account_holder']} and you can share these"), (40, 140, "details with anyone who needs to pay you:"), (60, 170, " ".join(v["account_number"][i:i + 4] for i in range(0, len(v["account_number"]), 4)), 13), (60, 190, v["bank_code"], 13), (40, 225, "We look forward to working with you.")], (W, 300))


def turned(p, quarters):
    """The same page as a photograph taken sideways or upside down."""
    d = pdfium.PdfDocument(str(p)); img = d[0].render(scale=2).to_pil().convert("RGB").rotate(90 * quarters, expand=True); d.close()
    b = io.BytesIO(); img.save(b, "JPEG", quality=80); b.seek(0); size = (img.width / 2, img.height / 2); c = canvas.Canvas(str(p), pagesize=size, invariant=1); c.drawImage(ImageReader(b), 0, 0, *size); c.save()


def joined(p, *makers):
    """Several papers in one file."""
    out, parts = pdfium.PdfDocument.new(), []
    for i, m in enumerate(makers): q = p.with_name(f"part{i}.pdf"); m(q); src = pdfium.PdfDocument(q.read_bytes()); out.import_pages(src); q.unlink()
    out.save(str(p), version=17); d = p.read_bytes(); import re as _r; p.write_bytes(_r.sub(rb"/ID ?\[.*?\]", b"", d))


def scan(path, tilt=-0.8, blur=0.6):
    d = pdfium.PdfDocument(str(path)); size = d[0].get_size(); img = d[0].render(scale=170 / 72).to_pil().convert("L"); d.close()
    img = img.rotate(tilt, fillcolor=246, resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(blur))
    img = Image.blend(img, Image.frombytes("L", img.size, random.Random(3).randbytes(img.width * img.height)), 0.07)
    b = io.BytesIO(); img.save(b, "JPEG", quality=72); b.seek(0)
    c = canvas.Canvas(str(path), pagesize=size, invariant=1); c.drawImage(ImageReader(b), 0, 0, *size); c.save()


def iban(country, rest):
    n = int("".join(str(_A.index(c)) for c in rest + country + "00")); return f"{country}{98 - n % 97:02d}{rest}"


def vendor(**k):
    v = dict(country="IN", entity_type="company", supply="goods", no_tax_id="no", msme="no", staff_link="no", d_true="yes", d_ban="yes", d_code="yes", trade_name="", bank_country=k.get("country", "IN")) | k
    v.setdefault("account_holder", v["legal_name"]); v.setdefault("sign_name", v["contact_name"]); v.setdefault("sign_role", "Director" if v["entity_type"] == "company" else "Owner" if v["entity_type"] == "proprietor" else "Partner")
    if v["country"] != "IN": v.setdefault("treaty", "no")
    elif v["entity_type"] != "proprietor": v.setdefault("owners", v["contact_name"])
    code = v["bank_code"][:4]
    if v["bank_country"] == "IN" and "bank_name" not in v: v["bank_name"] = code if code in banks.LISTED else "SBIN"
    if v["bank_country"] != "IN": v.setdefault("bank_other", f"{v['city'] if v['bank_country'] == v['country'] else 'Port Louis'} Commercial Bank")
    return v


def letter(title, rows, sub="", closing="Authorised signatory"): return lambda p: sheet(p, title, rows, sub, (W, 380), closing)


def save(key, v, files=None, fix=None, extra=None):
    d = OUT / key; d.mkdir(parents=True, exist_ok=True)
    std = {"tax": lambda p: tax(p, v), "pan": lambda p: pan(p, v), "bank": lambda p: cheque(p, v)}
    for slot, make in ({**std, **(extra or {})} if files is None else files).items(): make(d / f"{slot}.pdf")
    (d / "form.json").write_text(json.dumps(v, indent=1))
    if fix:
        (d / "fix").mkdir(exist_ok=True); (d / "fix" / "form.json").write_text(json.dumps(fix.get("form", {})))
        for slot, make in fix.get("files", {}).items(): make(d / "fix" / f"{slot}.pdf")


def india(n, state, pan, name, trade, addr, city, pin, who, mail, phone, acct, ifsc, **k):
    return vendor(legal_name=name, trade_name=trade, tax_id=gstin(state, pan), pan=pan, address=addr, city=city, postcode=pin, contact_name=who, email=mail, phone=phone, account_number=acct, bank_code=ifsc, **k)


# ---------------------------------------------------------------------------------------------- the rest of the test suite
PLACES = {"Pune": ("27", "411019", "20"), "Mumbai": ("27", "400093", "22"), "Bengaluru": ("29", "560037", "80"), "Chennai": ("33", "600032", "44"), "Hyderabad": ("36", "500032", "40"), "Ahmedabad": ("24", "380015", "79"), "Jaipur": ("08", "302013", "141"), "Kolkata": ("19", "700091", "33"), "New Delhi": ("07", "110044", "11")}
IFSC = ["HDFC0001102", "UTIB0000710", "KKBK0008034", "SBIN0007104", "ICIC0000004"]
_n = [400]


def firm(name, trade, who, city="Pune", entity="company", **k):
    """A made-up Indian business with its own PAN, GSTIN, phone and account number."""
    _n[0] += 1; n = _n[0]; state, pin, std = PLACES[city]; letter = {"company": "C", "firm": "F", "proprietor": "P"}[entity]
    p = f"ZZZ{letter}{trade[0].upper()}{n + 6000}{'ABCDEFGHJKLMNPQRSTUVWXYZ'[n % 24]}"
    return india(n, state, p, name, trade, f"Unit {n % 90 + 3}, Industrial Estate", city, pin, who, f"accounts@{trade.lower().replace(' ', '')}.example", f"+91 {std} {'5550 0' if len(std) == 2 else '555 0'}{n}", f"6{n}0055{n * 37 % 100000:05d}", IFSC[n % 5], entity_type=entity, **k)


def abroad(country, name, trade, who, tax_id, reg, city, postcode, phone, account, code, **k):
    return vendor(country=country, legal_name=name, trade_name=trade, tax_id=tax_id, reg_number=reg, address="Unit 4, Trade Park", city=city, postcode=postcode, contact_name=who, email=f"finance@{trade.lower()}.example", phone=phone, account_number=account, bank_code=code, owners=who, **k)


def unlisted():
    """Two vendors that are not among the test vendors, for showing the form live. Their papers go to tests/live."""
    global OUT
    keep, OUT = OUT, OUT.parent / "tests" / "live"
    for key, v, held in (("normal", india(0, "27", "ZZZCL7001A", "Lumbrook Paper Pvt Ltd", "", "12 Karve Road", "Pune", "411004", "Kavya Rao", "accounts@lumbrook.example", "+91 20 5550 7001", "50200012345678", "HDFC0000007"), None),
                         ("edge", india(0, "27", "ZZZCN7002B", "Norvale Fasteners Pvt Ltd", "", "8 Marol Naka", "Mumbai", "400059", "Rohan Mehta", "accounts@norvale.example", "+91 22 5550 7002", "000405557002", "ICIC0000004"), "Norvale Fasteners LLP")):
        save(key, v, {"tax": lambda p: gst_form(p, v), "pan": lambda p: pan_card(p, v), "bank": lambda p: leaf(p, v)}); register(v, bank_name=held)
    OUT = keep


def swap(s, i=-2): s = list(s); s[i], s[i - 1] = s[i - 1], s[i]; return "".join(s)
def cert(kind, name, *rows): return letter(PAPER[kind], [("Issued to", name), *rows])


def renaming(old, new): return letter("Certificate of incorporation after change of name", [("Earlier name", old), ("New name", new), ("Date of change", "14 August 2026")], closing="The name of the company has been changed as shown above. Registrar of Companies (fictional)")


def reply(key, form, **files):
    """What the vendor sends back, for a test vendor that plays both sides."""
    d = OUT / key / "reply1"; d.mkdir(exist_ok=True); (d / "form.json").write_text(json.dumps(form)); [make(d / f"{slot}.pdf") for slot, make in files.items()]


PAPER = {"licence": "Food safety licence", "drug": "Drug licence", "dealer": "Authorised dealer certificate", "labour": "Provident fund and state insurance registration", "insurance": "Insurance certificate", "trc": "Tax residency certificate", "form41": "Form 41", "nope": "Declaration of no permanent establishment in India",
         "quality": "ISO 9001 certificate", "declaration": "Declaration: not registered for GST", "incorporation": "Certificate of incorporation"}


def udyam(v, number=None, size="Small"): return lambda p: sheet(p, "Udyam registration details", [("Udyam number", number or v["udyam"]), ("Enterprise name", v["legal_name"]), ("Enterprise type", size)], "Micro, small and medium enterprises", (W, 360))
def vat(v, label): return letter("VAT registration details" if label == "VAT number" else "Tax registration details", [(label, v["tax_id"]), ("Legal name", v["legal_name"]), ("Registration status", "Active")], "Value added tax" if label == "VAT number" else "Tax registration")


def more_cases():
    def case(key, v, files=None, drop=(), reg=True, form=None, fix=None, **r):
        """files replaces or adds documents, drop leaves some out, form is what they typed when it differs from the papers."""
        docs = {"tax": lambda p: tax(p, v), "pan": lambda p: pan(p, v), "bank": lambda p: cheque(p, v)} if v["country"] == "IN" else {"bank": lambda p: cheque(p, v)}
        docs |= files or {}; docs = {k: d for k, d in docs.items() if k not in drop}
        save(key, v | (form or {}), docs, fix)
        if reg: register(v, **r)

    # ---- straight through
    case("a_llp", firm("Corvina Prints LLP", "Corvina", "Asha Pillai", "Chennai", "firm"))
    v = firm("Dunmere Fasteners Pvt Ltd", "Dunmere", "Rohit Bansal", "Jaipur"); case("a_angle", v, {"bank": lambda p, v=v: (cheque(p, v), scan(p, 2.6, 0.5))})
    v = firm("Elverton Labels Pvt Ltd", "Elverton", "Nisha Verghese", "Bengaluru"); case("a_swapped", v, {"tax": lambda p, v=v: pan(p, v), "pan": lambda p, v=v: tax(p, v)})
    v = firm("Fennimore Office Furniture Pvt Ltd", "Fennimore", "Karan Sethi", "New Delhi"); case("d_spelling", v, form={"legal_name": "Fenimore Office Furniture Pvt Ltd", "account_holder": "Fenimore Office Furniture Pvt Ltd"}, fix={"form": {"legal_name": v["legal_name"]}})
    v = firm("Tarkesh Packworks Private Limited", "Tarkesh Packworks", "Vivek Tarkesh", "Bengaluru") | {"pan": "ZZZCT1101K"}; v["tax_id"] = gstin("29", v["pan"]); case("a_second_state", v)
    v = firm("Gladwyn Electricals Pvt Ltd", "Gladwyn", "Pooja Rane", "Mumbai", supply="resale"); case("a_reseller", v, {"dealer": cert("dealer", v["legal_name"], ("Brand", "Orlend Motors"), ("Valid until", "31 March 2030"))})
    v = firm("Hartwell Site Services Pvt Ltd", "Hartwell", "Imran Sheikh", "Ahmedabad", supply="labour"); case("a_labour", v, {"labour": cert("labour", v["legal_name"], ("Registration", "PF 4471 / ESI 9902")), "insurance": cert("insurance", v["legal_name"], ("Policy", "WC-88120"), ("Valid until", "31 March 2030"))})
    v = firm("Ingledew Castings Pvt Ltd", "Ingledew", "Sunil Jadhav", "Pune", msme="yes", udyam="UDYAM-MH-26-0044107"); case("a_medium", v, {"msme": udyam(v, size="Medium")})
    v = firm("Jessamy Hardware Pvt Ltd", "Jessamy", "Lata Iyer", "Chennai"); case("a_iso_lapsed", v, {"support": cert("quality", v["legal_name"], ("Valid until", "30 June 2026"))})
    v = firm("Kestrelle Cartons Pvt Ltd", "Kestrelle", "Manav Gill", "Hyderabad"); case("a_edited", v, {"bank": lambda p, v=v: cheque(p, v, "Example Photo Editor 12")})

    v = firm("Aldergrove Mills Pvt Ltd", "Aldergrove", "Neeta Kulshreshtha", "Pune"); case("a_real_layout", v, {"tax": lambda p, v=v: gst_form(p, v), "pan": lambda p, v=v: pan_card(p, v), "bank": lambda p, v=v: leaf(p, v)})
    v = firm("Bramshaw Coatings Pvt Ltd", "Bramshaw", "Vikas Oberoi", "Mumbai"); case("a_statement", v, {"bank": lambda p, v=v: statement(p, v, 8)})
    v = firm("Coldharbour Seeds Pvt Ltd", "Coldharbour", "Anita Ghosh", "Kolkata"); case("a_bank_letter", v, {"bank": lambda p, v=v: bank_letter(p, v)})
    v = firm("Danbury Optics Pvt Ltd", "Danbury", "Rakhi Sawhney", "New Delhi"); case("a_sideways", v, {"pan": lambda p, v=v: (pan_card(p, v), turned(p, 1)), "bank": lambda p, v=v: (leaf(p, v), turned(p, 2))})
    v = firm("Edgecote Ceramics Pvt Ltd", "Edgecote", "Hemant Soni", "Jaipur"); case("a_one_file", v, {"tax": lambda p, v=v: joined(p, lambda q: gst_form(q, v), lambda q: pan_card(q, v), lambda q: leaf(q, v))}, drop=["pan", "bank"])
    v = firm("Fairlight Mosaics Pvt Ltd", "Fairlight", "Ritika Sen", "Pune"); case("a_unfamiliar", v, {"bank": lambda p, v=v: welcome(p, v)}, fix={"files": {"bank": lambda p, v=v: bank_letter(p, v)}})
    v = firm("Foxcombe Weaves Pvt Ltd", "Foxcombe", "Shobha Reddy", "Hyderabad", bank_name="other", bank_other="Khamgaon Urban Co-operative Bank", bank_branch="Khamgaon") | {"bank_code": "HDFC0CKUB01"}; case("a_other_bank", v, {"bank": lambda p, v=v: leaf(p, v)})

    # ---- completeness
    v = firm("Gorsebrook Tapes Pvt Ltd", "Gorsebrook", "Alok Nath", "Mumbai"); case("c_no_holder", v, {"bank": lambda p, v=v: leaf(p, v, name=False)}, fix={"files": {"bank": lambda p, v=v: leaf(p, v)}})
    v = firm("Holmbury Gears Pvt Ltd", "Holmbury", "Rina Kapur", "Chennai"); case("c_gst_expired", v, {"tax": lambda p, v=v: gst_form(p, v, "31/03/2024")}, fix={"files": {"tax": lambda p, v=v: gst_form(p, v)}})
    v = firm("Ivinghoe Clocks Pvt Ltd", "Ivinghoe", "Sameer Wagh", "Pune"); case("c_implausible", v, form={"phone": "00000000", "address": "x", "sign_role": "."}, fix={"form": {"phone": v["phone"], "address": v["address"], "sign_role": v["sign_role"]}})
    v = firm("Jevington Mops Pvt Ltd", "Jevington", "Leena Dalal", "Ahmedabad"); case("c_script", v, form={"legal_name": "\u091c\u0947\u0935\u093f\u0902\u0917\u091f\u0928 \u092e\u0949\u092a\u094d\u0938"}, fix={"form": {"legal_name": v["legal_name"]}})
    v = firm("Kilmeston Ovens Pvt Ltd", "Kilmeston", "Farhad Irani", "Mumbai"); o = v | {"bank_code": "ICIC0ZZZ999", "bank_name": "ICIC"}; case("c_no_branch", o, reg=False, fix={"form": {"bank_name": v["bank_name"], "bank_code": v["bank_code"]}, "files": {"bank": lambda p, v=v: cheque(p, v)}}); register(v)
    v = firm("Loxwood Nails Pvt Ltd", "Loxwood", "Dinesh Karthik Raja", "Chennai"); case("c_wrong_bank", v, form={"bank_name": "SBIN" if v["bank_name"] != "SBIN" else "HDFC"}, fix={"form": {"bank_name": v["bank_name"], "bank_code": v["bank_code"]}})
    v = firm("Mapledurham Inks Pvt Ltd", "Mapledurham", "Sudha Murali", "Bengaluru"); o = v | {"bank_name": "UBIN", "bank_code": "ANDB0000363"}; case("c_merged_bank", o, reg=False, fix={"form": {"bank_name": "UBIN", "bank_code": "UBIN0805181"}, "files": {"bank": lambda p, v=v: cheque(p, v | {"bank_code": "UBIN0805181"})}}); register(v)
    v = firm("Lynmouth Adhesives Pvt Ltd", "Lynmouth", "Deepa Nair"); case("c_blank", v, form={"phone": "", "bank_code": ""}, fix={"form": {"phone": v["phone"], "bank_code": v["bank_code"]}})
    v = firm("Marlock Tooling Pvt Ltd", "Marlock", "Ajay Rawat", "Ahmedabad"); t = {k: "" for k in ("d_true", "d_ban", "d_code")}; case("c_unsigned", v, form=t, fix={"form": {k: "yes" for k in t}})
    v = firm("Norcroft Paints Pvt Ltd", "Norcroft", "Seema Kaul", "New Delhi"); case("c_no_proof", v, drop=["bank"], fix={"files": {"bank": lambda p, v=v: cheque(p, v)}})
    v = firm("Oakhampton Medical Pvt Ltd", "Oakhampton", "Dr Farah Ali", "Hyderabad", supply="medical"); case("c_no_licence", v, fix={"files": {"licence": cert("drug", v["legal_name"], ("Valid until", "31 March 2030"))}})
    v = firm("Pemberly Wires Pvt Ltd", "Pemberly", "Gopal Menon", "Bengaluru"); case("c_unreadable", v, {"bank": lambda p, v=v: (cheque(p, v), scan(p, -0.8, 9))}, fix={"files": {"bank": lambda p, v=v: cheque(p, v)}})
    v = firm("Quenby Glass Pvt Ltd", "Quenby", "Ritu Saxena", "Jaipur"); case("c_locked", v, {"pan": lambda p, v=v: pan(p, v, lock="secret")}, fix={"files": {"pan": lambda p, v=v: pan(p, v)}})
    v = firm("Ravenhill Springs Pvt Ltd", "Ravenhill", "Anil Dutta", "Kolkata"); case("c_pan_typo", v, form={"pan": v["pan"][:9]}, fix={"form": {"pan": v["pan"]}})
    v = firm("Selwick Bearings Pvt Ltd", "Selwick", "Tara Bose", "Kolkata"); case("c_ifsc", v, form={"bank_code": v["bank_code"][:4] + "O" + v["bank_code"][5:]}, fix={"form": {"bank_code": v["bank_code"]}})
    v = firm("Thornbury Textiles Pvt Ltd", "Thornbury", "Mohit Arora", "Ahmedabad")  # no longer a case. The line stays, so that the vendors after it keep their numbers
    v = firm("Umberleigh Crafts Pvt Ltd", "Umberleigh", "Sneha Patil", msme="yes", udyam="UDYAM-MH-26-0044110"); case("c_udyam", v, form={"udyam": "UDYAM-MH-440"}, fix={"form": {"udyam": v["udyam"]}, "files": {"msme": udyam(v)}})
    v = firm("Bhavna Solanki", "Solanki Stitch Works", "Bhavna Solanki", "Jaipur", "proprietor") | {"no_tax_id": "yes", "tax_id": ""}; case("c_no_gst_form", v, drop=["tax"], fix={"files": {"declaration": cert("declaration", v["legal_name"])}})
    v = abroad("DE", "Velbrueck Armaturen GmbH", "Velbrueck", "Jonas Keller", "DE000000421", "HRB 000421", "Essen", "45127", "+49 201 555 0421", iban("DE", "000000000055500421"), "VELBDEFF")
    bad = v["account_number"][:-1] + ("7" if v["account_number"][-1] != "7" else "8"); case("c_iban", v, {"tax": vat(v, "VAT number"), "incorporation": cert("incorporation", v["legal_name"])}, form={"account_number": bad}, fix={"form": {"account_number": v["account_number"]}})
    v = abroad("US", "Wexcombe Robotics Inc", "Wexcombe", "Grace Miller", "000000422", "DE-0000422", "Austin", "78701", "+1 512 555 0142", "000555042200", "WEXCUS33", treaty="yes"); ein = letter("Tax registration details", [("EIN", "00-0000422"), ("Legal name", v["legal_name"]), ("Registration status", "Active")], "Tax registration")
    v["bank_local"] = "000000518"; case("c_treaty", v, {"tax": ein, "incorporation": cert("incorporation", v["legal_name"])}, fix={"files": {k: cert(k, v["legal_name"]) for k in ("trc", "form41", "nope")}})
    v = firm("Yarborough Plastics Pvt Ltd", "Yarborough", "Naveen Shah", "Ahmedabad"); case("c_three", v, {"bank": lambda p, v=v: tax(p, v)})
    for r, make in (("reply1", pan), ("reply2", tax)): (OUT / "c_three" / r).mkdir(exist_ok=True); (OUT / "c_three" / r / "form.json").write_text("{}"); make(OUT / "c_three" / r / "bank.pdf", v)

    # ---- consistency
    v = firm("Zelwood Pumps Pvt Ltd", "Zelwood", "Harsh Vora", "Mumbai"); case("d_entity", v, form={"entity_type": "proprietor"}, fix={"form": {"entity_type": "company"}})
    v = firm("Aldermoor Tiles Pvt Ltd", "Aldermoor", "Kavya Rao", "Mumbai"); case("d_state", v, form={"city": "Bengaluru", "postcode": "560001"}, fix={"form": {"city": v["city"], "postcode": v["postcode"]}})
    v = firm("Bexcombe Filters Pvt Ltd", "Bexcombe", "Arvind Joshi", "Pune"); o = v | {"tax_id": gstin("24", v["pan"])}; case("d_gstin", v, {"tax": lambda p, o=o: tax(p, o)}, fix={"files": {"tax": lambda p, v=v: tax(p, v)}})
    v = firm("Calloway Ropes Pvt Ltd", "Calloway", "Indu Mathur", "Jaipur"); case("d_tax_name", v, {"tax": lambda p, v=v: tax(p, v, name="Rosswater Cables Pvt Ltd")}, fix={"files": {"tax": lambda p, v=v: tax(p, v)}})
    v = firm("Dovercote Lamps Pvt Ltd", "Dovercote", "Yash Kapadia", "Mumbai"); o = v | {"pan": v["pan"][:8] + str((int(v["pan"][8]) + 1) % 10) + v["pan"][9]}; case("d_pan", v, {"pan": lambda p, o=o: pan(p, o)}, fix={"files": {"pan": lambda p, v=v: pan(p, v)}})
    v = firm("Eastlyn Motors Pvt Ltd", "Eastlyn", "Simran Bedi", "New Delhi"); o = v | {"legal_name": "Harkness Autoparts Pvt Ltd"}; case("d_renamed", v, {"pan": lambda p, o=o: pan(p, o)}, bank_name=o["legal_name"], pan={"state": "found", "legal_name": o["legal_name"]}); reply("d_renamed", {"explain": {"why": "renamed", "old": o["legal_name"], "text": "We changed our name in August. The bank and the PAN card are not updated yet."}}, extra=renaming(o["legal_name"], v["legal_name"]))
    v = firm("Farrowdale Crates Pvt Ltd", "Farrowdale", "Nitin More", msme="yes", udyam="UDYAM-MH-26-0044127"); case("d_udyam", v, {"msme": udyam(v, "UDYAM-MH-26-0044172")}, fix={"files": {"msme": udyam(v)}})
    v = firm("Greywell Panels Pvt Ltd", "Greywell", "Jaya Suresh", "Chennai"); v["account_number"] = "64280055918273"; case("d_account", v, form={"account_number": swap(v["account_number"])}, fix={"form": {"account_number": v["account_number"]}})
    v = firm("Hollins Fabrication Pvt Ltd", "Hollins", "Uday Kiran", "Hyderabad"); case("d_ifsc", v, form={"bank_code": v["bank_code"][:-1] + ("9" if v["bank_code"][-1] != "9" else "8")}, fix={"form": {"bank_code": v["bank_code"]}})
    v = firm("Inverleigh Studio Pvt Ltd", "Inverleigh", "Devika Anand", "Mumbai"); o = v | {"legal_name": "Osterley Design House Pvt Ltd"}; case("d_renamed_no_proof", v, {"pan": lambda p, o=o: pan(p, o)}); reply("d_renamed_no_proof", {"explain": {"why": "renamed", "old": o["legal_name"], "text": "This is our earlier name."}}, extra=cert("incorporation", v["legal_name"], ("Company number", "U74999"), ("Date", "3 March 2019")))
    v = firm("Ashwell Provisions Pvt Ltd", "Ashwell", "Rekha Nanda", "New Delhi", account_holder="Ashwell Provisions LLP", payee="other", payee_reason="Older account of the partnership"); case("d_similar", v)
    v = firm("Kingsmere Tools Pvt Ltd", "Kingsmere", "Parth Dave", "Ahmedabad", account_holder="Kingsmere Holdings Pvt Ltd", payee="group", payee_reason="Group treasury receives all payments"); note = lambda to, v=v: letter("Payment instruction", [("Vendor", v["legal_name"]), ("Pay to", to), ("Account number", v["account_number"])], "Signed on behalf of the vendor")
    v = firm("Lavenby Chairs Pvt Ltd", "Lavenby", "Shalini Roy", "Kolkata", account_holder="Bridgeline Finance Ltd", payee="finance"); case("d_letter", v, {"payee_letter": note("Copperfield Capital Ltd", v)}, fix={"files": {"payee_letter": note("Bridgeline Finance Ltd", v)}})
    v = firm("Millbrook Snacks Pvt Ltd", "Millbrook", "Ganesh Pai", "Bengaluru", supply="food"); case("d_licence", v, {"licence": cert("licence", "Orchard Lane Foods Pvt Ltd", ("Valid until", "31 March 2030"))}, fix={"files": {"licence": cert("licence", v["legal_name"], ("Valid until", "31 March 2030"))}})
    v = firm("Netherby Beverages Pvt Ltd", "Netherby", "Alka Trivedi", "Ahmedabad", supply="food"); v["account_number"] = "64330055771908"
    case("d_many", v, {"licence": cert("licence", v["legal_name"], ("Valid until", "31 March 2026"))}, form={"phone": "", "account_number": swap(v["account_number"])}, fix={"form": {"phone": v["phone"], "account_number": v["account_number"]}, "files": {"licence": cert("licence", v["legal_name"], ("Valid until", "31 March 2030"))}})

    v = firm("Nuthurst Cables Pvt Ltd", "Nuthurst", "Rajat Dutta", "Pune"); case("d_pan_spelling", v, {"pan": lambda p, v=v: pan_card(p, v, "Nuthurst Cabels Pvt Ltd")}, fix={"files": {"pan": lambda p, v=v: pan_card(p, v)}})
    v = firm("Odiham Printers Pvt Ltd", "Odiham", "Swati Lele", "Mumbai"); o = v | {"account_holder": "Odihan Printers Pvt Ltd"}; case("d_bank_spelling", v, {"bank": lambda p, o=o: leaf(p, o)}, fix={"files": {"bank": lambda p, v=v: bank_letter(p, v)}})
    v = firm("Petworth Logistics North Pvt Ltd", "Petworth", "Bharat Khurana", "New Delhi"); case("d_north_south", v, bank_name="Petworth Logistics South Pvt Ltd", fix={"files": {"bank": lambda p, v=v: bank_letter(p, v)}}); v = firm("Tarporley Beams East Pvt Ltd", "Tarporley", "Nikhil Rege", "Pune"); case("d_name_twice", v, bank_name="Tarporley Beams West Pvt Ltd"); (OUT / "d_name_twice" / "reply1").mkdir(exist_ok=True); (OUT / "d_name_twice" / "reply1" / "form.json").write_text("{}"); bank_letter(OUT / "d_name_twice" / "reply1" / "bank.pdf", v)

    # ---- verification
    import csv; seed = {r["vendor_id"]: r for r in csv.DictReader(open(OUT.parent / "data" / "vendors.csv"))}; staff = {r["staff_id"]: r for r in csv.DictReader(open(OUT.parent / "data" / "staff.csv"))}
    v = firm("Eastmoor Traders", "Eastmoor", "Sanjay Kapoor", "Bengaluru", "firm") | {"pan": seed["V-103"]["pan"]}; v["tax_id"] = gstin("29", v["pan"]); case("v_blocked_pan", v)
    v = firm("Quainton Fittings Pvt Ltd", "Quainton", "Manju Pillai", "Mumbai", owners="Manju Pillai, Harish Moorthy"); case("v_blocked_owner", v)
    v = firm("Rotherfield Seals Pvt Ltd", "Rotherfield", "Arun Batra", "Pune", owners="Arun Batra, Dev Malhotra"); case("v_owner_staff", v)
    v = firm("Shillingford Valves Pvt Ltd", "Shillingford", "Preeti Jain", "Ahmedabad"); case("v_not_connected", v, off=True)
    v = firm("Osterley Goods Pvt Ltd", "Osterley", "Ramesh Lal", "Mumbai") | {"phone": seed["V-103"]["phone"]}; case("v_blocked_phone", v)
    v = json.loads((OUT / "04_linked_to_blocked" / "form.json").read_text()) | {"account_number": "7012340055", "bank_code": "KKBK0008034"}; save("v_returning", v); REGISTRY[v["tax_id"]]["banks"].append({"account": v["account_number"], "name": v["legal_name"].upper()})
    s1 = seed["V-101"]; v = firm(s1["legal_name"], s1["trade_name"], "Vivek Tarkesh", "Pune") | {k: s1[k] for k in ("tax_id", "pan", "account_number", "bank_code", "email", "phone")}; register(v, more=[("50200061189999", s1["legal_name"])]); save("v_twin", json.loads((OUT / "d_north_south" / "form.json").read_text())); save("v_existing_new_account", v | {"account_number": "50200061189999"})
    v = firm("Penhallow Stores Pvt Ltd", "Penhallow", "Geeta Rawal", "Pune") | {k: s1[k] for k in ("account_number", "bank_code")}; case("v_shared", v)
    v = firm("Quorn Signage Pvt Ltd", "Quorn", "Adil Rao", "Pune") | {"phone": staff["S-031"]["phone"]}; case("v_staff_phone", v)
    v = firm("Ridgeway Cleaning Pvt Ltd", "Ridgeway", "Suresh Malhotra", "Pune", staff_link="yes", staff_name="Neha Kulkarni", staff_relation="Cousin") | {k: staff["S-047"][k] for k in ("account_number", "bank_code")}; case("v_staff_other", v)
    v = firm("Stanbridge Metals Pvt Ltd", "Stanbridge", "Vinay Desai", "Ahmedabad"); case("v_cancelled_paper", v, {"tax": lambda p, v=v: tax(p, v, status="Cancelled")}, status="Cancelled")
    v = firm("Tillingham Boards Pvt Ltd", "Tillingham", "Meenal Shah", "Jaipur"); case("v_cancelled_register", v, status="Cancelled")
    v = firm("Upwey Polymers Pvt Ltd", "Upwey", "Kunal Bhatt", "Mumbai"); case("v_not_registered", v, known=False)
    v = firm("Verwood Trading Pvt Ltd", "Verwood", "Ira Sen", "Kolkata"); case("v_register_name", v, tax_name="Lakeside Dairy Pvt Ltd")
    v = firm("Winslade Printing Pvt Ltd", "Winslade", "Raj Khanna", "New Delhi"); case("v_bank_unknown", v, bank={"account": "0"}, more=[("64500055019283", v["legal_name"])], fix={"form": {"account_number": "64500055019283"}, "files": {"bank": lambda p, v=v: cheque(p, v | {"account_number": "64500055019283"})}})
    v = firm("Yelverton Foods Pvt Ltd", "Yelverton", "Nandini Hegde", "Bengaluru"); case("v_bank_blocked", v, bank={"blocked": "ACCOUNT_BLOCKED"})
    v = firm("Zennor Supplies Pvt Ltd", "Zennor", "Tushar Pant", "Chennai"); case("v_bank_no_name", v, bank_name="")
    v = firm("Karvostan Test Shipping Company", "Karvostan", "Ivan Test", "Mumbai", "company", supply="transport"); case("v_sanctioned_company", v)
    v = firm("Mahesh Gaikwad", "Gaikwad Carpentry", "Mahesh Gaikwad", "Pune", "proprietor") | {"no_tax_id": "yes", "tax_id": ""}; case("v_no_gst", v, {"declaration": cert("declaration", v["legal_name"])}, drop=["tax"])
    v = firm("Abbotsleigh Software Pvt Ltd", "Abbotsleigh", "Priyanka Das", "Hyderabad", supply="software")  # no longer a case, as above
    v = abroad("GB", "Brackenfold Design Ltd", "Brackenfold", "Oliver Grant", "GB000000461", "00000461", "Bristol", "BS1 4DJ", "+44 117 555 0161", iban("GB", "BRAK00000055500461"), "BRAKGB2L", supply="services"); case("v_foreign", v, {"tax": vat(v, "VAT number"), "incorporation": cert("incorporation", v["legal_name"])})
    v = abroad("SG", "Castleford Analytics Pte Ltd", "Castleford", "Wei Ling Tan", "200000462K", "200000462K", "Singapore", "048616", "+65 6555 0462", "0005550462", "CASTSGSG", supply="software", treaty="yes")
    case("v_foreign_treaty", v, {"tax": vat(v, "UEN"), "incorporation": cert("incorporation", v["legal_name"])} | {k: cert(k, v["legal_name"]) for k in ("trc", "form41", "nope")})

    # ---- bank account changes, all for V-102
    s2 = seed["V-102"]; base = dict(legal_name=s2["legal_name"], account_holder=s2["legal_name"], bank_country="IN", bank_code="UTIB0000710", bank_name="UTIB", change_reason="Accounts moved to a new bank")
    def move(key, form, on_paper=None):
        f = base | form; f["bank_name"] = f["bank_code"][:4]; d = OUT / key; d.mkdir(exist_ok=True); (d / "form.json").write_text(json.dumps({k: x for k, x in f.items() if k != "legal_name"}, indent=1)); cheque(d / "bank.pdf", f | (on_paper or {}))
    move("b_change", {"account_number": "918020055550471"}); move("b_same", {"account_number": s2["account_number"], "bank_code": s2["bank_code"]}); move("b_mismatch", {"account_number": "918020055550742"}, {"account_number": "918020055550724"})
    move("b_personal", {"account_number": "918020055550473", "account_holder": "Joseph Ombrel", "payee": "other", "payee_reason": "Partner receives payments"}); move("b_shared", {"account_number": s1["account_number"], "bank_code": s1["bank_code"]}); move("b_other_name", {"account_number": "918020055550475"})
    REGISTRY[s2["tax_id"]] = {"tax": {"state": "found", "legal_name": s2["legal_name"], "trade_name": s2["trade_name"], "status": "Active"}, "banks": [{"account": a, "name": n.upper()} for a, n in [(s2["account_number"], s2["legal_name"]), ("918020055550471", s2["legal_name"]), ("918020055550473", "Joseph Ombrel"), (s1["account_number"], s2["legal_name"]), ("918020055550475", "Crestline Movers LLP")]]}


if __name__ == "__main__":
    a = india(1, "27", "ZZZCB4101K", "Brindle Packaging Pvt Ltd", "Brindle", "Gat 88, Alandi Road", "Pune", "412105", "Meera Joshi", "accounts@brindlepack.example", "+91 20 5550 0211", "50200099110042", "HDFC0001102", sponsor="Ishita Rao")
    save("01_clean", a)
    register(a)

    b = india(2, "24", "ZZZFV4202L", "Verdane Textiles Pvt Ltd", "Verdane", "Plot 40, Ring Road", "Surat", "395002", "Kunal Desai", "office@verdane.example", "+91 261 555 0222", "918020055210077", "UTIB0002204") | {"pan": "ZZZCV4202M"}
    b2 = b | {"tax_id": gstin("24", b["pan"])}
    save("02_two_businesses", b, {"tax": lambda p: tax(p, b, name="Verdane Textiles", kind="Partnership"), "pan": lambda p: pan(p, b), "bank": lambda p: cheque(p, b)}, {"form": {"tax_id": b2["tax_id"]}, "files": {"tax": lambda p: tax(p, b2)}}); register(b2)

    c = india(3, "27", "ZZZPD4303N", "Vikrant Deshmukh", "Deshmukh Engineering Works", "Shed 7, Bhosari MIDC", "Pune", "411026", "Vikrant Deshmukh", "deshmukh.engg.test@gmail.com", "+91 20 5550 0233", "38211900451", "SBIN0007104", entity_type="proprietor", msme="yes", udyam="UDYAM-MH-26-0043031")
    def c_bank(p): cheque(p, c); scan(p)
    save("03_owner_named_account", c, extra={"bank": c_bank, "msme": lambda p: sheet(p, "Udyam registration details", [("Udyam number", c["udyam"]), ("Enterprise name", c["trade_name"]), ("Enterprise type", "Micro"), ("Major activity", "Manufacturing")], "Micro, small and medium enterprises", (W, 360))}); register(c)

    e4 = india(4, "27", "ZZZFN4404P", "Nimbora Supplies LLP", "Nimbora", "Unit 3, Andheri East", "Mumbai", "400069", "Sanjay Kapoor", "hello@nimbora.example", "+91 22 5550 0244", "7012339911", "YESB0000991", entity_type="firm")
    save("04_linked_to_blocked", e4); register(e4)

    e = india(5, "29", "ZZZCH4505Q", "Halden Office Supplies Pvt Ltd", "Halden", "22 Residency Road", "Bengaluru", "560025", "Divya Rao", "billing@halden.example", "+91 80 5550 0255", "4312007799", "KKBK0008034")
    save("05_wrong_document", e, {"tax": lambda p: tax(p, e), "pan": lambda p: pan(p, e), "bank": lambda p: tax(p, e)}, {"files": {"bank": lambda p: cheque(p, e)}}); register(e)

    f = india(6, "07", "ZZZCC4606R", "Corvant Media Pvt Ltd", "Corvant", "14 Okhla Phase III", "New Delhi", "110020", "Arjun Mehra", "arjun@corvant.example", "+91 11 5550 0266", "000401556677", "ICIC0000004", supply="services", account_holder="Arjun Mehra", payee="other", payee_reason="The director collects payments for now")
    save("06_company_personal_account", f); register(f, more=[("000401559900", f["legal_name"])])  # the company's own account, for when it is asked

    g = vendor(legal_name="Ashgrove Analytics Ltd", trade_name="Ashgrove", country="GB", tax_id=gstin("27", "ZZZCA4707S"), reg_number="00000471", address="9 Mill Lane", city="Leeds", postcode="LS1 4AB", contact_name="Helen Ward", email="finance@ashgrove.example", phone="+44 113 555 0277",
               account_number=iban("GB", "ASHG60161331926819"), bank_code="ASHGGB2L", supply="software", owners="Helen Ward, Tom Ward")
    paper = lambda v, num, lab: lambda p: sheet(p, "VAT registration details", [(lab, num), ("Legal name", v["legal_name"]), ("Registration status", "Active")], "Value added tax")
    inc = lambda v, body="Company register": letter("Certificate of incorporation", [("Company name", v["legal_name"]), ("Company number", v["reg_number"])], body, "Registrar")
    save("07_wrong_country_format", g, {"tax": paper(g, "GB999470712", "VAT number"), "bank": lambda p: cheque(p, g), "incorporation": inc(g)}, {"form": {"tax_id": "GB999470712"}}); register(g | {"tax_id": "GB999470712"})

    h = india(8, "27", "ZZZCS4808T", "Solvane Chemicals Pvt Ltd", "Solvane", "Plot 61, Taloja MIDC", "Navi Mumbai", "410208", "Leela Menon", "accounts@solvane-chemicals.example", "+91 22 5550 0288", "007263400021177", "YESB0000726")
    save("08_stolen_identity", h, extra={"bank": lambda p: cheque(p, h, "Example Photo Editor 12")}); register(h, bank_name="Solvane Chemical Trading")

    i = india(9, "29", "ZZZCP4909U", "Pellmore Tools Pvt Ltd", "Pellmore", "5 Peenya 2nd Stage", "Bengaluru", "560058", "Nikhil Shetty", "accounts@pellmore.example", "+91 80 5550 0299", "4312007811", "KKBK0008034")
    save("09_register_down", i); register(i, down=1)

    j = india(10, "24", "ZZZCT5010V", "Tamarisk Foods Pvt Ltd", "Tamarisk", "Survey 12, Sanand GIDC", "Ahmedabad", "382110", "Hetal Shah", "orders@tamariskfoods.example", "+91 79 5550 0310", "50200099110310", "HDFC0001102", supply="food")
    lic = lambda until: letter("Food safety licence", [("Issued to", j["legal_name"]), ("Licence number", "10026022000310"), ("Valid until", until)], "Permission to make and sell packaged food")
    save("10_expired_licence", j, extra={"licence": lic("31 March 2026")}, fix={"files": {"licence": lic("31 March 2028")}}); register(j)

    k = india(11, "27", "ZZZCL5111W", "Larkwell Castings Pvt Ltd", "Larkwell", "Plot 9, Chakan Phase II", "Pune", "410501", "Omkar Patil", "accounts@larkwell.example", "+91 20 5550 0311", "918020055550311", "UTIB0000710", account_holder="Harbourline Factors Ltd", payee="finance")
    save("11_finance_company", k, extra={"payee_letter": letter("Notice of assignment", [("Vendor", k["legal_name"]), ("Pay to", "Harbourline Factors Ltd"), ("Account number", k["account_number"])], "Our invoices have been sold. Please pay the company named below.")}); register(k)

    l = india(12, "27", "ZZZPK5212X", "Rohan Kulkarni", "Kulkarni Print House", "Shop 4, Nigdi Pradhikaran", "Pune", "411044", "Rohan Kulkarni", "orders@kulkarniprint.example", "+91 20 5550 0312", "38211900512", "SBIN0007104", entity_type="proprietor", staff_link="yes", staff_name="Neha Kulkarni", staff_relation="Spouse")
    save("12_declared_family", l); register(l)

    m = india(13, "27", "ZZZPM5313Y", "Zoya Mistry", "Mistry Metal Works", "Gala 11, Bhosari MIDC", "Pune", "411026", "Zoya Mistry", "sales@mistrymetal.example", "+91 20 5550 0313", "50100555022314", "HDFC0001102", entity_type="proprietor")
    save("13_hidden_family", m); register(m)

    n = vendor(legal_name="Harrowgate Marine Trading FZE", trade_name="Harrowgate", country="AE", tax_id="100000000000314", reg_number="CN-0000314", address="Unit 7, Free Zone", city="Sharjah", postcode="00000", contact_name="Samira Haddad", email="ops@harrowgate.example", phone="+971 6 555 0314",
               account_number=iban("AE", "0330000010095550314"), bank_code="BOMLAEAD", owners="Samira Haddad, Orlan Test Drayvelk")
    save("14_sanctioned_owner", n, {"tax": letter("Tax registration details", [("TRN", n["tax_id"]), ("Legal name", n["legal_name"]), ("Registration status", "Active")], "Value added tax"), "bank": lambda p: cheque(p, n), "incorporation": letter("Commercial licence", [("Issued to", n["legal_name"]), ("Licence number", n["reg_number"]), ("Valid until", "30 June 2027")], "Free zone authority")}); register(n)

    o = vendor(legal_name="Tessaro Komponenten GmbH", trade_name="Tessaro", country="DE", tax_id="DE000000315", reg_number="HRB 000315", address="Werkstrasse 15", city="Stuttgart", postcode="70173", contact_name="Lena Vogt", email="finanzen@tessaro.example", phone="+49 711 555 0315",
               bank_country="MU", bank_country_reason="Our holding company manages the group's cash", account_number=iban("MU", "TESS0101012345550315000MUR"), bank_code="TESSMUMU", owners="Lena Vogt")
    save("15_offshore_account", o, {"tax": paper(o, o["tax_id"], "VAT number"), "bank": lambda p: cheque(p, o), "incorporation": inc(o)}); register(o)

    q = india(16, "29", "ZZZCQ5616A", "Quillmark Labels Pvt Ltd", "Quillmark", "17 Hosur Road", "Bengaluru", "560068", "Farida Khan", "accounts@quillmark.example", "+91 80 5550 0316", "4312007816", "KKBK0008034")
    good = q["tax_id"]; save("16_gstin_typo", q | {"tax_id": good[:14] + ("7" if good[14] != "7" else "8")}, {"tax": lambda p: tax(p, q), "pan": lambda p: pan(p, q), "bank": lambda p: cheque(p, q)}, {"form": {"tax_id": good}}); register(q)

    r = india(17, "27", "ZZZCR5717B", "Rivanta Trade Links Pvt Ltd", "Rivanta", "Office 6, Kurla West", "Mumbai", "400070", "V. Nair", "rivanta.trade@example.com", "+91 22 5550 0317", "7012330317", "YESB0000991") | {"tax_id": "27RIVANTA57171Z", "pan": "RIVAN5717"}
    save("17_no_identity", r, {"tax": lambda p: tax(p, r), "pan": lambda p: pan(p, r), "bank": lambda p: cheque(p, r)})
    more_cases(); unlisted()
    (OUT.parent / "data" / "demo_registry.json").write_text(json.dumps(REGISTRY, indent=1))
    print(len(list(OUT.rglob("*.pdf"))), "documents for", len(list(OUT.iterdir())), "test cases")
