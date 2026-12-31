"""When are two business names the same business?

Only an exact match is accepted automatically. Legal suffixes, punctuation, M/s and capital letters are ignored first,
because banks and tax offices print those differently. Anything else, even one letter, goes to somebody."""
from . import identity as I
from .util import canon, ratio

NEAR = 88  # percent alike. Close enough to be a slip, so it is worded as a difference in spelling and not as another business


def same_name(a, b):
    """exact, near (a slip, initials or word order), kind (same words, different type of business) or no."""
    x, y = I.name_words(a), I.name_words(b)
    if not x or not y: return "no"
    if x == y or canon("".join(x)) and canon("".join(x)) == canon("".join(y)): return "exact"
    if I.core_name(a) and I.core_name(a) == I.core_name(b): return "kind"
    if _shortened(x, y): return "near"
    if [w for w in x if w in I._KIND] != [w for w in y if w in I._KIND]: return "no"
    if sorted(x) == sorted(y) or _initials(x, y): return "near"
    return "near" if ratio(" ".join(x), " ".join(y)) >= NEAR or ratio("".join(x), "".join(y)) >= NEAR else "no"


def _initials(x, y):
    """Rohan K Mehta and Rohan Kumar Mehta, or Rohan Mehta."""
    short, long = sorted((x, y), key=lambda w: (len(w), sum(map(len, w))))
    if len(long) - len(short) == 1 and len(short) >= 2: return short[0] == long[0] and short[-1] == long[-1] and all(w in long for w in short)
    return len(x) == len(y) > 1 and all(a == b or min(len(a), len(b)) == 1 and a[0] == b[0] for a, b in zip(x, y)) and any(len(a) > 1 and a == b for a, b in zip(x, y))


def _shortened(x, y):
    """RAO INTL for Rao International, or a long name that the bank stopped printing. Near, not exact: a shorter name can hide a different company."""
    short = lambda a, b: len(a) >= 3 and a[0] == b[0] and len(a) < len(b) and all(c in it for it in [iter(b)] for c in a)
    if len(x) == len(y) and x[0][0] == y[0][0]:
        pairs = [(a, b) for a, b in zip(x, y) if a != b]
        if pairs and len(pairs) < len([w for w in x if w not in I._KIND]) and all(not {a, b} & I._KIND and (short(a, b) or short(b, a)) for a, b in pairs): return True
    s, r = sorted((x, y), key=len); n = len(s)
    return n < len(r) and len(" ".join(s)) >= 20 and s[:-1] == r[:n - 1] and r[n - 1].startswith(s[-1]) and not set(s) & I._KIND


def cut_off(shown, real):
    """Banks print a limited number of characters. A cut inside the legal suffix loses nothing. A cut anywhere else could
    hide the word that tells two companies apart, so it does not count."""
    s, r = I.name_words(shown), I.name_words(real); n = len(s)
    if len(" ".join(s)) < 20 or n > len(r) or s[:-1] != r[:n - 1]: return False
    return (s[-1] == r[n - 1] and n < len(r) or s[-1] != r[n - 1] and r[n - 1] in I._KIND and r[n - 1].startswith(s[-1])) and all(w in I._KIND for w in r[n:])


def matches(shown, real): return same_name(shown, real) == "exact" or cut_off(shown, real)


def was(name, f):
    """The vendor's earlier name. f["_was"] is only there after a document has shown both names."""
    return bool(f.get("_was")) and matches(name, f["_was"])


def is_vendor(name, f): return matches(name, f["legal_name"]) or was(name, f)


def both_names(text, old, new):
    """Does a document mention both? The longer name is taken out first, so that Orchid Foods is not found inside New Orchid Foods."""
    t, found = f" {' '.join(I.name_words(text))} ", {}
    for n in sorted((old, new), key=len, reverse=True): w = f" {' '.join(I.name_words(n))} "; found[n] = bool(w.strip()) and w in t; t = t.replace(w, "  |  ")
    return found[old] and found[new] and same_name(old, new) != "exact"


def difference(a, b):
    """The words that differ, for the person who has to judge it."""
    x, y = I.name_words(a), I.name_words(b); p, q = [w for w in x if w not in y], [w for w in y if w not in x]
    return f"{' '.join(p) or 'nothing'} against {' '.join(q) or 'nothing'}" if p or q else "the order of the words"


def owns_account(holder, f):
    """A sole proprietor and the business are one person in law, so either name is fine. A company must be paid in its own name."""
    return is_vendor(holder, f) or (f["entity_type"] == "proprietor" and bool(f["trade_name"]) and matches(holder, f["trade_name"]))
def nearly_owns(holder, f): return same_name(holder, f["legal_name"]) == "near" or f["entity_type"] == "proprietor" and bool(f["trade_name"]) and same_name(holder, f["trade_name"]) == "near"
