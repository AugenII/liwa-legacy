# Liwa Legacy | Product Requirements Document

**COM-P002 — Agentic Artisan Commerce Intelligence**  
Team Astra · Tatweer Hackathon 2026, Community track · v2.0 · 14 December 2026  
Repository: https://github.com/AugenII/liwa-legacy

## 1. Product definition

**Vision:** help heritage artisans and productive families in Liwa turn a temporary visitor encounter into personalized, feasible commissions and repeat demand. An Artisan Business Agent reduces the administrative burden of understanding requests, checking feasibility and drafting quotations, while makers retain their pricing, creative and production authority. MCP creates an optional distribution channel for authorized travel, tourism and purchasing assistants.

**Problem hypothesis:** customized post-visit orders may require repeated manual clarification, coordination of maker capacity, quotations and delivery dates. Liwa visitor and heritage activity is relevant, but the recurring unmet workflow and local revenue impact are unproven. Compare actual maker/customer practices against Siaa, Al Ghadeer, WhatsApp Business, Etsy custom orders and VGen; do not claim missing competitor features without evidence. The product complements existing sales channels rather than creating another marketplace. Future subscription/partner integration is a sustainability hypothesis; do not assume artisans will pay.

**Primary users:** visitor/buyer, artisan/maker, administrator (approved profiles and permissions), reviewer (anonymized evidence). Tomorrow: one fictional craft, one maker, one buyer, one production batch and one commission plus optional repeat link. Relevant maker and visitor tests preferred; UAE-based people of any nationality can qualify. No confirmed artisan relationship or partner.

**Current baseline (repository check 14 Dec):** README describes synthetic Flask/SQLite3 core with maker/visitor demo roles, seeded batch and commission workflow; `app.py` contains request, quote, accept, cancel, revision, repeat and dashboard routes. `requirements.txt` lists Flask and pytest. Expected agentic AI and MCP design paths were not found. Runtime, model integration, actual testers and sales remain unverified. Inspect and extend existing code; do not rebuild just to match a proposed layout.

## 2. Scope and priorities

| ID | Priority | Outcome |
|---|---|---|
| LL-01 | P0 | Maker-approved fictional craft profile and custom request |
| LL-02 | P0 | Maker reviews requirements and drafts/approves versioned quote |
| LL-03 | P0 | Buyer acceptance with atomic capacity reservation and status |
| LL-04 | P0 | Repeat request or clear follow-up link, evidence/metrics and tester walkthrough |
| LL-05 | P1 | Artisan Business Agent structures free text and asks clarifications |
| LL-06 | P1 | Tool-assisted capacity/quotation drafts and review queue |
| LL-07 | P2 | Local MCP server with three read tools |
| LL-08 | P3 | Arabic/voice, consented retention, multi-artisan allocation and remote MCP |

P0 protects 15 December qualification; if repeat functionality is not stable, prioritize one complete request-to-acceptance workflow and document repeat as planned. P1/P2 final MVP targets conditional on P0. No marketplace checkout, online payments, shipping integration, autonomous purchases/quotes, uncontrolled messaging, AI-generated cultural designs, mass outreach, multi-artisan production or demand forecasting for initial release.

## 3. User experience and functional requirements

Responsive, accessible warm sand/ivory/charcoal/terracotta UI. Customer sees craft landing, custom request, clarification, quote and acceptance. Maker sees inbox, request details, capacity, quotation review and commission dashboard. Prominent demo badge, status and next action, clear validation, no misleading purchase confirmations. English first; Arabic/RTL optional after core passes. No real maker names, designs, photography or cultural stories without permission. A QR or direct link may link to maker-approved page; visitor origin self-reported unless verified.

### LL-01 — Craft and request

- Craft profile: maker pseudonym/approved display, locality and eligibility status (private verified/consented if real), craft category, maker-approved narrative, approved option IDs (size/color/etc.), unit price policy, batch capacity/earliest completion and existing external sales channel. Use fictional assets or licensed content, no fabricated local business.
- Customer enters free text or structured form: product ID, quantity positive integer, options, desired date, optional budget, request notes, encounter source/location, communication consent. Validate approved choices, quantity/date bounds, ownership and required fields. Unknown or unsupported customization requires maker review; never guess missing details. Customer confirms extracted fields. Persist version and event history. Do not collect addresses/phone unless needed via existing merchant channel; no personal data in public sample.
- Acceptance: fictional visitor can submit valid request; invalid option/negative qty/past date rejected or marked needs clarification, visitor sees only own request, maker sees assigned requests only.

