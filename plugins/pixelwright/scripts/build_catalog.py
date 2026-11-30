"""Export the official SDK's discovery catalog for first use before dependencies are present."""

import asyncio
import json
import sys
from pathlib import Path

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp_types.version import HANDSHAKE_PROTOCOL_VERSIONS

SCRIPTS = Path(__file__).resolve().parent


def wire(model):
    return model.model_dump(mode="json", by_alias=True, exclude_none=True)


async def collect() -> dict:
    params = StdioServerParameters(command=sys.executable, args=["-I", "-B", str(SCRIPTS / "server.py")])
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        initialize = wire(await client.initialize())
        tools = [wire(tool) for tool in (await client.list_tools()).tools]
        resources = [wire(resource) for resource in (await client.list_resources()).resources]
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        discovery = wire(await client.discover())
    return {"handshake_versions": list(HANDSHAKE_PROTOCOL_VERSIONS), "initialize": initialize,
            "server/discover": discovery, "tools/list": {"tools": tools}, "resources/list": {"resources": resources}}


if __name__ == "__main__":
    (SCRIPTS / "catalog.json").write_text(json.dumps(asyncio.run(collect()), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
