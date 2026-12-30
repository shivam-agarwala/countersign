"""Small shared helpers."""
import re
from datetime import datetime

# Characters people and scanners confuse. Folding them makes "O318" and "0318" the same number.
_CONFUSABLE = str.maketrans({"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2"})


def squash(s): return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def canon(s):
    """Squashed, with lookalike characters folded."""
    return squash(s).translate(_CONFUSABLE)


def account(s):
    """Account numbers compare without leading zeros: banks print 38211900512 and 00000038211900512 for the same account."""
    return canon(s).lstrip("0")


def ratio(a, b):
    """How alike two strings are, 0 to 100: twice the longest shared sequence, over the combined length."""
    if a == b: return 100.0
    if not a or not b: return 0.0
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0]
        for j, y in enumerate(b): cur.append(prev[j] + 1 if x == y else max(prev[j + 1], cur[j]))
        prev = cur
    return 200.0 * prev[-1] / (len(a) + len(b))


_DATES = ["%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d-%b-%Y", "%d/%m/%y", "%B %d %Y", "%b %d %Y"]


def parse_date(s):
    """ISO date or None. Numeric dates are read day first, the Indian convention."""
    t = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", re.sub(r"[,\s]+", " ", str(s or "")).strip())
    for f in _DATES:
        try: return datetime.strptime(t, f).date().isoformat()
        except ValueError: pass
    return None
