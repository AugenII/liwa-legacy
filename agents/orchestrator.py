"""Run one agent job inline. The model never publishes a quote or reserves capacity."""

import json
import time

from app import DecisionError, _Txn, _case, _stamp, _user, issue_quote

from agents.model_adapter import load_adapter
from agents.tools import dispatch, draft_payload
from agents.tools import payload_hash as hash_payload

# ponytail: at most five tool calls and two attempts per job. Ceiling: a queue
# worker can raise the cap once a real provider budget is measured.
MAX_TOOL_CALLS = 5
MAX_ATTEMPTS = 2


def on_commission_submitted(conn, commission_id, actor_id, today):
    case = _case(conn, commission_id)
    if case is None:
        raise DecisionError("Unknown request.")
    if actor_id != case["buyer_id"]:
        raise DecisionError("Only the buyer can open this agent run.")
    event_type = "repeat_requested" if case["parent_id"] else "commission_submitted"
    dedupe = f"{event_type}:{commission_id}:1"
    existing = conn.execute(
        "SELECT id FROM domain_events WHERE dedupe_key = ?", (dedupe,)
    ).fetchone()
    if existing is not None:
        job = conn.execute(
            "SELECT id, state FROM agent_jobs WHERE event_id = ?", (existing["id"],)
        ).fetchone()
        return {"job_id": job["id"], "duplicate": True, "state": job["state"]}
    with _Txn(conn):
        event_id = conn.execute(
            """
            INSERT INTO domain_events (
                type, entity_id, entity_version, scope_id, actor_id, occurred_at, dedupe_key
            ) VALUES (?, ?, 1, ?, ?, ?, ?)
            """,
            (event_type, commission_id, case["product_id"], actor_id, _stamp(today), dedupe),
        ).lastrowid
        job_id = conn.execute(
            """
            INSERT INTO agent_jobs (event_id, state, attempts, lease_until, run_after)
            VALUES (?, 'queued', 0, NULL, ?)
            """,
            (event_id, _stamp(today)),
        ).lastrowid
    _run_job(conn, job_id, actor_id, today)
    state = conn.execute("SELECT state FROM agent_jobs WHERE id = ?", (job_id,)).fetchone()["state"]
    return {"job_id": job_id, "duplicate": False, "state": state}


def approve_review(
    conn,
    *,
    actor_id,
    task_id,
    payload_hash,
    unit_price_fils,
    expires_on,
    completion_date,
    today,
):
    task = conn.execute("SELECT * FROM review_tasks WHERE id = ?", (task_id,)).fetchone()
    if task is None:
        raise DecisionError("Unknown review.")
    if task["status"] != "pending":
        raise DecisionError("This review is no longer pending.")
    if task["payload_hash"] != payload_hash:
        raise DecisionError("This approval is stale.")
    fresh = draft_payload(conn, task["entity_id"], today)
    if hash_payload(fresh) != payload_hash:
        raise DecisionError("This approval is stale.")
    if not fresh["feasible"]:
        raise DecisionError("Capacity or the date is not feasible, so this cannot be quoted.")
    case = _case(conn, task["entity_id"])
    maker = _user(conn, actor_id)
    if maker is None or maker["role"] != "artisan" or case["maker_user_id"] != actor_id:
        raise DecisionError("Only the maker can approve this draft.")
    issue_quote(
        conn,
        artisan_user_id=actor_id,
        commission_id=case["id"],
        unit_price_fils=unit_price_fils,
        expires_on=expires_on,
        completion_date=completion_date,
        today=today,
    )
    with _Txn(conn):
        marked = conn.execute(
            """
            UPDATE review_tasks SET status = 'approved'
            WHERE id = ? AND status = 'pending'
            """,
            (task_id,),
        )
        if marked.rowcount != 1:
            raise DecisionError("This review is no longer pending.")
        conn.execute(
            """
            INSERT INTO approvals (task_id, actor_id, decision, payload_hash, decided_at)
            VALUES (?, ?, 'approved', ?, ?)
            """,
            (task_id, actor_id, payload_hash, _stamp(today)),
        )
        conn.execute(
            """
            INSERT INTO audit_events (actor_label, action, entity_ref, created_at)
            VALUES (?, 'review_approved', ?, ?)
            """,
            (str(actor_id), f"review:{task_id}", _stamp(today)),
        )
        conn.execute(
            """
            UPDATE agent_jobs SET state = 'completed'
            WHERE event_id = (
                SELECT id FROM domain_events WHERE entity_id = ? ORDER BY id DESC LIMIT 1
            )
            """,
            (case["id"],),
        )


def process_queued(conn, today):
    rows = conn.execute(
        "SELECT id, event_id FROM agent_jobs WHERE state = 'queued'"
    ).fetchall()
    for row in rows:
        actor_id = conn.execute(
            "SELECT actor_id FROM domain_events WHERE id = ?", (row["event_id"],)
        ).fetchone()["actor_id"]
        _run_job(conn, row["id"], actor_id, today)
    return len(rows)


