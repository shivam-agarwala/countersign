"""Team sign-in. One password, set as TEAM_PASSWORD on the server and never written in the code. Each person also gives
their name, which is recorded beside every decision they make.

A signed cookie proves the sign-in. Its key comes from the password, so changing the password signs everybody out."""
import base64, functools, hashlib, hmac, json, os, time

COOKIE, HOURS, TRIES, WINDOW = "team", 12, 8, 15 * 60
_failed = {}  # who is trying: [times of wrong passwords]


def password(): return os.getenv("TEAM_PASSWORD", "").strip()
def hosted(): return bool(os.getenv("RENDER") or os.getenv("DATABASE_URL"))
def state():
    """on: a password is needed. off: none is set and this is somebody's own computer. locked: none is set on a public server, so nobody gets in."""
    return "on" if password() else "locked" if hosted() else "off"


@functools.lru_cache(4)
def _key(pw): return hashlib.pbkdf2_hmac("sha256", pw.encode(), b"countersign team cookie", 300_000)
def _sign(text): return base64.urlsafe_b64encode(hmac.new(_key(password()), text.encode(), hashlib.sha256).digest()).decode().rstrip("=")


def issue(name):
    text = base64.urlsafe_b64encode(json.dumps({"name": name, "until": int(time.time()) + HOURS * 3600}).encode()).decode().rstrip("=")
    return f"{text}.{_sign(text)}"


def who(cookie):
    """The name of the person signed in, or None."""
    if state() == "off": return "Reviewer"
    if state() == "locked" or not cookie or cookie.count(".") != 1: return None
    text, given = cookie.split(".")
    if not hmac.compare_digest(_sign(text).encode(), given.encode("utf-8", "replace")): return None
    d = json.loads(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))); return d["name"] if d["until"] > time.time() else None


def sign_in(name, given, caller):
    """Returns (cookie, None) or (None, why not). Wrong passwords are counted, so nobody can keep guessing."""
    if state() == "locked": return None, "Sign-in is not set up on this server."
    now = time.time(); recent = _failed[caller] = [t for t in _failed.get(caller, []) if t > now - WINDOW]
    if len(recent) >= TRIES: return None, "Too many attempts. Try again in 15 minutes."
    name = " ".join(str(name or "").split())[:60]
    if len(name) < 2 or not any(c.isalpha() for c in name): return None, "Enter your name."
    if not hmac.compare_digest(str(given or "").strip().encode(), password().encode()): recent.append(now); return None, "Incorrect password."
    _failed.pop(caller, None); return issue(name), None