### LL-02 — Capacity and quotation

- Batch stores maximum, reserved, remaining, earliest completion, lead time, maker/product scope and version. Availability = capacity minus active reservations; quote is not reservation. Check requested date and quantity, flag infeasible requirements; propose maker-approved alternatives or request clarification. Use integer fils for unit price, charges and total (`qty*unit_fils + authorized_charges_fils`). No floating monetary errors, hidden fees, invented prices or autonomous discounts. Missing price policy requires maker input.
- Maker creates draft quote with immutable version, request version, options snapshot, quantity, unit/total, terms, completion date, expiry and batch reference. Maker approves/publishes exact version. New revision supersedes older quotes; request changes invalidate stale quote. Buyer can inspect and decline/ask revision/accept current unexpired version only. No quote is a paid order.
- Acceptance: valid request receives transparent quote; unavailable option/capacity/deadline cannot become an approved commitment, stale/revised/expired quote cannot be accepted, buyer cannot publish maker quote.

### LL-03 — Acceptance and lifecycle

- Controlled state: Draft → Submitted → Under review → Quoted → Accepted → In production → Fulfilled; alternatives Revision requested, Declined, Rejected, Expired, Cancelled. Enforce actor-specific transitions and event history; demo may stop at Accepted. Customer acceptance is explicit, not performed by model or MCP. Within one SQLite write transaction (e.g. `BEGIN IMMEDIATE`, conditional capacity update + unique reservation + state event), verify ownership/current quote/expiry, batch version and capacity, reserve units, update accepted status. Duplicate requests return same acceptance without reserving twice; two concurrent requests cannot oversell. Use idempotency/unique constraint. Valid cancellation releases capacity exactly once before fulfillment per allowed policy. External sale/payment/fulfillment only recorded separately by authorized maker with evidence.
- Acceptance example: synthetic batch 8 total, 2 reserved → 6 remaining; customer requests 3 approved units at AED 150 each, draft AED 450 excluding any charges. Acceptance reserves 3 once (remaining 3); another request of 4 cannot be accepted until capacity available. Old quote and duplicate click cannot change result. All demo amounts fictional; accepted quote is not revenue.

### LL-04 — Repeat and evidence

- Repeat request references prior commission and original visitor encounter, requires new request version, current options/capacity/price and fresh quote/acceptance. Never inherit a stale commitment. If core timeline tight, link from accepted quote to a new request and label full repeat workflow as planned.
- Anonymized report shows event provenance and classification, requested qty, quote/acceptance status and amount, capacity state and limitations; no buyer names/contact details or private designs. Dashboard separates inquiries, qualified requests, quotes, accepted value, fulfillment, actual evidenced payments, repeat requests, local maker participation and estimated net income only when actual costs available. Gross order value is not profit or realized income; verified payment and fulfilled delivery separately labeled. Synthetic results never combined with real outcomes.

**Milestone demonstration:** visitor submits a customized request → maker checks capacity and approves quote → visitor accepts → remaining capacity updates → see evidence and optional repeat request. Both testers personally use assigned role; preferably one maker/business seller and one prospective buyer, with each trying the core interaction, not only observing. Use genuine written feedback, record task completion and time/clarification friction. Fictional transaction permissible, no actual payment required.

## 4. Liwa Legacy agent requirements (LL-05, LL-06)

**Trigger:** `commission_submitted`, `request_revised`, `maker_options_updated`, `quote_expiring` (future reminders only with consent), `repeat_requested`. One Artisan Business Agent structures ambiguous language, uses maker-approved context and authoritative capacity/pricing tools, asks only material missing clarifications, creates draft requirements and feasible quote for maker review. Buyer confirms extracted specifications; maker approves current exact draft. No external messages unless separately authorized and implemented. Do not send personal data to a model by default.

