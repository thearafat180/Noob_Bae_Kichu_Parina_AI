"""HTTP surface: GET /health and POST /decide."""

from __future__ import annotations

import os
from typing import Any, Dict

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from .service import NightWatchService

app = FastAPI(title="Night Watch", version="1.0.0", docs_url=None, redoc_url=None)
service = NightWatchService()


@app.get("/health")
async def health() -> JSONResponse:
    return JSONResponse({"status": "ok"})


@app.post("/decide")
async def decide(request: Request) -> Response:
    body = await request.body()
    answer = await service.handle(body)
    if answer.body is None:
        return Response(status_code=answer.status)
    return JSONResponse(answer.body, status_code=answer.status)


@app.get("/")
async def root() -> JSONResponse:
    return JSONResponse({"service": "night-watch", "status": "ok"})
