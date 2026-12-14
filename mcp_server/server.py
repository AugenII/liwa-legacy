"""liwa-legacy-mcp. Read tools only. Logs go to stderr, never protocol stdout.

    DATABASE_PATH=data/synthetic_demo.sqlite python -m mcp_server.server

The process identity is the seeded synthetic visitor. A client cannot pass a role.
MCP_ENABLE_DRAFT is reserved and off; this server does not publish or reserve.
"""

import datetime as dt
import os
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from mcp.server import MCPServer

from app import DecisionError, connect, init_db, seed_demo
from agents.tools import dispatch

mcp = MCPServer("liwa-legacy-mcp")


class ToolEnvelope(BaseModel):
    status: str
    data_classification: str = "synthetic"
    source_refs: list[str] = []
    warnings: list[str] = []
    data: Any = None
    error_code: str | None = None


def _open():
    from app import DEFAULT_DB

    path = Path(os.environ.get("DATABASE_PATH") or DEFAULT_DB)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    init_db(conn)
    if os.environ.get("APP_MODE", "demo") != "pilot":
        seed_demo(conn, dt.date.today())
    return conn


def _reader(conn):
    row = conn.execute(
        "SELECT id FROM users WHERE username = 'visitor' AND can_login = 1"
    ).fetchone()
    if row is None:
        raise DecisionError("Synthetic reader is not seeded.")
    return row["id"]


def _run(tool_name, args):
    print(f"liwa-legacy-mcp {tool_name}", file=sys.stderr)
    conn = _open()
    try:
        try:
            payload = dispatch(conn, tool_name, _reader(conn), args, dt.date.today())
        except DecisionError as exc:
            payload = {
                "status": "error",
                "data_classification": "synthetic",
                "source_refs": [],
                "warnings": [exc.message],
                "data": None,
                "error_code": "rejected",
            }
        return ToolEnvelope.model_validate(payload)
    finally:
        conn.close()


@mcp.tool()
def discover_artisan_crafts(query: str = "", limit: int = 10) -> ToolEnvelope:
    """List maker-approved synthetic crafts. No private contacts."""
    return _run("discover_artisan_crafts", {"query": query, "limit": limit})


@mcp.tool()
def get_customization_options(product_id: int) -> ToolEnvelope:
    """Return approved option ids and constraints for one synthetic craft."""
    return _run("get_customization_options", {"product_id": product_id})


@mcp.tool()
def check_production_capacity(product_id: int, quantity: int, desired_date: str) -> ToolEnvelope:
    """Read remaining capacity and warnings. This does not reserve units."""
    return _run(
        "check_production_capacity",
        {"product_id": product_id, "quantity": quantity, "desired_date": desired_date},
    )


@mcp.resource("liwa-legacy://demo/craft-policy")
def craft_policy() -> str:
    """Synthetic craft policy for the local demo. Not a live maker's terms."""
    return (
        "Synthetic demonstration. The maker approves options and the price. "
        "A quote is not a reservation, a payment, or income. "
        "No client may accept, reserve, or message a customer from this server."
    )


@mcp.prompt()
def plan_heritage_commission(notes: str) -> str:
    """Ask a host to plan a commission from maker-approved options only."""
    return (
        "Plan a heritage commission using only maker-approved options and the "
        "capacity tool. Do not invent a price, a cultural provenance, or an acceptance. "
        f"Notes:\n{notes}"
    )


if __name__ == "__main__":
    mcp.run()
