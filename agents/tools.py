"""Allowlisted tools. Reads and review drafts only. No reserve, no publish, no accept."""

import json

from app import DecisionError, _case, _user, capacity_report

from agents.structure import structure_inquiry

AUTHORIZED = (
    "discover_artisan_crafts",
    "get_customization_options",
    "check_production_capacity",
    "structure_commission_request",
    "calculate_quotation",
    "prepare_quotation_draft",
    "get_commission_status",
    "prepare_repeat_commission",
)


def dispatch(conn, tool_name, actor_id, args, today):
    if tool_name not in AUTHORIZED:
        raise DecisionError("Unknown tool.")
    actor = _user(conn, actor_id)
    if actor is None or not actor["can_login"]:
        raise DecisionError("Unknown account.")
    args = args or {}
    handler = {
        "discover_artisan_crafts": _discover,
        "get_customization_options": _options,
        "check_production_capacity": _capacity,
        "structure_commission_request": _structure,
        "calculate_quotation": _calculate,
        "prepare_quotation_draft": _prepare,
        "get_commission_status": _status,
        "prepare_repeat_commission": _repeat,
    }[tool_name]
    return handler(conn, actor, args, today)


def draft_payload(conn, commission_id, today):
    case = _owned_case(conn, commission_id)
    report = capacity_report(
        conn, case["product_id"], case["quantity"], case["due_date"], today
    )
    return {
        "commission_id": commission_id,
        "request_version": 1,
        "quantity": case["quantity"],
        "option": case["option_value"],
        "desired_date": case["due_date"],
        "unit_price_fils": None,
        "total_fils": None,
        "needs_maker_price": True,
        "remaining": report["remaining"],
        "feasible": report["feasible"],
        "warnings": report["warnings"]
        + ["No unit price is stored. The maker must type the price. This is not a quote."],
        "not_a_quote": True,
    }


def payload_hash(payload):
    import hashlib

    body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()


def _envelope(data, warnings=None, refs=None):
    return {
        "status": "ok",
        "data_classification": "synthetic",
        "source_refs": refs or [],
        "warnings": warnings or [],
        "data": data,
    }


def _discover(conn, actor, args, today):
    limit = _limit(args.get("limit", 10))
    needle = str(args.get("query") or "").strip().lower()
    rows = conn.execute(
        """
        SELECT p.id, p.name, p.description, a.pseudonym, a.locality, a.eligibility_note
        FROM products p
        JOIN artisans a ON a.id = p.artisan_id
        ORDER BY p.id
        """
    ).fetchall()
    items = []
    for row in rows:
        blob = " ".join((row["name"], row["description"], row["pseudonym"])).lower()
        if needle and needle not in blob:
            continue
        items.append(
            {
                "product_id": row["id"],
                "name": row["name"],
                "pseudonym": row["pseudonym"],
                "locality": row["locality"],
                "eligibility_note": row["eligibility_note"],
                "description": row["description"],
                "synthetic": True,
            }
        )
        if len(items) >= limit:
            break
    return _envelope(items, refs=[f"product:{item['product_id']}" for item in items])


def _options(conn, actor, args, today):
    product_id = _int(args.get("product_id"), "Craft")
    row = conn.execute(
        "SELECT id, approved_options FROM products WHERE id = ?", (product_id,)
    ).fetchone()
    if row is None:
        raise DecisionError("Unknown craft.")
    return _envelope(
        {
            "product_id": row["id"],
            "options": json.loads(row["approved_options"]),
            "constraints": "One approved dye. Quantity is a positive whole number. The date must meet the lead time.",
        },
        refs=[f"product:{row['id']}"],
    )


def _capacity(conn, actor, args, today):
    report = capacity_report(
        conn,
        _int(args.get("product_id"), "Craft"),
        _int(args.get("quantity"), "Quantity"),
        args.get("desired_date"),
        today,
    )
    return _envelope(
        report,
        warnings=report["warnings"],
        refs=[f"batch:{report['batch_id']}"],
    )


def _structure(conn, actor, args, today):
    if actor["role"] != "visitor":
        raise DecisionError("Only a visitor can structure a request.")
    product_id = _int(args.get("product_id"), "Craft")
    row = conn.execute(
        "SELECT id, name, approved_options FROM products WHERE id = ?", (product_id,)
    ).fetchone()
    if row is None:
        raise DecisionError("Unknown craft.")
    result = structure_inquiry(
        str(args.get("text") or ""),
        approved_options=tuple(json.loads(row["approved_options"])),
        product_name=row["name"],
        today=today,
    )
    result["extracted"]["product_id"] = None if result["extracted"]["product_conflict"] else row["id"]
    return _envelope(result, warnings=result["warnings"], refs=[f"product:{row['id']}"])


