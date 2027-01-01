"""Outside checks: does the tax register know this business, whose name does the bank have, and is anyone on a sanctions list?

Sources, each named on screen beside its answer:
  * Cashfree Secure ID     Indian GSTINs, PANs and bank accounts. Needs an API key.
  * VIES                   the EU's own VAT register. Free, no key.
  * Consolidated Screening List   US sanctions lists. Free, no key.
  * Test registry          answers for the test vendors only.

If a source does not answer, the application goes to a reviewer. It is never approved unverified."""
import base64, json, os, re, time
from . import identity as I, watchlist
from .store import DATA
from .util import account, squash
import httpx

HOSTS = {"sandbox": "https://sandbox.cashfree.com/verification", "production": "https://api.cashfree.com/verification"}
VIES = "https://ec.europa.eu/taxation_customs/vies/rest-api/ms/{}/vat/{}"
DEMO = json.loads((DATA / "demo_registry.json").read_text())


def mode(): return "production" if os.getenv("CASHFREE_ENV") == "production" else "sandbox"
def configured(): return bool(os.getenv("CASHFREE_CLIENT_ID") and os.getenv("CASHFREE_CLIENT_SECRET"))
def source_name(): return "Cashfree" + (" test mode" if mode() == "sandbox" else "")
def is_demo_vendor(f): return "ZZZ" in (squash(f["tax_id"])[2:5], squash(f["pan"])[:3]) or squash(f["tax_id"]) in DEMO


def _headers():
    h = {"x-client-id": os.environ["CASHFREE_CLIENT_ID"], "x-client-secret": os.environ["CASHFREE_CLIENT_SECRET"]}
    if pem := os.getenv("CASHFREE_PUBLIC_KEY"):  # needed when the server has no fixed IP address to allowlist
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        key = serialization.load_pem_public_key(pem.replace("\\n", "\n").encode())
        msg = f"{os.environ['CASHFREE_CLIENT_ID']}.{int(time.time())}".encode()
        h["x-cf-signature"] = base64.b64encode(key.encrypt(msg, padding.OAEP(padding.MGF1(hashes.SHA1()), hashes.SHA1(), None))).decode()
    return h


# What our side did wrong, in words the person running this can act on.
SETUP = {"ip_validation_failed": "the provider does not recognise this server's address. Allowlist it or set CASHFREE_PUBLIC_KEY", "authentication_failed": "the API key or signature was not accepted",
         "insufficient_balance": "the provider account has no balance", "invalid_request": "this service is not enabled on the provider account", "x-client-secret_value_invalid": "a test key is being used in production"}


def _call(path, body):
    """Returns (json, None) or (None, reason)."""
    for attempt in range(2):
        try: r = httpx.post(HOSTS[mode()] + path, headers=_headers(), json=body, timeout=20)
        except httpx.TimeoutException: return None, "the provider took too long to answer"  # not retried: a bank check may already be running
        except (httpx.HTTPError, ValueError) as e: return None, f"the provider could not be reached ({type(e).__name__})"
        try: j = r.json()
        except ValueError: j = {}
        if r.status_code == 200 and isinstance(j, dict): return j, None
        code = str(j.get("code") or "") if isinstance(j, dict) else ""
        if r.status_code in (429, 500, 502, 503) and attempt == 0: time.sleep(0.8); continue
        if r.status_code in (400, 422) and re.search(r"(GSTIN|ifsc|bank_account|pan)_", code): return {"_refused": code}, None
        return None, SETUP.get(code) or f"the provider returned an error ({code or r.status_code})"
    return None, "the provider is not answering"


def lookup_gst(gstin):
    j, down = _call("/gstin", {"GSTIN": squash(gstin)}); src = {"source": source_name()}
    if down: return src | {"state": "down", "why": down}
    if not j.get("valid"): return src | {"state": "missing", "why": j.get("message") or j.get("_refused") or ""}
    return src | {"state": "found", "legal_name": j.get("legal_name_of_business"), "trade_name": j.get("trade_name_of_business"), "status": j.get("gst_in_status"), "address": j.get("principal_place_address")}


def lookup_pan(pan):
    """The name that the Income Tax Department has for this PAN. A PAN never changes, so it also ties an earlier name to a new one."""
    j, down = _call("/pan", {"pan": squash(pan)}); src = {"source": source_name()}
    if down: return src | {"state": "down", "why": down}
    return src | ({"state": "found", "legal_name": j.get("registered_name")} if j.get("valid") else {"state": "missing", "why": j.get("message") or j.get("_refused") or ""})


