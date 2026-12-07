import asyncio
from threading import BoundedSemaphore
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import StringConstraints
from wasi_python import run

server = FastMCP(
    "Python 代码执行",
    host="0.0.0.0",
    port=8765,
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=["python-sandbox:8765", "127.0.0.1:8765"],
        allowed_origins=[],
    ),
)
slots = BoundedSemaphore(1)


def execute(code: str) -> dict:
    if not slots.acquire(blocking=False):
        return {"error": "The Python sandbox is busy; try again shortly."}
    try:
        result = run(
            ["-c", code],
            deadline_s=20,
            memory_bytes=256 * 1024 * 1024,
            output_bytes=12 * 1024,
            cache_dir=True,
        )
        return {
            "exit_code": result.exit_code,
            "stdout": result.stdout.decode(errors="replace"),
            "stderr": result.stderr.decode(errors="replace"),
            "stopped": result.trapped,
            "truncated": list(result.truncated),
        }
    finally:
        slots.release()


@server.tool(
    title="运行 Python",
    annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, idempotentHint=False, openWorldHint=False
    ),
)
async def run_python(code: Annotated[str, StringConstraints(min_length=1, max_length=24000)]) -> dict:
    """Run Python to calculate and analyze data. Print results. Each run starts fresh.

    Python's standard library, NumPy and pandas are available. There is no network,
    persistent filesystem, shell access or access to uploaded files.
    """
    return await asyncio.to_thread(execute, code)


if __name__ == "__main__":
    server.run(transport="streamable-http")
