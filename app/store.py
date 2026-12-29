"""Storage. One small table of JSON records in SQLite, plus files on disk. Each browser gets its own workspace, so
visitors never see or disturb each other's work."""
import csv, json, os, sqlite3, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA, SAMPLES = ROOT / "data", ROOT / "samples"
VAR = Path(os.getenv("COUNTERSIGN_VAR", ROOT / "var")); (VAR / "files").mkdir(parents=True, exist_ok=True)
POLICY = json.loads((DATA / "policy.json").read_text())
_lock = threading.RLock()


class _Sqlite:
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript("create table if not exists records(kind text, ws text, id text, at real, data text, primary key(kind, ws, id)); create index if not exists by_ws on records(kind, ws, at);")
    def put(self, kind, ws, id, value):
        with _lock, self.db: self.db.execute("insert into records values(?,?,?,?,?) on conflict(kind, ws, id) do update set data=excluded.data", (kind, ws, id, time.time(), json.dumps(value)))
    def get(self, kind, ws, id):
        with _lock: r = self.db.execute("select data from records where kind=? and ws=? and id=?", (kind, ws, id)).fetchone()
        return json.loads(r[0]) if r else None
    def all(self, kind, ws=None):
        q = ("select data from records where kind=? and ws=? order by at, rowid", (kind, ws)) if ws else ("select data from records where kind=?", (kind,))
        with _lock: return [json.loads(r[0]) for r in self.db.execute(*q)]
    def count(self, kind, ws):
        with _lock: return self.db.execute("select count(*) from records where kind=? and ws=?", (kind, ws)).fetchone()[0]
    def delete(self, kind, ws, id):
        with _lock, self.db: self.db.execute("delete from records where kind=? and ws=? and id=?", (kind, ws, id))
    def clear(self, ws):
        with _lock, self.db: self.db.execute("delete from records where ws=?", (ws,))


db = _Sqlite(VAR / "countersign.db")


def _csv(name):
    with open(DATA / name, newline="") as f: return list(csv.DictReader(f))


STAFF = _csv("staff.csv")


def ensure_workspace(ws):
    if db.get("workspace", ws, ws): return
    with _lock:
        for v in _csv("vendors.csv"): db.put("vendor", ws, v["vendor_id"], v | {"history": []})
        db.put("workspace", ws, ws, {"at": time.time()})


def reset(ws):
    for r in list_runs(ws):
        for f in (VAR / "files").glob(r["id"] + "_*"): f.unlink(missing_ok=True)
    keep = (db.get("workspace", ws, ws) or {}).get("invite")  # an invitation already sent must keep working
    db.clear(ws); ensure_workspace(ws)
    if keep: db.put("workspace", ws, ws, db.get("workspace", ws, ws) | {"invite": keep})


def save_run(r): db.put("run", r["ws"], r["id"], r); db.put("token", "", r["token"], {"ws": r["ws"], "id": r["id"]})
def get_run(ws, id): return db.get("run", ws, id)
def by_token(t): k = db.get("token", "", t); return get_run(k["ws"], k["id"]) if k else None
def list_runs(ws): return sorted(db.all("run", ws), key=lambda r: -r["created"])
def vendors(ws): return sorted(db.all("vendor", ws), key=lambda v: int(v["vendor_id"][2:]))
def get_vendor(ws, id): return db.get("vendor", ws, id)


def add_vendor(ws, form, run_id):
    id = f"V-{1 + max(int(v['vendor_id'][2:]) for v in vendors(ws))}"
    db.put("vendor", ws, id, {k: form[k] for k in ("legal_name", "trade_name", "country", "entity_type", "tax_id", "pan", "account_number", "bank_code", "email", "phone")} | {"vendor_id": id, "status": "approved", "note": "", "run_id": run_id, "history": []})
    return id


def change_account(ws, id, form, run_id):
    v = get_vendor(ws, id); v["history"].append({"account_number": v["account_number"], "bank_code": v["bank_code"], "until": time.time(), "run_id": run_id})
    db.put("vendor", ws, id, v | {"account_number": form["account_number"], "bank_code": form["bank_code"]}); return id


def clear_case(ws, key):
    """Running a test case again starts it afresh: its earlier runs go, and so does whatever they changed in the vendor list."""
    for r in [r for r in list_runs(ws) if r["sample"] == key]:
        if r["status"] in ("queued", "running"): raise ValueError("This case is still running.")
        for f in (VAR / "files").glob(r["id"] + "_*"): f.unlink(missing_ok=True)
        db.delete("run", ws, r["id"]); db.delete("token", "", r["token"])
        if r["vendor_id"] and (v := get_vendor(ws, r["vendor_id"])):
            if v.get("run_id") == r["id"]: db.delete("vendor", ws, v["vendor_id"])
            elif old := next((h for h in v["history"] if h["run_id"] == r["id"]), None): db.put("vendor", ws, v["vendor_id"], v | {"account_number": old["account_number"], "bank_code": old["bank_code"], "history": [h for h in v["history"] if h is not old]})


def recover():
    """Runs in flight when the server stopped are marked failed, not left spinning."""
    for r in db.all("run"):
        if r["status"] in ("queued", "running"): r["status"], r["error"] = "failed", "The server restarted during this check. Send it again."; save_run(r)