| Internal tool | Inputs | Authoritative result / permission |
|---|---|---|
| `discover_artisan_crafts` | approved search/filter | scoped approved profiles, no private contacts |
| `get_customization_options` | product_id | approved option IDs, constraints |
| `check_production_capacity` | product_id, qty, desired_date | remaining, feasible date, warnings; read |
| `structure_commission_request` | request_id, expected_version, extracted fields | validated draft; buyer confirms |
| `calculate_quotation` | request_id, version, approved option IDs | authoritative amounts/date or needs maker input |
| `prepare_quotation_draft` | request_id, version, calculated quote ref | draft only, maker reviews |
| `get_commission_status` | commission_id | scoped lifecycle, current quote and warnings |
| `prepare_repeat_commission` | commission_id | new draft requiring new approvals |

Agent structured output: request/version, extracted product/quantity/option IDs/date (unknown fields null), source references and self-reported visitor origin, missing required fields, concise clarifying questions, capacity result reference, pricing reference, draft quote, `needs_buyer_confirmation`, `needs_maker_review`, mode, warnings. No invented cultural provenance, price, available capacity, delivery promise or completed order. Do not expose unrelated customer history. If requested date ambiguous ('next month'), clarify exact date; unsupported options marked for maker review. All totals from deterministic tools. Persist draft and review queue; never automatically publish quote, reserve or accept.

**Flagship AI acceptance:** sample input 'I saw Sadu bags in Liwa; need 3 red and black gifts next month' → extract count and preferences, ask exact date and any required size, retrieve approved options and capacity, produce maker-reviewable quote only after confirmed required fields. Demonstrate a real model call if configured; otherwise rules/manual form still works and labeled. Test prompt injection requesting free items/unauthorized acceptance, invalid quantity/option, missing price, outdated quote, duplicate event, stale capacity, fabricated maker ID, timeout and cross-account rejection. Compare manual/rules/agent task time, quote completeness and correction count.

## 5. Liwa Legacy MCP catalogue (LL-07)

Server `liwa-legacy-mcp`. Minimal local synthetic scope:

| Tool | Parameters | Result |
|---|---|---|
| `discover_artisan_crafts` | query, limit | maker-approved synthetic craft offerings |
| `get_customization_options` | product_id | approved options and constraints |
| `check_production_capacity` | product_id, quantity, desired_date | feasible/remaining capacity and warnings |
| Optional `prepare_quotation_draft` | request_id, expected_version, idempotency_key | current scoped draft only, maker approval in web UI |

Optional resource `liwa-legacy://demo/craft-policy` and prompt `plan_heritage_commission`. No external client may publish quotes, accept purchases, reserve capacity, send communications or retrieve unrelated orders. Demonstrate actual external client invoking three read tools and comparing output to the web app. Optional draft disabled by default. Future tourism/purchasing agents and authenticated remote services are opportunities, not existing integrations.

## 6. Domain data model and acceptance coverage

Reuse schema, migrate minimally: users/roles, artisans (consented eligibility), products, approved options, batches (capacity/version), visitor_encounters (origin/evidence), commissions (request version, owner, maker/product/batch, parent link, status), requirements, quote_versions (immutable snapshot, price fils, expiry, version), capacity_reservations (unique commission, released flag), commission_events, consent_records, external_outcomes (actual status/amount/evidence), audit. Add shared agent entities below. Enforce foreign keys, actor ownership and atomic reservation/release; use idempotency keys. Do not publish private evidence or personal data.

Regression tests: invalid request qty/date/option, cross-account read/write, CSRF, money total, expiry/revision/version, insufficient capacity, duplicate acceptance, concurrent race with separate SQLite connections, release once on cancellation, repeat fresh price, invalid transition, audit export, synthetic/real isolation. Browser smoke test at desktop/mobile for request→quote→acceptance; no results claimed by this PRD.

**KPIs and evidence:** operational: time to complete request/quote, required fields correct, clarification cycles, task success, capacity errors. Commercial: visitor-linked inquiry, accepted quotes, gross accepted order value, separately verified payments, actual net income if costs evidenced, repeat requests and local maker eligibility. A simulated AED amount or accepted quote is not actual regional benefit. Ask maker/buyer if workflow solves an unmet issue compared with current practices and whether they would use it after festival season.