def lookup_vies(vat):
    v = squash(vat); src = {"source": "VIES, the EU VAT register"}
    try:
        r = httpx.get(VIES.format(v[:2], v[2:]), timeout=15); r.raise_for_status(); j = r.json()
    except Exception as e: return src | {"state": "down", "why": f"the EU register could not be reached ({type(e).__name__})"}
    if j.get("isValid"):
        real = lambda k: None if (j.get(k) or "---").strip("- ") == "" else j[k]
        return src | {"state": "found", "legal_name": real("name"), "status": "Active", "address": real("address")}
    if j.get("userError") == "INVALID": return src | {"state": "missing", "why": "not registered"}
    return src | {"state": "down", "why": f"the country's register is not answering ({j.get('userError')})"}


def lookup_bank(number, ifsc, name=""):
    src = {"source": source_name()}
    j, down = _call("/bank-account/sync", {"bank_account": squash(number), "ifsc": squash(ifsc)} | ({"name": n} if (n := re.sub(r"[^A-Za-z0-9 .\-/&]", " ", name).strip()[:100]) else {}))
    if down: return src | {"state": "down", "why": down}
    code = str(j.get("account_status_code") or j.get("_refused") or "")
    if j.get("account_status") == "VALID": return src | {"state": "valid", "name": j.get("name_at_bank"), "bank": j.get("bank_name")}
    if "IFSC" in code.upper(): return src | {"state": "bad_ifsc", "why": code}
    if code == "INVALID_ACCOUNT_FAIL" or "bank_account" in code: return src | {"state": "invalid", "why": code}
    if code in ("ACCOUNT_BLOCKED", "FRAUD_ACCOUNT", "NRE_ACCOUNT_FAIL"): return src | {"state": "blocked", "why": code}
    return src | {"state": "down", "why": f"the bank did not confirm ({code or 'no status'})"}


NA = {"state": "n/a", "source": ""}


def look_up(f, tries, kind="new", had=None):
    """tries counts earlier attempts for this submission, so the test registry can recover from its planned outage.
    had is the answer so far. Only the services that did not respond are asked again."""
    keep = lambda k, ask: had[k] if had and had[k]["state"] != "down" else ask()
    need_pan = f["country"] == "IN" and kind == "new" and bool(f["pan"]) and (not f["tax_id"] or bool(f.get("_was")))  # without a GSTIN, or after a change of name
    demo = is_demo_vendor(f)
    watch = keep("watch", lambda: watchlist.screen([f["legal_name"], f["trade_name"], f["account_holder"], *re.split(r"[,;\n]+", f["owners"])], demo))
    if demo:
        src, d = {"source": "Test registry"}, DEMO.get(squash(f["tax_id"]) or squash(f["pan"]), {})
        if d.get("off"): tax = bank = pan = {"state": "off", "why": "", "source": ""}
        elif tries < d.get("down", 0): tax = bank = pan = src | {"state": "down", "why": "the service timed out"}
        else:
            tax, pan = (src | (d.get(k) or {"state": "missing", "why": ""}) for k in ("tax", "pan"))
            hit = next((b for b in d.get("banks", []) if account(b["account"]) == account(f["account_number"])), None)
            bank = src | ({"state": "invalid", "why": "account not found"} if not hit else {"state": "blocked", "why": hit["blocked"]} if hit.get("blocked") else {"state": "valid", "name": hit["name"]})
        if f["bank_country"] != "IN": bank = NA
        if not f["tax_id"]: tax = NA
    else:
        off = {"state": "off", "why": "no provider is connected", "source": "Not connected"}
        tax = keep("tax", lambda: NA if not f["tax_id"] else lookup_vies(f["tax_id"]) if f["country"] in I.EU else NA if f["country"] != "IN" else lookup_gst(f["tax_id"]) if configured() else off)
        bank = keep("bank", lambda: NA if f["bank_country"] != "IN" else lookup_bank(f["account_number"], f["bank_code"], f["account_holder"]) if configured() else off)
        pan = keep("pan", lambda: NA if not need_pan else lookup_pan(f["pan"]) if configured() else off)
    if kind == "bank_change": tax = NA
    return {"tax": tax, "bank": bank, "pan": pan if need_pan else NA, "watch": watch}
