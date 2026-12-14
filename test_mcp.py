"""MCP client checks. Read tools must match the domain service and write nothing."""

import asyncio
import datetime as dt
import sys
from pathlib import Path

from app import connect, init_db, remaining_capacity, seed_demo
from agents.tools import dispatch


def _counts(conn):
    tables = (
        "commissions",
        "quotation_versions",
        "reservations",
        "events",
        "review_tasks",
        "domain_events",
        "approvals",
    )
    return {
        name: conn.execute(f"SELECT COUNT(*) AS n FROM {name}").fetchone()["n"]
        for name in tables
    }


def test_mcp_reads_match_the_domain_service_and_do_not_write(tmp_path, monkeypatch):
    path = tmp_path / "mcp.sqlite"
    conn = connect(path)
    init_db(conn)
    ids = seed_demo(conn, dt.date.today())
    desired = (dt.date.today() + dt.timedelta(days=30)).isoformat()
    direct = dispatch(
        conn,
        "check_production_capacity",
        ids["visitor_id"],
        {"product_id": ids["product_id"], "quantity": 3, "desired_date": desired},
        dt.date.today(),
    )
    before = _counts(conn)
    held = remaining_capacity(conn, ids["batch_id"])
    conn.close()
    monkeypatch.setenv("DATABASE_PATH", str(path))
    monkeypatch.delenv("MCP_ENABLE_DRAFT", raising=False)

    from mcp import Client
    from mcp_server.server import mcp

    async def exercise():
        async with Client(mcp) as client:
            listed = await client.list_tools()
            names = sorted(tool.name for tool in listed.tools)
            capacity = await client.call_tool(
                "check_production_capacity",
                {
                    "product_id": ids["product_id"],
                    "quantity": 3,
                    "desired_date": desired,
                },
            )
            missing = await client.call_tool(
                "check_production_capacity",
                {"product_id": 999, "quantity": 3, "desired_date": desired},
            )
            options = await client.call_tool(
                "get_customization_options",
                {"product_id": ids["product_id"]},
            )
            found = await client.call_tool(
                "discover_artisan_crafts",
                {"query": "pouch", "limit": 5},
            )
            resources = await client.list_resources()
            prompts = await client.list_prompts()
            policy = await client.read_resource("liwa-legacy://demo/craft-policy")
            prompt = await client.get_prompt(
                "plan_heritage_commission",
                {"notes": "three pouches"},
            )
            return names, capacity, missing, options, found, resources, prompts, policy, prompt

    (
        names,
        capacity,
        missing,
        options,
        found,
        resources,
        prompts,
        policy,
        prompt,
    ) = asyncio.run(exercise())
    assert names == [
        "check_production_capacity",
        "discover_artisan_crafts",
        "get_customization_options",
    ]
    assert "prepare_quotation_draft" not in names
    body = capacity.structured_content
    assert body["status"] == "ok"
    assert body["data_classification"] == "synthetic"
    assert body["data"]["remaining"] == direct["data"]["remaining"] == held
    assert body["data"]["feasible"] == direct["data"]["feasible"]
    assert missing.structured_content["status"] == "error"
    assert missing.structured_content["error_code"] == "rejected"
    assert "indigo" in options.structured_content["data"]["options"]
    assert found.structured_content["data"][0]["name"] == "Customizable woven pouch"
    assert "password" not in str(found.structured_content).lower()
    uris = [str(item.uri) for item in resources.resources]
    assert "liwa-legacy://demo/craft-policy" in uris
    assert "plan_heritage_commission" in [item.name for item in prompts.prompts]
    text = policy.contents[0].text
    assert "Synthetic" in text
    assert "three pouches" in prompt.messages[0].content.text
    conn = connect(path)
    try:
        assert _counts(conn) == before
        assert remaining_capacity(conn, ids["batch_id"]) == held
    finally:
        conn.close()


def test_stdio_subprocess_lists_the_three_read_tools(tmp_path):
    # Break: the server only works in-process and a real stdio client cannot see the tools.
    path = tmp_path / "stdio.sqlite"
    conn = connect(path)
    init_db(conn)
    seed_demo(conn, dt.date.today())
    conn.close()
    from mcp import Client
    from mcp.client.stdio import StdioServerParameters

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mcp_server.server"],
        cwd=Path(__file__).resolve().parent,
        env={
            "DATABASE_PATH": str(path),
            "APP_MODE": "demo",
            "MCP_ENABLE_DRAFT": "0",
        },
    )

    async def exercise():
        async with Client(params) as client:
            listed = await client.list_tools()
            return sorted(tool.name for tool in listed.tools)

    assert asyncio.run(exercise()) == [
        "check_production_capacity",
        "discover_artisan_crafts",
        "get_customization_options",
    ]


def test_mcp_sdk_major_version_is_v2():
    from importlib.metadata import version

    assert version("mcp").split(".", 1)[0] == "2"
