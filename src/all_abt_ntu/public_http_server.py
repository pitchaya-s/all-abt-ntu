"""Stateless HTTP application exposing only public NTU tools."""

import os
import logging
import re
import time
from collections import deque
from contextlib import asynccontextmanager
from threading import Lock

from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from all_abt_ntu import public_server
from all_abt_ntu.mcp_adapters.tools import NTUMCPServer
from all_abt_ntu.shared.version import VERSION

EXPENSIVE_TOOLS = frozenset(
    {
        "stars_find_available_rooms",
        "stars_get_room_schedule",
        "service_search",
        "omnibus_list_stops",
        "omnibus_get_arrivals",
        "drntu_oai_list_records",
        "drntu_oai_list_sets",
    }
)
logger = logging.getLogger(__name__)


class PublicServer(NTUMCPServer):
    """Additional per-process protection for calls that fan out upstream."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._expensive_calls = {name: deque() for name in EXPENSIVE_TOOLS}
        self._rate_lock = Lock()
        self._clock = time.monotonic

    async def call_tool(self, name, arguments, context=None):
        started = time.monotonic()
        outcome = "error"
        try:
            result = await self._call_public_tool(name, arguments, context)
            outcome = "ok"
            return result
        finally:
            logger.info(
                "Public MCP call %s in %d ms",
                outcome,
                round((time.monotonic() - started) * 1000),
            )

    async def _call_public_tool(self, name, arguments, context):
        if name in self._expensive_calls:
            now = self._clock()
            with self._rate_lock:
                calls = self._expensive_calls[name]
                while calls and calls[0] <= now - 60:
                    calls.popleft()
                if len(calls) >= 10:
                    raise ToolError(
                        "This public tool is temporarily rate-limited; try again in a minute."
                    )
                calls.append(now)
        return await super().call_tool(name, arguments, context)


def transport_security():
    loopback = {"localhost", "127.0.0.1", "[::1]"}
    hosts = set(loopback)
    configured = [
        os.environ.get(name, "")
        for name in (
            "VERCEL_URL",
            "VERCEL_PROJECT_PRODUCTION_URL",
            "VERCEL_BRANCH_URL",
        )
    ]
    configured.extend(os.environ.get("MCP_ALLOWED_HOSTS", "").split(","))
    for host in configured:
        host = host.strip().lower()
        if not host:
            continue
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", host):
            raise ValueError(
                "MCP host configuration must contain hostnames without schemes, paths, or ports."
            )
        hosts.add(host)
    allowed = sorted(hosts | {host + ":*" for host in hosts})
    origins = {"https://" + host for host in allowed}
    origins.update(
        "http://" + host for host in loopback | {host + ":*" for host in loopback}
    )
    return TransportSecuritySettings(
        allowed_hosts=allowed, allowed_origins=sorted(origins)
    )


class PublicMCP:
    def __init__(self, server, security):
        self.server = server
        self.security = security

    async def __call__(self, scope, receive, send):
        # Vercel may omit ASGI lifespan events or use a new event loop for the next request.
        app = self.server.streamable_http_app(
            stateless_http=True,
            json_response=True,
            transport_security=self.security,
            max_request_body_size=1_000_000,
        )
        async with app.router.lifespan_context(app):
            await app(scope, receive, send)


async def health(request):
    return JSONResponse({"name": "all-abt-ntu-mcp", "mode": "public", "mcp": "/mcp"})


def create_app(application=None):
    server = PublicServer(
        "all-abt-ntu-mcp",
        version=VERSION,
        log_level="WARNING",
        instructions=(
            "This hosted server exposes only public, read-only NTU information. "
            "It does not accept credentials, log in, read personal records, or modify plans. "
            + public_server.INSTRUCTIONS
        ),
    )
    public_server.register_tools(server, application)

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            await server.ntu_application.close()

    return Starlette(
        lifespan=lifespan,
        routes=[
            Route("/", health),
            Route("/health", health),
            Route("/mcp", PublicMCP(server, transport_security()), methods=["POST"]),
        ],
    )
