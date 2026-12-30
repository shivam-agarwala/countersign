"""Storage. One table of JSON records and one of uploaded files, in SQLite on your computer or in Postgres when
DATABASE_URL is set. Each browser gets its own workspace, so visitors never see or disturb each other's work."""
import csv, hashlib, json, os, secrets, sqlite3, threading, time, uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA, SAMPLES = ROOT / "data", ROOT / "samples"
VAR = Path(os.getenv("COUNTERSIGN_VAR", ROOT / "var")); (VAR / "pages").mkdir(parents=True, exist_ok=True)
POLICY = json.loads((DATA / "policy.json").read_text())
_lock = threading.RLock()


class _Sqlite:
    """For running on one computer: a file on disk, nothing to install."""
    keeps = "a temporary file on this server" if os.getenv("DATABASE_URL") else "a file on this server"
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript("create table if not exists records(kind text, ws text, id text, at real, data text, primary key(kind, ws, id)); create index if not exists by_ws on records(kind, ws, at); create table if not exists blobs(sha text primary key, data blob);")
    def run(self, q, args=(), rows=False):
        with _lock, self.db: c = self.db.execute(q, args); return c.fetchall() if rows else None


class _Postgres:
    """For hosting: free servers wipe their disk when they sleep, a database does not."""
    keeps = "a database"
    def __init__(self, url):
        self.url, self.db = url, None
        for t in ("records(kind text, ws text, id text, at double precision, data text, primary key(kind, ws, id))", "blobs(sha text primary key, data bytea)"): self.run("create table if not exists " + t)
        self.run("create index if not exists by_ws on records(kind, ws, at)")
    def run(self, q, args=(), rows=False):
        import psycopg
        with _lock:
            for attempt in (1, 2, 3):
                try:
                    if self.db is None or self.db.closed: self.db = psycopg.connect(self.url, autocommit=True, connect_timeout=10, keepalives_idle=30)
                    c = self.db.execute(q.replace("?", "%s"), args); return c.fetchall() if rows else None
                except (psycopg.OperationalError, psycopg.InterfaceError):  # the connection dropped: open a new one
                    try: self.db and self.db.close()
                    finally: self.db = None
                    if attempt == 3: raise
                    time.sleep(attempt)


class _Records:
    def __init__(self, engine): self.e = engine
    def put(self, kind, ws, id, value): self.e.run("insert into records values(?,?,?,?,?) on conflict(kind, ws, id) do update set data=excluded.data", (kind, ws, id, time.time(), json.dumps(value)))
    def get(self, kind, ws, id): r = self.e.run("select data from records where kind=? and ws=? and id=?", (kind, ws, id), True); return json.loads(r[0][0]) if r else None
    def all(self, kind, ws=None): return [json.loads(r[0]) for r in (self.e.run("select data from records where kind=? and ws=? order by at, id", (kind, ws), True) if ws else self.e.run("select data from records where kind=?", (kind,), True))]
    def count(self, kind, ws): return self.e.run("select count(*) from records where kind=? and ws=?", (kind, ws), True)[0][0]
    def delete(self, kind, ws, id): self.e.run("delete from records where kind=? and ws=? and id=?", (kind, ws, id))
    def clear(self, ws): self.e.run("delete from records where ws=?", (ws,))


def _engine():
    """A new or waking database can take a minute to answer. If it never does, the site still works, from a local file."""
    if url := os.getenv("DATABASE_URL"):
        for wait in (3, 5, 7, 10, 10, 0):
            try: return _Postgres(url)
            except Exception as e: print("The database did not answer:", type(e).__name__, flush=True); time.sleep(wait)
        print("Continuing with a local file. Records will not be kept when the server sleeps.", flush=True)
    return _Sqlite(VAR / "countersign.db")


db = _Records(_engine())


# ---- uploaded files, stored once however often they are sent. The documents of the test vendors ship with the app.
def sha(content): return hashlib.sha256(content).hexdigest()
_shipped = {}
def shipped():
    if not _shipped: _shipped.update({sha(p.read_bytes()): p for p in SAMPLES.rglob("*.pdf")})
    return _shipped
def put_file(content):
    h = sha(content)
    if h not in shipped(): db.e.run("insert into blobs values(?,?) on conflict(sha) do nothing", (h, content))
    return h
