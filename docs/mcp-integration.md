# MCP integration

Server name: `liwa-legacy-mcp`. Transport: stdio. SDK: `mcp==2.3.0` (`from mcp.server import MCPServer`). Python in this checkout: 3.12.16.

No port is opened. Logs are written to stderr so they stay off the protocol stream.

## Run

From `liwalegacy/`, after `pip install -r requirements.txt`:

```bash
python -m mcp_server.server
```

Optional `DATABASE_PATH` selects the SQLite file. If it is unset, the server uses `data/synthetic_demo.sqlite` and, unless `APP_MODE=pilot`, seeds the fictional demo. `MCP_ENABLE_DRAFT` is not honored; the draft tool is not registered.

A host that launches a stdio server can use:

```json
{
  "command": "python",
  "args": ["-m", "mcp_server.server"],
  "cwd": "liwalegacy",
  "env": {
    "DATABASE_PATH": "data/synthetic_demo.sqlite",
    "APP_MODE": "demo"
  }
}
```

Use the project interpreter so the `mcp` package is on the path. This was checked with the SDK's own `Client` and `StdioServerParameters`, not with Claude Desktop or any other host.

## Tools

| Tool | Writes |
|---|---|
| `discover_artisan_crafts` | no |
| `get_customization_options` | no |
| `check_production_capacity` | no |

Also registered: resource `liwa-legacy://demo/craft-policy` and prompt `plan_heritage_commission`.

Each tool result is a typed object with `status`, `data_classification` (`synthetic`), `source_refs`, `warnings`, `data`, and `error_code` on failure. Invalid ids return `status: error` and `error_code: rejected`.

## Authorization

The process uses the seeded `visitor` account as its reader. The client cannot pass a role, a user id, or a tenant. The three tools only read approved crafts, options, and capacity. They cannot publish a quote, accept a purchase, reserve capacity, or list another person's order.

Stdio on one machine is not multi-user authentication. Do not point this process at a database that holds real personal data, and do not expose it as an unauthenticated network service.

## Check

```bash
pytest test_mcp.py
```

That file compares a capacity read with `agents.tools.dispatch`, rejects an unknown craft id, checks that row counts do not change, and launches `python -m mcp_server.server` as a subprocess to list the tools.
