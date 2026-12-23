from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError
from decimal import InvalidOperation
from . import auth, bank, exams, ai
from .db import ROOT

app = FastAPI(title="EduAI", docs_url=None, redoc_url=None)
for api in (auth, bank, exams, ai):
    app.include_router(api.router, prefix="/api/v1")

from collections import defaultdict, deque
from time import monotonic

attempts = defaultdict(deque)


@app.middleware("http")
async def protect(request: Request, call_next):
    if (
        request.method not in ["GET", "HEAD", "OPTIONS"]
        and request.headers.get("x-eduai") != "1"
    ):
        return JSONResponse({"detail": "请求来源无效"}, 403)
    if request.url.path == "/api/v1/auth/login":
        bucket = attempts[request.client.host if request.client else "local"]
        now = monotonic()
        while bucket and bucket[0] < now - 60:
            bucket.popleft()
        if len(bucket) >= 15:
            return JSONResponse({"detail": "尝试次数过多，请一分钟后重试"}, 429)
        bucket.append(now)
        response = await call_next(request)
        if response.status_code == 200 and bucket:
            bucket.pop()
    else:
        response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(IntegrityError)
async def conflict(request, e):
    return JSONResponse({"detail": "记录重复或关联无效，请刷新后重试"}, 409)


async def invalid(request, e):
    return JSONResponse({"detail": "请检查输入内容、编号或文件格式"}, 422)


for exc in [ValueError, KeyError, TypeError, InvalidOperation]:
    app.add_exception_handler(exc, invalid)


@app.get("/api/v1/health")
def health():
    return {"ok": True}


dist = ROOT / "apps/web/dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True))
