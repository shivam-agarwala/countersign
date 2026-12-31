"""What the hosting server runs. It answers from the first moment, and keeps a free server from going to sleep.

Loading the application and reaching the database takes several seconds on a small server. Until that is done, a visitor
sees a short page that reloads itself instead of an error from the hosting company, and other requests simply wait.
Only the standard library is imported here, so nothing delays the start."""
import asyncio, os, sys, threading, time, traceback, urllib.request

_real = None
PAGE = b"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="refresh" content="2"><title>Opening</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#e4e9e5;color:#17233b;font:17px/1.5 system-ui,sans-serif}div{text-align:center;padding:24px}h1{font-size:26px;margin:0 0 6px}p{margin:0;color:#4d5b75}</style></head>
<body><div role="status"><h1>Opening</h1><p>This page loads by itself in a few seconds.</p></div></body></html>"""


def _load():
    global _real
    began = time.time()
    try: from .main import app as real
    except BaseException: traceback.print_exc(); sys.stderr.flush(); os._exit(1)  # let the hosting server see it and start again
    _real = real; print(f"Ready after {time.time() - began:.1f} s", flush=True)


def _stay_awake(url, every=600):
    """A free Render server sleeps after 15 minutes without a visit from outside, so it visits its own public address."""
    while True:
        time.sleep(every)
        try: urllib.request.urlopen(url + "/api/health", timeout=30).read()
        except Exception as e: print("Keeping awake:", type(e).__name__, flush=True)


def begin():
    threading.Thread(target=_load, daemon=True).start()
    if url := os.getenv("RENDER_EXTERNAL_URL"): threading.Thread(target=_stay_awake, args=(url.rstrip("/"),), daemon=True).start()


async def _answer(send, status, kind, body):
    await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", kind), (b"cache-control", b"no-store"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


async def app(scope, receive, send):
    if scope["type"] == "lifespan":
        while True:
            kind = (await receive())["type"]
            if kind == "lifespan.startup": begin()
            await send({"type": kind + ".complete"})
            if kind == "lifespan.shutdown": return
    if _real is None and scope["type"] == "http":
        path = scope["path"]
        if path == "/api/health": return await _answer(send, 503, b"application/json", b'{"ok":false}')  # a new version takes over only once it has loaded
        page = scope["method"] == "GET" and not path.startswith("/api/") and "." not in path; until = time.time() + (1 if page else 90)
        while _real is None and time.time() < until: await asyncio.sleep(0.1)
        if _real is None: return await _answer(send, 200, b"text/html; charset=utf-8", PAGE) if page else await _answer(send, 503, b"application/json", b'{"detail":"The service is starting. Please try again in a moment."}')
    await _real(scope, receive, send)
