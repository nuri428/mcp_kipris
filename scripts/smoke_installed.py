"""Smoke-test an *installed* mcp-kipris, the way a user gets it from PyPI.

Run it with the installed interpreter from outside the source tree
(``python -I scripts/smoke_installed.py``) so a source checkout cannot satisfy
the imports. Exits non-zero on the first problem.

It exists because CI normally installs from uv.lock, which hides breakage from a
dependency that is unbounded or released after the lock was written (mcp 2.x
broke every fresh install of 0.1.3/0.1.4 while CI stayed green).
"""

import asyncio
import importlib.metadata as metadata
import os
import sys

os.environ.setdefault("KIPRIS_API_KEY", "smoke-test-placeholder")  # modules read it at import time


def fail(message: str) -> None:
    print(f"SMOKE FAILED: {message}", file=sys.stderr)
    sys.exit(1)


def main() -> None:
    from mcp import types

    print(f"mcp-kipris {metadata.version('mcp-kipris')} with mcp {metadata.version('mcp')}")

    import mcp_kipris.server as stdio_server
    import mcp_kipris.sse_server as sse_server

    if not stdio_server.tool_handlers:
        fail("no tools registered")
    if set(stdio_server.tool_handlers) != set(sse_server.tool_handlers):
        fail("stdio and SSE servers register different tools")
    for name, handler in stdio_server.tool_handlers.items():
        description = handler.get_tool_description()
        if description.name != name or not description.inputSchema.get("properties"):
            fail(f"tool {name} has an invalid description")
    print(f"{len(stdio_server.tool_handlers)} tools registered and described")

    app = stdio_server.app
    listed = asyncio.run(app.request_handlers[types.ListResourcesRequest](None)).root.resources
    uris = [str(resource.uri) for resource in listed]
    if not any(uri.endswith("/SKILL.md") for uri in uris):
        fail(f"no skill resource served from the installed package: {uris}")
    request = types.ReadResourceRequest(method="resources/read", params=types.ReadResourceRequestParams(uri=uris[0]))
    contents = asyncio.run(app.request_handlers[types.ReadResourceRequest](request)).root.contents
    if not contents or "kipris" not in contents[0].text.lower():
        fail("the skill resource could not be read")
    print(f"skill resource served and readable: {uris[0]}")
    print("SMOKE OK")


if __name__ == "__main__":
    main()
