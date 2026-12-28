"""When are two business names the same business?"""
from . import identity as I
from .util import ratio

NEAR = 92  # percent alike before a difference counts as a spelling slip


def same_name(a, b):
    """exact, near (a spelling slip), kind (same words, different type of business) or no."""
    if I.name_key(a) == I.name_key(b): return "exact"
    if I.core_name(a) and I.core_name(a) == I.core_name(b): return "kind"
    ends = lambda s: [w for w in I.name_words(s) if w in I._KIND]
    return "near" if ends(a) == ends(b) and ratio(I.name_key(a), I.name_key(b)) >= NEAR else "no"


def matches(shown, real):
    """Banks shorten long names, so a clean cut-off of the real name counts as the same name."""
    k, r = I.name_key(shown), I.name_key(real)
    return bool(k and r) and (same_name(shown, real) in ("exact", "near") or (len(k) >= 18 and r.startswith(k)))


def owns_account(holder, f):
    """A sole proprietor and the business are one person in law, so either name is fine. A company must be paid in its own name."""
    return matches(holder, f["legal_name"]) or (f["entity_type"] == "proprietor" and bool(f["trade_name"]) and matches(holder, f["trade_name"]))
