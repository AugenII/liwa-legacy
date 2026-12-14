# AI assistance and evidence disclosure

ChatGPT assisted Team Astra with research planning, competitor screening, technical design, synthetic examples, development instructions and this Check-in 2 documentation. The team is responsible for reviewing, developing, testing and committing the work under its own registered accounts. Record additional Codex, Cursor or other AI assistance here only if actually used, including date, purpose and human verification.

This package contains the Check-in 2 design, a hand-worked synthetic example, and a synthetic Flask core with a pytest file. An earlier prototype is reported in the internal Community Lab register, but the original archive has not been transferred into this package. No real user test, actual artisan participation, order, income or partnership is claimed.

Cursor (Grok) assisted implementation of the synthetic Flask core on 10 December 2026; human review is still required.

On 14 December 2026, the request page can ask an optional server-side model (AI_BASE_URL, default https://api.openai.com/v1/chat/completions, model AI_MODEL default gpt-4o-mini) to draft one inquiry sentence after the visitor enters a quantity and a dye. The visitor edits that sentence and sends it. The model does not set the price, the quantity, the date, or the acceptance. If AI_API_KEY is unset, the call fails, or the reply contains a price word or drops the quantity or dye, the page uses a fixed sentence instead. Team Astra checks that the worked example still completes with no API key. Recorded user tests run with no API key.

Later on 14 December 2026, Cursor (Grok) added a supervised rules agent, a review queue, a provider adapter, and a local MCP server on top of the existing commission functions. The agent path does not call a model unless `AI_ENABLED=1` and a credential or the explicit `stub` provider is set. A stub result is labeled simulated and is not a live model run. No live model call was made while building or testing that path. No new user test was conducted. Human review by a registered Team Astra member is still required before any commit.