def _calculate(conn, actor, args, today):
    case = _party(conn, actor, _int(args.get("commission_id"), "Request"))
    if _int(args.get("expected_version"), "Version") != 1:
        raise DecisionError("That request version is not current.")
    return _envelope(
        {
            "needs_maker_input": True,
            "unit_price_fils": None,
            "total_fils": None,
            "quantity": case["quantity"],
            "option": case["option_value"],
            "reason": "No maker price policy is stored. The maker must enter the unit price.",
        },
        refs=[f"commission:{case['id']}"],
    )


def _prepare(conn, actor, args, today):
    from app import _Txn, _stamp

    case = _party(conn, actor, _int(args.get("commission_id"), "Request"))
    if _int(args.get("expected_version"), "Version") != 1:
        raise DecisionError("That request version is not current.")
    body = draft_payload(conn, case["id"], today)
    digest = payload_hash(body)
    hints = [item for item in (args.get("question_hints") or []) if isinstance(item, str)][:5]
    stored = dict(body)
    stored["questions"] = hints
    with _Txn(conn):
        existing = conn.execute(
            """
            SELECT id FROM review_tasks
            WHERE entity_id = ? AND payload_hash = ? AND status = 'pending'
            """,
            (case["id"], digest),
        ).fetchone()
        if existing is None:
            conn.execute(
                """
                INSERT INTO review_tasks (
                    entity_id, entity_version, payload_hash, draft_json, source_refs,
                    status, created_by, created_at
                ) VALUES (?, 1, ?, ?, ?, 'pending', ?, ?)
                """,
                (
                    case["id"],
                    digest,
                    json.dumps(stored, sort_keys=True),
                    json.dumps([f"commission:{case['id']}"]),
                    actor["id"],
                    _stamp(today),
                ),
            )
    return _envelope(
        {"commission_id": case["id"], "payload_hash": digest, "not_a_quote": True},
        warnings=body["warnings"],
        refs=[f"commission:{case['id']}"],
    )


def _status(conn, actor, args, today):
    case = _party(conn, actor, _int(args.get("commission_id"), "Request"))
    current = conn.execute(
        "SELECT MAX(version) AS version FROM quotation_versions WHERE commission_id = ?",
        (case["id"],),
    ).fetchone()["version"]
    return _envelope(
        {
            "commission_id": case["id"],
            "product_id": case["product_id"],
            "status": case["status"],
            "quantity": case["quantity"],
            "option": case["option_value"],
            "due_date": case["due_date"],
            "current_quote_version": current,
            "accepted": case["status"] == "accepted",
            "synthetic": True,
        },
        warnings=["Synthetic case. Not a payment."],
        refs=[f"commission:{case['id']}"],
    )


def _repeat(conn, actor, args, today):
    case = _party(conn, actor, _int(args.get("commission_id"), "Request"))
    if actor["id"] != case["buyer_id"] or case["status"] != "accepted":
        raise DecisionError("A repeat draft follows your own accepted commission.")
    return _envelope(
        {
            "parent_commission_id": case["id"],
            "inherits_price": False,
            "inherits_reservation": False,
            "needs_new_request": True,
        },
        warnings=["A repeat is a new inquiry and needs a new quote."],
        refs=[f"commission:{case['id']}"],
    )


def _party(conn, actor, commission_id):
    case = _owned_case(conn, commission_id)
    if actor["id"] not in (case["buyer_id"], case["maker_user_id"]):
        raise DecisionError("You cannot view this request.")
    return case


def _owned_case(conn, commission_id):
    case = _case(conn, commission_id)
    if case is None:
        raise DecisionError("Unknown request.")
    return case


def _int(value, label):
    if isinstance(value, bool) or not isinstance(value, int):
        raise DecisionError(f"{label} must be a whole number.")
    return value


def _limit(value):
    if value is None:
        return 10
    if isinstance(value, bool) or not isinstance(value, int):
        raise DecisionError("Limit must be from 1 to 20.")
    if value < 1 or value > 20:
        raise DecisionError("Limit must be from 1 to 20.")
    return value
