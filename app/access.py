"""The way into the team dashboard. Without TEAM_PASSWORD, one click on the team page is enough: right for a demonstration,
where every browser has its own workspace and all data is fictional. Set TEAM_PASSWORD on the server and the same page asks
for a name and that password instead, every team request needs it, and the name is recorded beside each decision.

A signed cookie proves the sign-in. Its key comes from the password, so changing the password signs everybody out."""
import base64, functools, hashlib, hmac, json, os, time

COOKIE, HOURS, TRIES, WINDOW = "team", 12, 8, 15 * 60
_failed = {}  # who is trying: [times of wrong passwords]


def password(): return os.getenv("TEAM_PASSWORD", "").strip()
def needed(): return bool(password())


@functools.lru_cache(4)
def _key(pw): return hashlib.pbkdf2_hmac("sha256", pw.encode(), b"countersign team cookie", 300_000)
def _sign(text): return base64.urlsafe_b64encode(hmac.new(_key(password()), text.encode(), hashlib.sha256).digest()).decode().rstrip("=")


def issue(name):
    text = base64.urlsafe_b64encode(json.dumps({"name": name, "until": int(time.time()) + HOURS * 3600}).encode()).decode().rstrip("=")
    return f"{text}.{_sign(text)}"


def who(cookie):
    """The name of the person signed in, or None."""
    if not needed(): return "Reviewer"
    if not cookie or cookie.count(".") != 1: return None
    text, given = cookie.split(".")
    if not hmac.compare_digest(_sign(text).encode(), given.encode("utf-8", "replace")): return None
    d = json.loads(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))); return d["name"] if d["until"] > time.time() else None


def sign_in(name, given, caller):
    """Returns (cookie, None) or (None, why not). Wrong passwords are counted, so nobody can keep guessing."""
    if not needed(): return "entered", None
    now = time.time(); recent = _failed[caller] = [t for t in _failed.get(caller, []) if t > now - WINDOW]
    if len(recent) >= TRIES: return None, "Too many attempts. Try again in 15 minutes."
    name = " ".join(str(name or "").split())[:60]
    if len(name) < 2 or not any(c.isalpha() for c in name): return None, "Enter your name."
    if not hmac.compare_digest(str(given or "").strip().encode(), password().encode()): recent.append(now); return None, "Incorrect password."
    _failed.pop(caller, None); return issue(name), None
