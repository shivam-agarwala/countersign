"""The web server. It turns HTTP into handle() calls and back, and nothing else."""
import json, os, re, secrets, threading
from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from . import access, api, pipeline, store, watchlist

app = FastAPI(title="Countersign", docs_url=None, redoc_url=None)
pipeline.recover()
threading.Thread(target=watchlist.load, daemon=True).start()  # so the first vendor does not wait for the download


@app.get("/api/health")
def health(): return {"ok": True}


@app.get("/team")
def team(request: Request):
    """The same address shows the entrance or the dashboard."""
    cookie = request.cookies.get(access.COOKIE); page = "team.html" if cookie and access.who(cookie) else "signin.html" if access.needed() else "enter.html"
    return FileResponse(store.ROOT / "static" / page, headers={"Cache-Control": "no-store"})


@app.post("/api/signin")
async def sign_in(request: Request):
    try: b = json.loads((await request.body())[:2000])
    except ValueError: b = {}
    caller = request.headers.get("x-forwarded-for", request.client.host if request.client else "").split(",")[0].strip()
    cookie, why = await run_in_threadpool(access.sign_in, b.get("name"), b.get("password"), caller) if isinstance(b, dict) else (None, "Enter your name.")
    if why: return JSONResponse({"detail": why}, 401)
    res = JSONResponse({"ok": True}); res.set_cookie(access.COOKIE, cookie, max_age=access.HOURS * 3600, httponly=True, samesite="lax", secure=request.headers.get("x-forwarded-proto") == "https"); return res


@app.post("/api/signout")
def sign_out(): res = JSONResponse({"ok": True}); res.delete_cookie(access.COOKIE); return res


@app.api_route("/api/{side}/{path:path}", methods=["GET", "POST"])
async def every(side: str, path: str, request: Request):
    """Vendors call /api/portal, our team calls /api/team. Neither can reach the other's requests, and nothing on
    /api/team answers without a sign-in."""
    if side not in ("portal", "team"): return JSONResponse({"detail": "There is nothing here."}, 404)
    who = None
    if side == "team" and not (who := access.who(request.cookies.get(access.COOKIE))): return JSONResponse({"detail": "Please sign in again."}, 401)
    ws, fresh = request.cookies.get("ws", ""), False
    if not re.fullmatch(r"[0-9a-f]{32}", ws): ws, fresh = secrets.token_hex(16), True
    try:
        body, files = {}, {}
        if request.headers.get("content-type", "").startswith("multipart/"):
            data = await request.form(max_files=16, max_fields=4, max_part_size=200_000)
            for k, v in data.multi_items():
                if hasattr(v, "read"): files[k] = (re.sub(r"[^\w .()-]", "_", v.filename or k)[-80:], await v.read(api.MAX_BYTES + 1))
                else: body = json.loads(v)
        elif request.method == "POST" and (raw := await request.body()): body = json.loads(raw[:200_000])
        out = await run_in_threadpool(api.handle, ws, request.method, path, body, files, side, who)
        res = Response(out.body, media_type=out.media, headers={"Content-Disposition": f"attachment; filename={out.name}"} if out.name else {}) if isinstance(out, api.Raw) else JSONResponse(out)
    except api.Refused as e: res = JSONResponse({"detail": e.message}, e.status)
    except ValueError: res = JSONResponse({"detail": "The request could not be read."}, 422)
    if fresh: res.set_cookie("ws", ws, max_age=60 * 60 * 24 * 60, httponly=True, samesite="lax", secure=request.headers.get("x-forwarded-proto") == "https")
    return res


app.mount("/", StaticFiles(directory=store.ROOT / "static", html=True), name="static")