## Architecture and engineering requirements

The web UI, internal agent and MCP server are three interfaces to the same domain services. Ordinary user actions must bypass the model and call those services directly. No separate database or duplicated business rules for MCP. Do not require an AI key to run the deterministic demo.

```text
Browser / Flask routes --- authorization --------------------+
Application events ------- bounded agent + policy ----------+--> domain services --> SQLite
Local MCP client --------- scoped tool handlers ------------+
                                            audit + evidence / review queue
```

- Python 3.11+ (confirm existing environment), Flask, built-in `sqlite3`, Jinja2, HTML/CSS/vanilla JS, pytest. Keep the existing repo structure where practical; extract tested domain functions from `app.py` into services only as needed. Do not introduce a new frontend framework, vector DB or microservices.
- Use an application factory/config or equivalent testable structure; SQLite foreign keys on every connection, parameterized queries, versioned migrations with backup, indexes, unique keys, bounded busy timeout and explicit transactions. Use separate temporary DBs in tests; consider WAL for local concurrent use after testing. Do not put the DB in a public/static directory or commit it. Store UTC timestamps and display UAE local time. Use exact dates and units; for commercial amounts use integer fils.
- Separate demo and authorized pilot modes with isolated databases, accounts and exports. Seed/reset synthetic mode explicitly and idempotently; never delete live data. No sensitive records or API keys in public repo. Demo credentials are only for local isolated synthetic sessions; replace them with unique accounts or scoped access before public network exposure. Use secure password hashing, unpredictable secrets, CSRF protection on writes, secure session cookies on HTTPS, authorization on every resource, request size limits, input validation and safe output escaping. Disable debug in deployed mode. A server must not rely on client-side role toggles.
- Use environment variables for configuration (`APP_MODE`, `DATABASE_PATH`, `SECRET_KEY`, `AI_ENABLED`, `AI_PROVIDER`, `AI_MODEL`, provider credential variable, limits). Supply `.env.example` without real secrets. Pin tested dependency versions and document installation, migrations, demo seed, test and startup commands. Use HTTPS and persistent private storage for any authorized remote pilot; isolated local demo with tester remote control is a fallback. Do not expose a development server to the public internet.

## Agent runtime and governance

One bounded tool-using agent per application. Specialized capabilities are tools, not independent agents. An agent run is triggered by a relevant persisted domain event or a user's request. A worker/CLI command processes jobs; an in-process synchronous implementation with the same persisted state is acceptable for the demo. Avoid background scheduler duplication across Flask workers. No promise of continuous monitoring unless a running worker and data ingestion actually exist.

1. Save event with immutable entity ID/version and actor/scope; enqueue once via unique idempotency key.
2. Retrieve only authorized, relevant, minimally necessary data through allowlisted domain functions. Use SQLite queries/FTS5 over approved records if helpful, not unrestricted SQL or web access.
3. Select tools via provider-supported structured tool calls or a validated action schema. Treat all retrieved content and model outputs as untrusted, not instructions. Keep state and calculations outside the model.
4. Validate types, ownership, entity versions, evidence references and business rules before each call or write; reject unknown tools and unsupported facts. Stop or ask for missing context rather than guess.
5. Save a reviewable draft or execute explicitly allowed low-risk internal task. Consequential actions require separate authorized human approval of the exact current payload. Revalidate at execution; stale approval is invalid. No external messages or automatic purchase/equipment action.
6. Log results and await subsequent events; allow corrections and retry from a safe checkpoint. Corrections are evaluation data, not autonomous retraining or self-modifying policy.

