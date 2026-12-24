"""Local gateway: any program that calls an LLM can use the prefilter by changing one URL.

    your program ── real data ──> gateway (hide) ── labels ──> Anthropic, OpenAI, OpenRouter
    your program <─ real data ─── gateway (restore) <─ labels ──  or a model in your network

    POST /v1/messages                       Anthropic's API
    POST /<provider>/v1/chat/completions    OpenAI's format; provider: openai, openrouter, local
    POST /hide      {"data"}             -> {"data", "mapping", "count"}   nothing is sent out
    POST /restore   {"data", "mapping"}  -> {"data"}
    GET  /health

It stores no keys: the program sends its own, as always, and the gateway passes it on to that
provider only. If anything fails while hiding, the request is NOT sent. Logs never have content.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import os
import time
from urllib.parse import urlsplit

import httpx2 as httpx
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from offline_anonymizer import __version__
from offline_anonymizer.prefilter import Prefilter, UnsupportedContent, restore

log = logging.getLogger("offline_anonymizer")

# The ONLY places a request can go to. A new line means that one more company reads it.
ANTHROPIC = "https://api.anthropic.com/v1/messages"
CHAT = {
    "openai": "https://api.openai.com/v1/chat/completions",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
}
# Everything else the program sends in its headers stays here
HEADERS_OUT = ("authorization", "x-api-key", "anthropic-version", "anthropic-beta")
HEADERS_BACK = ("request-id", "x-request-id", "retry-after", "x-should-retry")


def error(status: int, kind: str, message: str) -> JSONResponse:
    """The shape both SDKs understand. They must not retry: the result would be the same."""
    return JSONResponse({"type": "error", "error": {"type": kind, "message": f"gateway: {message}"}},
                        status_code=status, headers={"x-should-retry": "false"})


def in_private_network(url: str) -> bool:
    """The `local` provider must be in this computer or network, not a site with that name."""
    host = urlsplit(url).hostname or ""
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return bool(host) and ("." not in host or host.endswith((".local", ".lan", ".internal")))


async def no_web_pages(request: Request, call_next) -> Response:
    """A page open in the browser can reach this computer too. Browsers send `Origin` with every
    POST of a page, and programs do not, so those are refused."""
    if "origin" in request.headers:
        return error(403, "permission_error", "requests from a web page are not allowed")
    return await call_next(request)


def create_app(prefilter: Prefilter, *, local_url: str | None = None,
               client: httpx.AsyncClient | None = None) -> Starlette:
    """`local_url`: a model in your network with OpenAI's format, such as Ollama's
    http://127.0.0.1:11434/v1"""
    chat = dict(CHAT)
    if local_url:
        if not in_private_network(local_url):
            raise ValueError("LOCAL_LLM_URL is not in this computer or private network")
        chat["local"] = f"{local_url.rstrip('/')}/chat/completions"
    client = client or httpx.AsyncClient(timeout=httpx.Timeout(600, connect=10))

    async def forward(request: Request, url: str, *, openai: bool) -> Response:
        try:
            body = await request.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return error(400, "invalid_request_error", "the body is not a JSON object")
        if body.get("stream"):
            return error(400, "invalid_request_error", "streaming is not supported: send stream=false")
        start = time.perf_counter()
        try:
            # In a thread: a long text does not block the other requests
            hidden = await asyncio.to_thread(prefilter.hide_request, body, openai=openai)
            content = json.dumps(hidden.data, ensure_ascii=False).encode()
        except UnsupportedContent as e:
            return error(400, "invalid_request_error", str(e))
        except Exception as e:  # noqa: BLE001 - when in doubt, nothing is sent
            # Only the type: the message of the exception could have text of the user
            log.error("could not hide (%s): request blocked", type(e).__name__)
            return error(500, "api_error", "the request could not be checked; nothing was sent")
        hiding = time.perf_counter() - start
        headers = {h: request.headers[h] for h in HEADERS_OUT if h in request.headers}
        headers["content-type"] = "application/json"
        try:
            r = await client.post(url, content=content, headers=headers)
        except httpx.HTTPError as e:
            log.error("no connection with the provider (%s)", type(e).__name__)
            return error(502, "api_error", "no connection with the provider")
        log.info("%s · hidden %s in %d ms · total %d ms", r.status_code, hidden.count() or "nothing",
                 hiding * 1000, (time.perf_counter() - start) * 1000)
        back = {h: r.headers[h] for h in HEADERS_BACK if h in r.headers}
        if r.status_code != 200:
            return Response(r.content, r.status_code, back, media_type=r.headers.get("content-type"))
        try:
            answer = r.json()
        except ValueError:
            return error(502, "api_error", "the provider did not answer with JSON")
        return JSONResponse(hidden.restore(answer), headers=back)

    async def messages(request: Request):
        return await forward(request, ANTHROPIC, openai=False)

    async def completions(request: Request):
        url = chat.get(request.path_params["provider"])
        if url is None:
            return error(404, "not_found_error", "unknown provider, or LOCAL_LLM_URL is not set")
        return await forward(request, url, openai=True)

    async def hide(request: Request):
        try:
            hidden = await asyncio.to_thread(prefilter.hide, (await request.json())["data"])
        except Exception as e:  # noqa: BLE001
            log.error("hide failed (%s)", type(e).__name__)
            return error(400, "invalid_request_error", 'could not hide: send {"data": ...}')
        return JSONResponse({"data": hidden.data, "mapping": hidden.mapping, "count": hidden.count()})

    async def put_back(request: Request):
        try:
            body = await request.json()
            return JSONResponse({"data": restore(body["data"], dict(body["mapping"]))})
        except Exception as e:  # noqa: BLE001
            log.error("restore failed (%s)", type(e).__name__)
            return error(400, "invalid_request_error", 'could not restore: send {"data", "mapping"}')

    async def health(_request: Request):
        return JSONResponse({"ok": True, "version": __version__, "providers": ["anthropic", *chat]})

    return Starlette(middleware=[Middleware(BaseHTTPMiddleware, dispatch=no_web_pages)], routes=[
        Route("/v1/messages", messages, methods=["POST"]),
        Route("/{provider}/v1/chat/completions", completions, methods=["POST"]),
        Route("/hide", hide, methods=["POST"]),
        Route("/restore", put_back, methods=["POST"]),
        Route("/health", health),
    ])


def serve(prefilter: Prefilter, host: str, port: int) -> None:
    import uvicorn

    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    log.setLevel(logging.INFO)
    prefilter.hide("ready?")  # loads everything now, so that the first request does not wait
    uvicorn.run(create_app(prefilter, local_url=os.getenv("LOCAL_LLM_URL")), host=host, port=port,
                access_log=False)
