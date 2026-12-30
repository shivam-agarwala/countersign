"""Indian banks and branches. The list of every IFSC in use ships with the app, so a branch can be checked without a
network call. Branch names and cities come from a free public service and are only used for display."""
import json, re, threading
import httpx
from .store import DATA
from .util import squash

_D = json.loads((DATA / "banks.json").read_text())
GROUPS, OTHER_NAMES, _NAMES, _SUBLETS = _D["groups"], _D["other_names"], _D["names"], _D["sublets"]
LISTED = {code: name for _, rows in GROUPS for code, name in rows}
CHOICES = LISTED | {"other": "My bank is not listed"}
_BRANCHES = {bank: {f"{x:06d}" if isinstance(x, int) else str(x).rjust(6, "0") for x in rows} for bank, rows in _D["branches"].items()}
COUNT = sum(map(len, _BRANCHES.values())); del _D
# Banks that no longer exist. Their old branch codes were withdrawn after the merger.
MERGED = {"ALLA": ("Allahabad Bank", "Indian Bank"), "ANDB": ("Andhra Bank", "Union Bank of India"), "BKDN": ("Dena Bank", "Bank of Baroda"), "CORP": ("Corporation Bank", "Union Bank of India"), "LAVB": ("Lakshmi Vilas Bank", "DBS Bank India"),
          "ORBC": ("Oriental Bank of Commerce", "Punjab National Bank"), "SYNB": ("Syndicate Bank", "Canara Bank"), "UTBI": ("United Bank of India", "Punjab National Bank"), "VIJB": ("Vijaya Bank", "Bank of Baroda")}
_cache, _lock = {}, threading.Lock()


def bank_of(ifsc): c = squash(ifsc)[:4]; return LISTED.get(c) or _NAMES.get(c)
def exists(ifsc): c = squash(ifsc); return c[5:] in _BRANCHES.get(c[:4], ())
def host_name(ifsc): c = squash(ifsc); return _NAMES.get(_SUBLETS.get(c) or _SUBLETS.get(c[:7]) or "")  # a cooperative bank using a larger bank's code


def branch(ifsc):
    """{bank, branch, city, code} for a branch that exists, otherwise None. Works without the network, with less detail."""
    c = squash(ifsc)
    if not exists(c): return None
    if c not in _cache:
        try:
            r = httpx.get(f"https://ifsc.razorpay.com/{c}", timeout=3); r.raise_for_status(); j = r.json()
            tidy = lambda s: re.sub(r"\s+", " ", str(s or "")).strip().title()
            with _lock: _cache[c] = {"branch": tidy(j.get("BRANCH")), "city": {"Greater Bombay": "Mumbai"}.get(c_ := tidy(j.get("CENTRE") or j.get("CITY")), c_)}
        except (httpx.HTTPError, ValueError): return {"bank": host_name(c) or bank_of(c), "branch": "", "city": "", "code": c[5:]}
    return {"bank": host_name(c) or bank_of(c), "code": c[5:]} | _cache[c]


def describe(b):
    """One line for people. Shared codes name the bank again as the branch, which says nothing new."""
    at = "" if squash(b["branch"]).startswith(squash(b["bank"])[:10]) else b["branch"]
    return ", ".join(dict.fromkeys(x for x in (b["bank"], at and (at if at.lower().endswith("branch") else at + " branch"), b["city"]) if x)) + f" (branch code {b['code']})"
