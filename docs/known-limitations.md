# Known limitations

These are gaps, not claims about future delivery.

## Not built (LL-08 and nearby)

- Arabic and right-to-left layout.
- Voice input.
- A retention and deletion workflow beyond "do not send the visitor sentence to a model by default".
- More than one maker, or allocation across makers.
- Authenticated remote MCP, Streamable HTTP, or a tourism-agent integration.
- Payments, shipping, checkout, and external messaging.
- A running reminder for quotes that are about to expire.
- User testing. No tester recording or written feedback is in this repository.

## Engineering ceilings

- Acceptance of the same quote twice returns an error instead of returning the original acceptance unchanged. It does not reserve twice.
- Commission status stops at accepted, cancelled, or revision requested. There is no in-production or fulfilled state. Payment and fulfillment can be recorded only as none.
- Request version is fixed at 1. There is no editor that changes a request after it is sent.
- There is no separate charge line. The total is quantity times the unit price in fils.
- Timestamps are local naive ISO strings, not UTC stored with UAE display.
- Schema updates are `CREATE TABLE IF NOT EXISTS` on startup, not a versioned migration with a backup.
- SQLite uses a 5 second busy timeout. WAL is not turned on. A concurrent test with two connections does pass.
- New demo passwords are hashed. A database created before that change still accepts the plaintext word `demo`. The password is printed on the login page either way.
- `SECRET_KEY` falls back to a fixed demo string when the variable is unset. Session cookies are not marked Secure unless `SESSION_COOKIE_SECURE=1`.
- The server binds to `127.0.0.1` only. Do not put the development server on the public internet.
- The agent does not measure time saved. The dashboard does not show an effort-saved number.
- Evaluation covers the rules reader only. A configured live model has not been scored, because no live call was made in this checkout's tests.
- MCP was exercised with the official Python SDK client, including one stdio subprocess. No third-party assistant host was tested.

## Roadmap after the hackathon

Remote authenticated MCP, multi-artisan allocation, Arabic, and voice stay out of the milestone build until a real maker workflow justifies them.
