"""Sanctions screening against the US government's Consolidated Screening List, a free public file that combines the
Treasury, Commerce and State lists. Downloaded once a day.

A name match is never proof. Thousands of honest people share a name with someone on a list, so a match always goes
to a person and is never an automatic rejection."""
import csv, json, os, threading, time
from collections import defaultdict
from . import identity as I
from .store import DATA, VAR
from .util import ratio
import httpx

URL = "https://data.trade.gov/downloadable_consolidated_screening_list/v1/consolidated.csv"
CLOSE = 93       # percent alike
_state = {"names": [], "index": {}, "count": 0, "at": 0, "why": "not loaded yet"}
_lock = threading.Lock()


def key(name): return " ".join(sorted(I.core_name(name).split()))


def _index(rows):
    names, index = [], defaultdict(list)
    for name, source, about in rows:
        k = key(name)
        if len(k) < 4: continue
        for t in set(k.split()): index[t].append(len(names))
        names.append((k, name, source, about))
    return names, dict(index)


DEMO = _index([(r["name"], r["source"], r["about"]) for r in json.loads((DATA / "demo_watchlist.json").read_text())])


def _rows(text):
    csv.field_size_limit(10_000_000)
    for r in csv.DictReader(text):
        if r["type"] in ("Vessel", "Aircraft"): continue
        facts = [f"born {r['dates_of_birth']}" if r["dates_of_birth"] else "", f"nationality {r['nationalities']}" if r["nationalities"] else "", f"address {r['addresses'][:70]}" if r["addresses"] else ""]
        for i, n in enumerate([r["name"], *r["alt_names"].split(";")]):
            if n.strip(): yield n.strip(), r["source"].split(" - ")[0], ", ".join(x for x in ([f"another name for {r['name']}"] if i else []) + facts if x)


def load():
    """Fresh copy from disk if it is under a day old, otherwise from the source. Failing leaves the previous copy in use."""
    if os.getenv("WATCHLIST") == "off": _state["why"] = "switched off here"; return
    with _lock:
        if time.time() - _state["at"] < 86400: return
        f = VAR / "screening_list.csv"
        try:
            if not f.exists() or time.time() - f.stat().st_mtime > 86400:
                r = httpx.get(URL, timeout=60, follow_redirects=True); r.raise_for_status()
                if len(r.content) < 1_000_000: raise ValueError("short file")
                f.write_bytes(r.content)
            with open(f, encoding="utf-8-sig", newline="") as text: names, index = _index(_rows(text))  # row by row, to stay small
            _state.update(names=names, index=index, count=len(names), at=time.time(), why="")
        except Exception as e:
            _state["why"] = f"the screening list could not be downloaded ({type(e).__name__})"


def ready(): return _state["count"] > 0
def info(): return {"on": ready(), "count": _state["count"], "why": _state["why"]}


def _search(name, names, index):
    k = key(name); tokens = k.split(); best = {}
    for t in tokens:
        ids = index.get(t, [])
        if len(ids) > 4000: continue  # words such as "international" say nothing
        for i in ids:
            listed, shown, source, about = names[i]
            score = 100 if listed == k else 0 if len(tokens) == 1 or " " not in listed or abs(len(listed) - len(k)) > 8 else ratio(k, listed)
            if score >= CLOSE and score > best.get(shown, (0,))[0]: best[shown] = (score, source, about)
    return [{"name": name, "listed": n, "source": s, "score": round(sc), "about": ab} for n, (sc, s, ab) in sorted(best.items(), key=lambda x: -x[1][0])[:3]]


def screen(names, demo_vendor):
    names = list(dict.fromkeys(n.strip() for n in names if n and I.core_name(n)))
    if not ready(): load()
    hits = [h for n in names for h in _search(n, *DEMO)]
    if ready(): hits += [h for n in names for h in _search(n, _state["names"], _state["index"])]
    elif not demo_vendor and not hits: return {"state": "down", "why": _state["why"], "source": "US Consolidated Screening List", "names": names}
    src = f"US Consolidated Screening List, {_state['count']:,} names" if ready() else "Demo list"
    return {"state": "hit" if hits else "clear", "hits": hits, "names": names, "source": "Demo list" if hits and hits[0]["source"].startswith("Demo") else src}