def pending_reviews(conn, maker_id):
    rows = conn.execute(
        """
        SELECT t.id, t.payload_hash, t.draft_json, c.id AS commission_id, c.due_date
        FROM review_tasks t
        JOIN commissions c ON c.id = t.entity_id
        JOIN products p ON p.id = c.product_id
        JOIN artisans a ON a.id = p.artisan_id
        WHERE a.user_id = ? AND t.status = 'pending'
        ORDER BY t.id
        """,
        (maker_id,),
    ).fetchall()
    reviews = []
    for row in rows:
        draft = json.loads(row["draft_json"])
        reviews.append(
            {
                "id": row["id"],
                "payload_hash": row["payload_hash"],
                "commission_id": row["commission_id"],
                "due_date": row["due_date"],
                "summary": (
                    f"{draft['quantity']} {draft['option']}. "
                    "Price is empty until you type it. This is not a quote yet."
                ),
            }
        )
    return reviews


def recent_runs(conn, maker_id):
    return conn.execute(
        """
        SELECT r.mode, r.model, r.status, r.error_code, r.latency_ms, e.type, e.entity_id
        FROM agent_runs r
        JOIN agent_jobs j ON j.id = r.job_id
        JOIN domain_events e ON e.id = j.event_id
        JOIN commissions c ON c.id = e.entity_id
        JOIN products p ON p.id = c.product_id
        JOIN artisans a ON a.id = p.artisan_id
        WHERE a.user_id = ?
        ORDER BY r.id DESC
        LIMIT 8
        """,
        (maker_id,),
    ).fetchall()


def _run_job(conn, job_id, actor_id, today):
    job = conn.execute("SELECT * FROM agent_jobs WHERE id = ?", (job_id,)).fetchone()
    if job["attempts"] >= MAX_ATTEMPTS:
        with _Txn(conn):
            conn.execute("UPDATE agent_jobs SET state = 'failed' WHERE id = ?", (job_id,))
        return
    event = conn.execute(
        "SELECT * FROM domain_events WHERE id = ?", (job["event_id"],)
    ).fetchone()
    with _Txn(conn):
        conn.execute(
            "UPDATE agent_jobs SET state = 'running', attempts = attempts + 1 WHERE id = ?",
            (job_id,),
        )
    adapter = load_adapter()
    started = time.perf_counter()
    started_at = _stamp(today)
    log = []
    error_code = None
    state = "failed"
    run_mode = adapter.mode
    run_model = None
    try:
        commission_id = event["entity_id"]
        status = _call(
            conn,
            log,
            "get_commission_status",
            actor_id,
            {"commission_id": commission_id},
            today,
        )
        _call(
            conn,
            log,
            "check_production_capacity",
            actor_id,
            {
                "product_id": status["data"]["product_id"],
                "quantity": status["data"]["quantity"],
                "desired_date": status["data"]["due_date"],
            },
            today,
        )
        _call(
            conn,
            log,
            "calculate_quotation",
            actor_id,
            {"commission_id": commission_id, "expected_version": 1},
            today,
        )
        hinted = adapter.complete(
            system="Ask only about missing fields. Never set a price or accept a quote.",
            user="fields are already stored on the commission",
        )
        run_mode = hinted.mode
        run_model = hinted.model if hinted.live else None
        if hinted.mode == "AI_UNAVAILABLE":
            error_code = hinted.error_code
        _call(
            conn,
            log,
            "prepare_quotation_draft",
            actor_id,
            {
                "commission_id": commission_id,
                "expected_version": 1,
                "question_hints": hinted.questions,
            },
            today,
        )
        state = "awaiting_review"
    except DecisionError:
        error_code = error_code or "decision"
        state = "failed"
    latency_ms = int((time.perf_counter() - started) * 1000)
    with _Txn(conn):
        conn.execute("UPDATE agent_jobs SET state = ? WHERE id = ?", (state, job_id))
        run_id = conn.execute(
            """
            INSERT INTO agent_runs (
                job_id, mode, model, started_at, ended_at, status, error_code,
                latency_ms, token_count, cost_estimate
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL)
            """,
            (
                job_id,
                run_mode,
                run_model,
                started_at,
                _stamp(today),
                state,
                error_code,
                latency_ms,
            ),
        ).lastrowid
        for item in log:
            conn.execute(
                """
                INSERT INTO tool_runs (run_id, tool_name, input_ref, result_ref, status, elapsed_ms)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    item["tool_name"],
                    item["input_ref"],
                    item["status"],
                    item["status"],
                    item["elapsed_ms"],
                ),
            )


def _call(conn, log, name, actor_id, args, today):
    if len(log) >= MAX_TOOL_CALLS:
        raise DecisionError("Tool call budget reached.")
    started = time.perf_counter()
    status = "error"
    try:
        result = dispatch(conn, name, actor_id, args, today)
        status = "ok"
        return result
    finally:
        safe = {key: value for key, value in args.items() if key != "question_hints"}
        log.append(
            {
                "tool_name": name,
                "status": status,
                "elapsed_ms": int((time.perf_counter() - started) * 1000),
                "input_ref": json.dumps(safe, sort_keys=True, default=str),
            }
        )