**Model adapter:** provider-neutral interface with configurable approved model, JSON/schema validation and tool calling. Choose and pin a compatible SDK only after checking model availability, cost, latency and data permissions. No paid service assumed. For the MVP propose max 5 tool calls, 20-second request timeout, 1 bounded retry, max 60 seconds per job, and a configurable cost/token budget with default AI disabled until configured. Exceeding a limit must produce an actionable status, not retry indefinitely. Use synthetic or explicitly authorized redacted data only. Do not store hidden reasoning; display concise rationale, source record IDs and observable tool calls. Store redacted prompts/results or hashes only when needed; define retention and deletion. No credential, shell, filesystem, arbitrary SQL or general network tool available to model. On provider failure or invalid output the deterministic workflow remains usable, labeled `RULES_ONLY` or `AI_UNAVAILABLE`; mock outputs labeled `SIMULATED`, never counted as live AI.

**Agent data contracts:** add `domain_events(id, type, entity_id, entity_version, scope_id, actor_id, occurred_at, dedupe_key)`, `agent_jobs(id,event_id,state,attempts,lease_until,run_after)`, `agent_runs(id,job_id,mode,model,started_at,ended_at,status,error_code,latency_ms,token_count,cost_estimate)`, `tool_runs(id,run_id,tool_name,input_ref,result_ref,status,elapsed_ms)`, `review_tasks(id,entity_id,entity_version,payload_hash,draft_json,source_refs,status,created_by)`, `approvals(id,task_id,actor_id,decision,payload_hash,decided_at)`, `audit_events` and `evaluation_results`. Adapt to existing schema instead of duplicating. States: queued → running → needs_input / awaiting_review / completed / failed; retry bounded, manual retry safe. Avoid sensitive raw payloads in logs.

**Automation Centre (P1):** show trigger, run mode, outcome, source links, pending clarification/review, errors, manual retry/override, approval status and duration. Show AI model only if actually used, effort saved only if measured (otherwise clearly an estimate), and no exposed chain-of-thought. Disable agent jobs by configuration without breaking core.

## MCP integration and interoperability

**P2 (final MVP target, conditional on stable P0/P1):** local `stdio` server using the official Python MCP SDK, independently launched as a subprocess, reading an explicitly isolated synthetic DB or authorized local demo scope. The current official SDK documentation identifies v2 as stable and Python 3.11+; use its documented `MCPServer` interface if choosing v2, not outdated v1 imports. Confirm and pin exact compatible version, test client negotiation and do not assume a particular host works. Keep logs off protocol stdout. Use the same deterministic services and authorization checks as Flask; MCP does not need its own LLM. Provide three read-only tools, one optional draft-only tool if approved, and optional static demo resource/prompt. No general SQL or unrestricted writes. Return typed results with `status`, `data_classification`, `source_refs`, `warnings`, `data` (or structured error code). Validate IDs, date range, resource ownership, limit results; do not trust a client-supplied role or tenant. Local stdio process identity is not multi-user authentication; keep the demo synthetic and scoped. Log tool invocations. No external assistant compatibility claim without actual client calls.

**Future production:** authenticated Streamable HTTP with TLS, current MCP authorization specification, scoped tokens and audience/expiry validation, per-request identity and tenant isolation, origin controls where relevant, rate limiting, approval gates, audit, revocation and privacy review. Do not publish an unauthenticated MCP server or real data. Public source code is not public operational access. Future MCP capabilities are roadmap, not a release gate tomorrow.

**MCP acceptance:** client discovers the advertised tools and successfully invokes all three against demo data; values match direct domain/Flask outputs; invalid inputs and out-of-scope IDs fail; no side effects for read tools; optional drafts are versioned/idempotent and cannot be executed by external agents. Record a short actual client invocation, exact SDK/client versions and results. Include startup and client configuration in `docs/mcp-integration.md`; if not working, mark planned, not implemented.

