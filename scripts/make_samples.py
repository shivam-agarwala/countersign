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

OUT = Path(__file__).resolve().parent.parent / "samples"; W, H = A4


def gstin(state, pan): s = f"{state}{pan}1Z"; return s + gstin_check_char(s)


REGISTRY = {}


def register(v, bank_name=None, status="Active", more=(), **extra):
    """What the outside world would say about this made-up vendor."""
    REGISTRY[v["tax_id"] or v["pan"]] = {"tax": {"state": "found", "legal_name": v["legal_name"], "trade_name": v["trade_name"], "status": status}, "banks": [{"account": v["account_number"], "name": (bank_name or v["account_holder"]).upper()}] + [{"account": n, "name": m.upper()} for n, m in more]} | extra


def sheet(path, title, rows, sub="", size=(W, H), closing=None, producer=None):
    w, h = size; c = canvas.Canvas(str(path), pagesize=size, invariant=1)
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


def pan(p, v): sheet(p, "Permanent Account Number details", [("PAN", v["pan"]), ("Name", v["legal_name"])], "Income tax", (W, 320))


def cheque(p, v, producer=None):
    c_rows = [("Account holder", v["account_holder"].upper()), ("Account number", v["account_number"]), ("IFSC" if v["bank_country"] == "IN" else "SWIFT", v["bank_code"])]
    sheet(p, "Cancelled cheque", c_rows, "Pay ____________________  CANCELLED  ____________________", (W, 330), "Authorised signatory", producer)


def scan(path):
    d = pdfium.PdfDocument(str(path)); size = d[0].get_size(); img = d[0].render(scale=170 / 72).to_pil().convert("L"); d.close()
    img = img.rotate(-0.8, fillcolor=246, resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(0.6))
    img = Image.blend(img, Image.frombytes("L", img.size, random.Random(3).randbytes(img.width * img.height)), 0.07)
    b = io.BytesIO(); img.save(b, "JPEG", quality=72); b.seek(0)
    c = canvas.Canvas(str(path), pagesize=size, invariant=1); c.drawImage(ImageReader(b), 0, 0, *size); c.save()


def iban(country, rest):
    n = int("".join(str(_A.index(c)) for c in rest + country + "00")); return f"{country}{98 - n % 97:02d}{rest}"


def vendor(**k):
    v = dict(country="IN", entity_type="company", supply="goods", no_tax_id="no", msme="no", staff_link="no", d_true="yes", d_ban="yes", d_code="yes", trade_name="", bank_country=k.get("country", "IN")) | k
    v.setdefault("account_holder", v["legal_name"]); v.setdefault("sign_name", v["contact_name"]); v.setdefault("sign_role", "Director" if v["entity_type"] == "company" else "Owner" if v["entity_type"] == "proprietor" else "Partner")
    if v["country"] != "IN": v.setdefault("treaty", "no")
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


