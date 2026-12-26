"""
api/middleware/request_origin.py — which web pages may use this API.

The API has no login, so on a developer's machine the browser is the way in: any page the developer visits can send requests to
``localhost``.  CORS only hides the *answers* from such a page.  Two checks close what CORS leaves open:

* ``Host`` must be a name this server is known by (``ALLOWED_HOSTS``).  A page that points its own domain at 127.0.0.1 (DNS rebinding)
  counts as "same origin" for the browser, but still sends its own name here.
* a request that changes something must not come from a foreign ``Origin``.  A POST without a content type needs no CORS preflight, so it
  would run even though the page cannot read the answer.

Requests without ``Origin`` (curl, scripts, tests) pass: this protects a browser user, it is not authentication.
"""

from __future__ import annotations

import os
from urllib.parse import urlsplit

from fastapi.responses import JSONResponse

DEFAULT_HOSTS = "localhost,127.0.0.1,[::1]"
_SAFE = {"GET", "HEAD", "OPTIONS"}


def allowed_hosts() -> set[str]:
    return {h.strip().lower() for h in os.getenv("ALLOWED_HOSTS", DEFAULT_HOSTS).split(",") if h.strip()}


def _name(host: str) -> str:
    """``localhost:8000`` -> ``localhost``; ``[::1]:8000`` -> ``[::1]``."""
    host = host.strip().lower()
    return host[:host.find("]") + 1] if host.startswith("[") else host.split(":", 1)[0]


class RequestOriginMiddleware:
    def __init__(self, app, allowed_origins: list[str]):
        self.app, self.origins, self.hosts = app, set(allowed_origins), allowed_hosts()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
            host, origin = headers.get("host", ""), headers.get("origin")
            refused = None
            if _name(host) not in self.hosts:
                refused = "This host name is not allowed. Add it to ALLOWED_HOSTS on the backend."
            elif scope["method"] not in _SAFE and origin is not None and origin not in self.origins and urlsplit(origin).netloc.lower() != host.lower():
                refused = "This web page is not allowed to use the API. Add its address to CORS_ORIGINS on the backend."
            if refused:
                await JSONResponse({"error": "RequestRefused", "message": refused, "status_code": 403}, status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)
