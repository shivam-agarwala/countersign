"""Is this an address that can receive email? A real question, not only a matter of an @ sign: the domain is looked up."""
import re
import httpx

COMMON = ["gmail.com", "yahoo.com", "yahoo.co.in", "outlook.com", "hotmail.com", "icloud.com", "rediffmail.com"]
RESERVED = (".example", ".test", ".invalid", ".localhost", "example.com", "example.org", "example.net")  # set aside for fictional addresses
_known = {}


def _slip(a, b):
    """One letter missing, added, changed or swapped with its neighbour."""
    if a == b: return False
    if len(a) == len(b): d = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]; return len(d) == 1 or len(d) == 2 and d[1] == d[0] + 1 and a[d[0]] == b[d[1]] and a[d[1]] == b[d[0]]
    s, l = sorted((a, b), key=len); return len(l) - len(s) == 1 and any(l[:i] + l[i + 1:] == s for i in range(len(l)))


def meant(address):
    """'gmial.com' was probably 'gmail.com'."""
    who, _, d = address.lower().rpartition("@"); hit = None if d in COMMON else next((c for c in COMMON if _slip(d, c)), None); return f"{who}@{hit}" if hit else None


def receives(address):
    """True, False, or None when nobody could tell. Never slows the form down by more than two seconds, and only once per domain."""
    d = address.lower().rpartition("@")[2]
    if not d or d.endswith(RESERVED): return None
    if d not in _known:
        try:
            r = httpx.get("https://dns.google/resolve", params={"name": d, "type": "MX"}, timeout=2); r.raise_for_status(); j = r.json()
            hosts = [str(a.get("data", "")).split()[-1] for a in j.get("Answer", []) if a.get("type") == 15 and a.get("data")]
            _known[d] = False if j.get("Status") == 3 or hosts and all(h == "." for h in hosts) else True if hosts else None
        except (httpx.HTTPError, ValueError, IndexError): return None
    return _known[d]