if __name__ == "__main__":
    a = india(1, "27", "ZZZCB4101K", "Brindle Packaging Pvt Ltd", "Brindle", "Gat 88, Alandi Road", "Pune", "412105", "Meera Joshi", "accounts@brindlepack.example", "+91 20 5550 0211", "50200099110042", "HDFC0001102", sponsor="Ishita Rao")
    save("01_clean", a)
    register(a, more=[("50200099118888", a["legal_name"])])  # a second genuine account, for the bank change demo
    d = OUT / "_bank_change"; d.mkdir(exist_ok=True)
    new = a | {"account_number": "50200099118888", "change_reason": "We moved our accounts to a new branch"}
    cheque(d / "bank.pdf", new); (d / "form.json").write_text(json.dumps({k: new[k] for k in ("account_holder", "account_number", "bank_code", "bank_country", "change_reason")}))

    b = india(2, "24", "ZZZFV4202L", "Verdane Textiles Pvt Ltd", "Verdane", "Plot 40, Ring Road", "Surat", "395002", "Kunal Desai", "office@verdane.example", "+91 261 5550 0222", "918020055210077", "UTIB0002204") | {"pan": "ZZZCV4202M"}
    b2 = b | {"tax_id": gstin("24", b["pan"])}
    save("02_two_businesses", b, {"tax": lambda p: tax(p, b, name="Verdane Textiles", kind="Partnership"), "pan": lambda p: pan(p, b), "bank": lambda p: cheque(p, b)}, {"form": {"tax_id": b2["tax_id"]}, "files": {"tax": lambda p: tax(p, b2)}}); register(b2)

    c = india(3, "27", "ZZZPD4303N", "Vikrant Deshmukh", "Deshmukh Engineering Works", "Shed 7, Bhosari MIDC", "Pune", "411026", "Vikrant Deshmukh", "deshmukh.engg.test@gmail.com", "+91 20 5550 0233", "38211900451", "SBIN0007104", entity_type="proprietor", msme="yes", udyam="UDYAM-MH-26-0043031")
    def c_bank(p): cheque(p, c); scan(p)
    save("03_owner_named_account", c, extra={"bank": c_bank, "msme": lambda p: sheet(p, "Udyam registration details", [("Udyam number", c["udyam"]), ("Enterprise name", c["trade_name"]), ("Enterprise type", "Micro"), ("Major activity", "Manufacturing")], "Micro, small and medium enterprises", (W, 360))}); register(c)

    e4 = india(4, "27", "ZZZFN4404P", "Nimbora Supplies LLP", "Nimbora", "Unit 3, Andheri East", "Mumbai", "400069", "Sanjay Kapoor", "hello@nimbora.example", "+91 22 5550 0244", "7012339911", "YESB0000991", entity_type="firm")
    save("04_linked_to_blocked", e4); register(e4)

    e = india(5, "29", "ZZZCH4505Q", "Halden Office Supplies Pvt Ltd", "Halden", "22 Residency Road", "Bengaluru", "560025", "Divya Rao", "billing@halden.example", "+91 80 5550 0255", "4312007799", "KKBK0008106")
    save("05_wrong_document", e, {"tax": lambda p: tax(p, e), "pan": lambda p: pan(p, e), "bank": lambda p: tax(p, e)}, {"files": {"bank": lambda p: cheque(p, e)}}); register(e)

    f = india(6, "07", "ZZZCC4606R", "Corvant Media Pvt Ltd", "Corvant", "14 Okhla Phase III", "New Delhi", "110020", "Arjun Mehra", "arjun@corvant.example", "+91 11 5550 0266", "000401556677", "ICIC0000004", supply="services", handles_data="no", account_holder="Arjun Mehra", payee="other", payee_reason="The director collects payments for now")
    save("06_company_personal_account", f); register(f, more=[("000401559900", f["legal_name"])])  # the company's own account, for when it is asked

    g = vendor(legal_name="Ashgrove Analytics Ltd", trade_name="Ashgrove", country="GB", tax_id=gstin("27", "ZZZCA4707S"), reg_number="00000471", address="9 Mill Lane", city="Leeds", postcode="LS1 4AB", contact_name="Helen Ward", email="finance@ashgrove.example", phone="+44 113 555 0277",
               account_number=iban("GB", "ASHG60161331926819"), bank_code="ASHGGB2L", supply="software", handles_data="yes", security="certified", owners="Helen Ward, Tom Ward")
    paper = lambda v, num, lab: lambda p: sheet(p, "VAT registration details", [(lab, num), ("Legal name", v["legal_name"]), ("Registration status", "Active")], "Value added tax")
    inc = lambda v, body="Company register": letter("Certificate of incorporation", [("Company name", v["legal_name"]), ("Company number", v["reg_number"])], body, "Registrar")
    save("07_wrong_country_format", g, {"tax": paper(g, "GB999470712", "VAT number"), "bank": lambda p: cheque(p, g), "incorporation": inc(g)}, {"form": {"tax_id": "GB999470712"}}); register(g | {"tax_id": "GB999470712"})

    h = india(8, "27", "ZZZCS4808T", "Solvane Chemicals Pvt Ltd", "Solvane", "Plot 61, Taloja MIDC", "Navi Mumbai", "410208", "Leela Menon", "accounts@solvane-chemicals.example", "+91 22 5550 0288", "007263400021177", "YESB0000726")
    save("08_stolen_identity", h, extra={"bank": lambda p: cheque(p, h, "Example Photo Editor 12")}); register(h, bank_name="Solvane Chemical Trading")

    i = india(9, "29", "ZZZCP4909U", "Pellmore Tools Pvt Ltd", "Pellmore", "5 Peenya 2nd Stage", "Bengaluru", "560058", "Nikhil Shetty", "accounts@pellmore.example", "+91 80 5550 0299", "4312007811", "KKBK0008106")
    save("09_register_down", i); register(i, down_first=True)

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
               bank_country="MU", bank_country_reason="Our holding company manages the group's cash", account_number="000012345550315", bank_code="TESSMUMU", owners="Lena Vogt")
    save("15_offshore_account", o, {"tax": paper(o, o["tax_id"], "VAT number"), "bank": lambda p: cheque(p, o), "incorporation": inc(o)}); register(o)

    q = india(16, "29", "ZZZCQ5616A", "Quillmark Labels Pvt Ltd", "Quillmark", "17 Hosur Road", "Bengaluru", "560068", "Farida Khan", "accounts@quillmark.example", "+91 80 5550 0316", "4312007816", "KKBK0008106")
    good = q["tax_id"]; save("16_gstin_typo", q | {"tax_id": good[:14] + ("7" if good[14] != "7" else "8")}, {"tax": lambda p: tax(p, q), "pan": lambda p: pan(p, q), "bank": lambda p: cheque(p, q)}, {"form": {"tax_id": good}}); register(q)

    r = india(17, "27", "ZZZCR5717B", "Rivanta Trade Links Pvt Ltd", "Rivanta", "Office 6, Kurla West", "Mumbai", "400070", "V. Nair", "rivanta.trade@example.com", "+91 22 5550 0317", "7012330317", "YESB0000991") | {"tax_id": "27RIVANTA57171Z", "pan": "RIVAN5717"}
    save("17_no_identity", r, {"tax": lambda p: tax(p, r), "pan": lambda p: pan(p, r), "bank": lambda p: cheque(p, r)})
    (OUT.parent / "data" / "demo_registry.json").write_text(json.dumps(REGISTRY, indent=1))
    print(len(list(OUT.rglob("*.pdf"))), "documents for", len(list(OUT.glob("[0-9]*"))), "test vendors")