def get_file(h):
    if h in shipped(): return shipped()[h].read_bytes()
    r = db.e.run("select data from blobs where sha=?", (h,), True); return bytes(r[0][0]) if r else None


def _csv(name):
    with open(DATA / name, newline="") as f: return list(csv.DictReader(f))


STAFF = _csv("staff.csv")


SEED = DATA / "seed.json"  # applications already processed, so a new workspace opens with a history


def ensure_workspace(ws):
    if db.get("workspace", ws, ws): return
    with _lock:
        if db.get("workspace", ws, ws): return
        for v in _csv("vendors.csv"): db.put("vendor", ws, v["vendor_id"], v | {"history": []})
        db.put("workspace", ws, ws, {"at": time.time()})
        if SEED.exists() and os.getenv("SEED") != "off":
            d = json.loads(SEED.read_text()); ids = {}
            for r in d["runs"]:
                ids[r["id"]] = r["id"] = uuid.uuid4().hex[:12]; back = time.time() - r.pop("ago") - r["created"]; r["token"] = secrets.token_urlsafe(18)
                for k in ("created", "updated"): r[k] += back
                for l in r["log"]: l["at"] += back
                save_run(r | {"ws": ws})
            for v in d["vendors"]: db.put("vendor", ws, v["vendor_id"], v | {"run_id": ids[v["run_id"]]})


def reset(ws):
    keep = (db.get("workspace", ws, ws) or {}).get("invite")  # an invitation already sent must keep working
    db.clear(ws); ensure_workspace(ws)
    if keep: db.put("workspace", ws, ws, db.get("workspace", ws, ws) | {"invite": keep})


def save_run(r): db.put("run", r["ws"], r["id"], r); db.put("token", "", r["token"], {"ws": r["ws"], "id": r["id"]})
def get_run(ws, id): return db.get("run", ws, id)
def index_ref(r): db.put("ref", "", f"{r['id'][:6]} {r['form']['email'].strip().lower()}", {"token": r["token"]})  # so a vendor can find an application by reference and email
def find_ref(ws, ref, email):
    if (k := db.get("ref", "", f"{ref} {email}")) and by_token(k["token"]): return k["token"]
    return next((r["token"] for r in list_runs(ws) if r["id"][:6] == ref and r["form"]["email"].strip().lower() == email), None)
def by_token(t): k = db.get("token", "", t); return get_run(k["ws"], k["id"]) if k else None
def list_runs(ws): return sorted(db.all("run", ws), key=lambda r: -r["created"])
def vendors(ws): return sorted(db.all("vendor", ws), key=lambda v: int(v["vendor_id"][2:]))
def get_vendor(ws, id): return db.get("vendor", ws, id)


def add_vendor(ws, form, run_id):
    if v := next((v for v in vendors(ws) if v.get("run_id") == run_id), None): return v["vendor_id"]  # the check was interrupted after this point and ran again
    id = f"V-{1 + max(int(v['vendor_id'][2:]) for v in vendors(ws))}"
    db.put("vendor", ws, id, {k: form[k] for k in ("legal_name", "trade_name", "country", "entity_type", "tax_id", "pan", "account_number", "bank_code", "email", "phone", "owners")} | {"vendor_id": id, "status": "approved", "note": "", "run_id": run_id, "history": []})
    return id


def change_account(ws, id, form, run_id):
    v = get_vendor(ws, id); v["history"].append({"account_number": v["account_number"], "bank_code": v["bank_code"], "until": time.time(), "run_id": run_id})
    db.put("vendor", ws, id, v | {"account_number": form["account_number"], "bank_code": form["bank_code"]}); return id


def clear_case(ws, key):
    """Running a test case again starts it afresh: its earlier runs go, and so does whatever they changed in the vendor list."""
    for r in [r for r in list_runs(ws) if r["sample"] == key]:
        if r["status"] in ("queued", "running"): raise ValueError("This case is still running.")
        db.delete("run", ws, r["id"]); db.delete("token", "", r["token"])
        if r["vendor_id"] and (v := get_vendor(ws, r["vendor_id"])):
            if v.get("run_id") == r["id"]: db.delete("vendor", ws, v["vendor_id"])
            elif old := next((h for h in v["history"] if h["run_id"] == r["id"]), None): db.put("vendor", ws, v["vendor_id"], v | {"account_number": old["account_number"], "bank_code": old["bank_code"], "history": [h for h in v["history"] if h is not old]})
