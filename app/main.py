"""The web server. It turns HTTP into handle() calls and back, and nothing else."""
import json, os, re, secrets, threading
from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from . import api, pipeline, store, watchlist

app = FastAPI(title="Countersign", docs_url=None, redoc_url=None)
pipeline.recover()
threading.Thread(target=watchlist.load, daemon=True).start()  # so the first vendor does not wait for the download


@app.get("/api/health")
def health(): return {"ok": True}


@app.get("/team")
def team(): return FileResponse(store.ROOT / "static" / "team.html")


@app.api_route("/api/{side}/{path:path}", methods=["GET", "POST"])
async def every(side: str, path: str, request: Request):
    """Vendors call /api/portal, our team calls /api/team. Neither can reach the other's requests, and access to /api/team
    can be restricted at one point."""
    if side not in ("portal", "team"): return JSONResponse({"detail": "There is nothing here."}, 404)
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
        out = await run_in_threadpool(api.handle, ws, request.method, path, body, files, side)
        res = Response(out.body, media_type=out.media, headers={"Content-Disposition": f"attachment; filename={out.name}"} if out.name else {}) if isinstance(out, api.Raw) else JSONResponse(out)
    except api.Refused as e: res = JSONResponse({"detail": e.message}, e.status)
    except ValueError: res = JSONResponse({"detail": "The request could not be read."}, 422)
    if fresh: res.set_cookie("ws", ws, max_age=60 * 60 * 24 * 60, httponly=True, samesite="lax", secure=request.headers.get("x-forwarded-proto") == "https")
    return res


app.mount("/", StaticFiles(directory=store.ROOT / "static", html=True), name="static")