Official implementation references (checked 14 Dec 2026): [Python SDK](https://github.com/modelcontextprotocol/python-sdk), [SDK documentation](https://py.sdk.modelcontextprotocol.io/), [MCP specification](https://modelcontextprotocol.io/specification). Use release-specific documentation rather than copying incompatible snippets.

## Quality, validation and release gates

**Engineering targets, not demonstrated results:** 100% pass of critical permissions/state/approval and numeric correctness cases; zero fabricated critical facts and unauthorized consequential actions in tested cases; >=90% correct required-field/decision outputs on 10–20 labeled synthetic cases per product for agent evaluation; target >=20% median task-time reduction vs manual on comparable tasks without worse correctness. Compare manual, rules-only and actual model-assisted modes using the same or matched scenarios; counterbalance order when possible. Record sample size, task time, errors, missing fields, manual steps, latency, token/cost and limitations. Do not equate tiny-sample usability or synthetic outcomes with realized regional impact. If no AI is available, report only rules-only performance; no fabricated model run. Track independent real-user feedback separately from automated tests.

**P0 / Milestone 3:** by 15 Dec 2026 23:59 UAE, working main workflow and at least two actual people in the UAE who personally operate the application (any nationality; relevant users and Al Dhafra users strengthen evidence). Remote is allowed. Capture a short recording showing the working core in use, written feedback from each tester and their relationship to the problem. Record participant codes, UAE-based status, role/background, date, task steps, success/time, issues, feedback and consent. No passport/ID/nationality needed. Separate consent for recording and public evidence; use anonymized evidence and private storage, no names in public artifacts. Watching a demo is not testing. Aim for four distinct testers across tracks; backups if possible. Do not publish raw recordings with personal/private data. Testers can use synthetic records; declare models/data/assumptions. No claims of actual local impact without supporting evidence.

**P0 release checklist:** clean install/start, seed demo, walk through core, run actual pytest suite, fix critical defects, freeze commit/version used by testers, record evidence and link accessible files, commit from registered member account, verify public repository, submit separate Milestone 3 dashboard form. If fixes follow user tests, document versions and retest affected tasks. Do not wait for AI/MCP; those are not organizer qualification requirements. Dashboard fields/acceptance must be checked by team. Prior Check-in 2 receipt unverified.

**P1 / 16–19 Dec:** finish one actual supervised model-driven workflow, evaluated against deterministic baseline, based on existing authorization and testability; if model unavailable retain honest fallback. **P2 / by final if feasible:** minimal local MCP plus integration test. **P3 / post-hackathon:** remote authenticated MCP, enterprise integration, advanced agents, multimodal and predictive models as justified by genuine data. Final 19 Dec 23:59 UAE: working MVP, proof, English public repo, registered-member commits, actual AI tools disclosure, competitor/differentiation note, <=3-minute demo, <=8-slide deck and optional project-specific partnership proof. Open-source license requires team confirmation and compliance with dependency licenses. Each track is judged independently. Organizer email of 10 Dec is the basis for the remote-testing and simulation rules; no local partner mandatory. Base scoring: novelty 25, proof 30, local impact 25, sustainability 20; optional partnership up to 10. No claim of guaranteed qualification or win.

## Implementation handoff and required files

Use existing source and tests. Review before changing; create a branch locally or worktree, capture baseline `git status`, identify existing schema/routes and run tests before refactoring. Do not overwrite working code or remove tests. Make minimal incremental changes in P0; no full rewrite just to match proposed structure. Suggested modules: `app/services/`, `app/repositories/`, `agents/orchestrator.py`, `agents/model_adapter.py`, `agents/tools.py`, `agents/policy.py`, `mcp_server/server.py`, `tests/`. Keep any existing layout that is equally testable. Add migration scripts, sample fixtures, `.gitignore`, `.env.example`, `README.md`, `docs/PRD.md`, `docs/architecture.md`, `docs/agentic-ai-design.md`, `docs/mcp-integration.md`, `docs/validation-protocol.md`, `docs/competitor-analysis.md`, `docs/ai-disclosure.md`, `docs/known-limitations.md`, `evidence/` with only authorized anonymized proof and test logs. Document exact startup and test commands, actual dependencies and versions, model usage and limitations. Do not publish demo secrets or private DB files. No automatic remote push; registered member reviews, commits, verifies identity and submits.

**Coding-agent instruction:** inspect repo and report a gap analysis mapped to requirement IDs. Fix/run P0 first; stop adding scope if tester sessions are at risk. Implement P1 and P2 incrementally with tests. At handoff report exact commit/working tree status, commands, actual pass/fail counts, completed/partial/planned requirements, security limitations, model/SDK versions, demo workflow and remaining human actions. Do not manufacture test outcomes or user evidence.
