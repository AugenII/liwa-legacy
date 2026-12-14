# Architecture

The browser, the agent, and the MCP server call the same SQLite decisions in `app.py`. Ordinary quote, accept, cancel, and repeat actions do not call a model.

```text
Browser / Flask routes --- authorization --------------------+
Application events ------- bounded agent + policy ----------+--> domain services --> SQLite
Local MCP client --------- scoped tool handlers ------------+
                                            audit + review queue
```

- Web routes and decision functions stay in `app.py`.
- `agents/structure.py` reads a sentence with rules. `agents/tools.py` is the allowlist. `agents/orchestrator.py` runs one job inline and stores the review draft. `agents/model_adapter.py` is the only network path, and it stays idle unless `AI_ENABLED=1`.
- `mcp_server/server.py` is a stdio process. It calls `agents.tools.dispatch` and does not keep a second database or a second copy of the pricing rules.
- Demo data is seeded only when `APP_MODE` is not `pilot`. Tests use temporary database files.

Timestamps are stored as local ISO strings and shown as stored. UAE conversion is not implemented. Amounts that are prices are integer fils. The synthetic batch and the quotes are not income.
