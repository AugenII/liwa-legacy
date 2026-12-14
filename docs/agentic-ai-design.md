# Artisan Business Agent

One agent. Its tools are the capabilities. It does not accept a quote, reserve capacity, or send a message.

## Trigger

Sending an inquiry or a repeat inserts one `domain_events` row. The dedupe key is the event type, the commission id, and version 1, so a repeat of the same event does not enqueue a second job. The web request runs the job immediately. `python -m agents.worker` only drains a job left in `queued`.

There is no scheduler for `quote_expiring`, and there is no editor for `maker_options_updated`. Those triggers are not running.

## What a run does

1. Read the commission the buyer owns.
2. Read capacity. This does not reserve units.
3. Ask for a price. No unit price is stored on the craft, so the result is always "the maker must type it".
4. If a model is configured, ask it only for question wording. The prompt sent there is a fixed sentence, not the visitor's text. Prices and acceptance flags in a model reply are dropped.
5. Save a review draft. The commission stays an inquiry.

The maker approves by typing a whole-dirham price. The approval hash is checked again against the current capacity and date. A stale hash does not become a quote. Approval still does not reserve units. The visitor accepts the current quote on the case page, which is the existing reservation transaction.

## Modes

| Mode | When |
|---|---|
| `RULES_ONLY` | `AI_ENABLED` is off. This is the default. |
| `AI_UNAVAILABLE` | Enabled, but the key is missing, the call times out, the reply is invalid, or the token budget is exceeded. The draft still comes from the tools. |
| `SIMULATED` | `AI_PROVIDER=stub`. No socket. Not a live run. |
| `LIVE` | `AI_ENABLED=1`, `AI_PROVIDER=openai` (or another OpenAI-compatible `AI_BASE_URL`), and `AI_API_KEY` is set, and the reply validates. |

Limits, when a live call is attempted: 20 second timeout, one retry, five tool calls, token budget `AI_TOKEN_BUDGET` (default 4000). A failed live call does not retry forever.

## Evaluation

`python -m agents.evaluate` scores twelve labeled synthetic sentences with the rules reader. The report says `live_model: false`. It is not a measure of a hosted model and it is not a user study.

## Authorized tools

`discover_artisan_crafts`, `get_customization_options`, `check_production_capacity`, `structure_commission_request`, `calculate_quotation`, `prepare_quotation_draft`, `get_commission_status`, `prepare_repeat_commission`.

Any other name is rejected. A visitor cannot read another visitor's commission. The tools do not include shell, SQL, or a general network call.
