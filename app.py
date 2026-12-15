"""Liwa Legacy synthetic commission core.

Run from this directory:
    pip install -r requirements.txt && python app.py
    pytest

Demo data is fictional. No real artisan, order, payment, or income.
"""

import datetime as dt
import hashlib
import json
import os
import re
import secrets
import sqlite3
import sys
from pathlib import Path

from flask import (
    Flask,
    abort,
    g,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)

from ai_draft import BANNED_INQUIRY, INQUIRY_SYSTEM, draft_text

ROOT = Path(__file__).resolve().parent
DEFAULT_DB = ROOT / "data" / "synthetic_demo.sqlite"


def load_local_env(path=None):
    """Read KEY=VALUE from .env. A variable already set in the process wins."""
    env_path = Path(path) if path else ROOT / ".env"
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if not key or key in os.environ:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ[key] = value


# pytest imports this module and sets its own env. Do not overlay .env there.
if "pytest" not in sys.modules:
    load_local_env()
# ponytail: demo passwords are the public word "demo", compared in plaintext.
# Ceiling: a synthetic login only. Do not reuse this for a real person.
DEMO_PASSWORD = "demo"
APPROVED_OPTIONS = ("undyed", "indigo", "madder")
OPEN_QUOTE_STATES = ("inquiry", "quoted", "revision_requested")

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('artisan', 'visitor')),
    display_name TEXT NOT NULL,
    can_login INTEGER NOT NULL CHECK (can_login IN (0, 1))
);

CREATE TABLE IF NOT EXISTS artisans (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
    pseudonym TEXT NOT NULL,
    locality TEXT NOT NULL,
    eligibility_note TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY,
    artisan_id INTEGER NOT NULL REFERENCES artisans(id),
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    approved_options TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS production_batches (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id),
    capacity INTEGER NOT NULL CHECK (capacity >= 0),
    lead_time_days INTEGER NOT NULL CHECK (lead_time_days >= 0),
    committed_quantity INTEGER NOT NULL CHECK (committed_quantity >= 0),
    synthetic_label TEXT NOT NULL,
    CHECK (committed_quantity <= capacity)
);

CREATE TABLE IF NOT EXISTS commissions (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id),
    buyer_id INTEGER NOT NULL REFERENCES users(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    option_value TEXT NOT NULL,
    due_date TEXT NOT NULL,
    origin TEXT NOT NULL,
    parent_id INTEGER REFERENCES commissions(id),
    status TEXT NOT NULL CHECK (status IN (
        'inquiry', 'quoted', 'accepted', 'cancelled', 'revision_requested'
    )),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quotation_versions (
    id INTEGER PRIMARY KEY,
    commission_id INTEGER NOT NULL REFERENCES commissions(id),
    version INTEGER NOT NULL,
    unit_price_fils INTEGER NOT NULL CHECK (unit_price_fils > 0),
    total_fils INTEGER NOT NULL CHECK (total_fils > 0),
    delivery_date TEXT NOT NULL,
    expires_on TEXT NOT NULL,
    spec_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (commission_id, version)
);

CREATE TABLE IF NOT EXISTS reservations (
    id INTEGER PRIMARY KEY,
    commission_id INTEGER NOT NULL UNIQUE REFERENCES commissions(id),
    batch_id INTEGER NOT NULL REFERENCES production_batches(id),
    quote_version INTEGER,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    status TEXT NOT NULL CHECK (status IN ('active', 'released')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    commission_id INTEGER REFERENCES commissions(id),
    actor_id INTEGER REFERENCES users(id),
    kind TEXT NOT NULL,
    detail TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS external_outcomes (
    id INTEGER PRIMARY KEY,
    commission_id INTEGER NOT NULL UNIQUE REFERENCES commissions(id),
    fulfillment TEXT,
    payment TEXT,
    note TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS consent_records (
    id INTEGER PRIMARY KEY,
    subject TEXT NOT NULL,
    purpose TEXT NOT NULL,
    granted INTEGER NOT NULL,
    note TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS domain_events (
    id INTEGER PRIMARY KEY,
    type TEXT NOT NULL,
    entity_id INTEGER NOT NULL,
    entity_version INTEGER NOT NULL,
    scope_id INTEGER,
    actor_id INTEGER,
    occurred_at TEXT NOT NULL,
    dedupe_key TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS agent_jobs (
    id INTEGER PRIMARY KEY,
    event_id INTEGER NOT NULL UNIQUE REFERENCES domain_events(id),
    state TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    lease_until TEXT,
    run_after TEXT
);

CREATE TABLE IF NOT EXISTS agent_runs (
    id INTEGER PRIMARY KEY,
    job_id INTEGER NOT NULL REFERENCES agent_jobs(id),
    mode TEXT NOT NULL,
    model TEXT,
    started_at TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    status TEXT NOT NULL,
    error_code TEXT,
    latency_ms INTEGER,
    token_count INTEGER,
    cost_estimate INTEGER
);

CREATE TABLE IF NOT EXISTS tool_runs (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES agent_runs(id),
    tool_name TEXT NOT NULL,
    input_ref TEXT NOT NULL,
    result_ref TEXT NOT NULL,
    status TEXT NOT NULL,
    elapsed_ms INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS review_tasks (
    id INTEGER PRIMARY KEY,
    entity_id INTEGER NOT NULL REFERENCES commissions(id),
    entity_version INTEGER NOT NULL,
    payload_hash TEXT NOT NULL,
    draft_json TEXT NOT NULL,
    source_refs TEXT NOT NULL,
    status TEXT NOT NULL,
    created_by INTEGER,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES review_tasks(id),
    actor_id INTEGER NOT NULL,
    decision TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    decided_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY,
    actor_label TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_ref TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evaluation_results (
    id INTEGER PRIMARY KEY,
    mode TEXT NOT NULL,
    passed INTEGER NOT NULL,
    total INTEGER NOT NULL,
    live_model INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
"""


class DecisionError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


class _Txn:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        self.conn.execute("BEGIN IMMEDIATE")
        return self.conn

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.conn.execute("COMMIT")
        else:
            self.conn.execute("ROLLBACK")
        return False


def connect(path):
    conn = sqlite3.connect(path, timeout=5, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    # ponytail: one 5s lock wait. Ceiling: WAL plus a short retry if this still raises.
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def hash_password(password):
    # ponytail: 20k iterations. The demo password is printed on the login page.
    # Ceiling: unique passwords and a higher work factor before any real account.
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 20_000)
    return f"pbkdf2$20000${salt}${digest.hex()}"


def check_password(stored, password):
    if not isinstance(stored, str) or not isinstance(password, str):
        return False
    if stored.startswith("pbkdf2$"):
        try:
            _scheme, iterations, salt, expected = stored.split("$", 3)
            digest = hashlib.pbkdf2_hmac(
                "sha256",
                password.encode(),
                bytes.fromhex(salt),
                int(iterations),
            )
        except (ValueError, TypeError):
            return False
        return secrets.compare_digest(digest.hex(), expected)
    return secrets.compare_digest(stored, password)


def init_db(conn):
    conn.executescript(SCHEMA)


def _stamp(today=None):
    if today is None:
        return dt.datetime.now().replace(microsecond=0).isoformat()
    return dt.datetime.combine(today, dt.time(8, 0)).isoformat(timespec="minutes")


def _as_date(value):
    if type(value) is dt.date:
        return value
    if isinstance(value, str):
        try:
            return dt.date.fromisoformat(value)
        except ValueError:
            raise DecisionError("That date is not a real calendar date.") from None
    raise DecisionError("That date is not a real calendar date.")


def units(count):
    count = int(count)
    noun = "unit" if abs(count) == 1 else "units"
    return f"{count} {noun}"


def format_aed(fils):
    fils = int(fils)
    sign = "-" if fils < 0 else ""
    dirhams, sub = divmod(abs(fils), 100)
    if sub:
        return f"{sign}AED {dirhams}.{sub:02d}"
    return f"{sign}AED {dirhams}"


def shown_date(value):
    if value is None or value == "":
        return ""
    text = value.isoformat() if isinstance(value, (dt.date, dt.datetime)) else str(value)
    if "T" in text:
        stamp = dt.datetime.fromisoformat(text)
        return f"{stamp.day} {stamp.strftime('%b %Y, %H:%M')}"
    day = dt.date.fromisoformat(text[:10])
    return f"{day.day} {day.strftime('%b %Y')}"


_ONE_UNIT = re.compile(r"\b1 units\b")
_ISO_DAY = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_FILS = re.compile(r"\b(\d+) fils\b")


def tidy_units(text):
    # ponytail: rewrites stored event sentences. Ceiling: a fils count inside
    # a word, or a date that is not YYYY-MM-DD, stays as written.
    text = _ONE_UNIT.sub("1 unit", text or "")

    def as_day(match):
        try:
            return shown_date("-".join(match.groups()))
        except ValueError:
            return match.group(0)

    text = _ISO_DAY.sub(as_day, text)
    return _FILS.sub(lambda match: format_aed(int(match.group(1))), text)


def status_label(value):
    return str(value).replace("_", " ").capitalize()


def _safe_next(value):
    if (
        not isinstance(value, str)
        or not value.startswith("/")
        or value.startswith("//")
        or "\\" in value
    ):
        return url_for("craft")
    return value


def _whole_number(value, label, allow_zero=False):
    if isinstance(value, bool) or not isinstance(value, int):
        raise DecisionError(f"{label} must be a whole number.")
    if value < 0 or (value == 0 and not allow_zero):
        raise DecisionError(f"{label} must be a positive whole number.")
    return value


def _event(conn, commission_id, actor_id, kind, detail, today=None):
    conn.execute(
        """
        INSERT INTO events (commission_id, actor_id, kind, detail, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (commission_id, actor_id, kind, detail, _stamp(today)),
    )


def _ids_from_db(conn):
    maker = conn.execute("SELECT id FROM users WHERE username = 'maker'").fetchone()["id"]
    visitor = conn.execute(
        "SELECT id FROM users WHERE username = 'visitor'"
    ).fetchone()["id"]
    product = conn.execute("SELECT id FROM products LIMIT 1").fetchone()["id"]
    batch = conn.execute("SELECT id FROM production_batches LIMIT 1").fetchone()["id"]
    prior = conn.execute(
        "SELECT id FROM commissions WHERE origin = 'synthetic opening hold'"
    ).fetchone()["id"]
    return {
        "maker_id": maker,
        "visitor_id": visitor,
        "product_id": product,
        "batch_id": batch,
        "prior_commission_id": prior,
    }


def seed_demo(conn, today):
    """Fictional worked example: capacity 8, 2 already reserved, 6 remaining."""
    if conn.execute("SELECT 1 FROM users WHERE username = 'maker'").fetchone():
        return _ids_from_db(conn)
    with _Txn(conn):
        maker_id = conn.execute(
            """
            INSERT INTO users (username, password, role, display_name, can_login)
            VALUES ('maker', ?, 'artisan', 'Fictional Artisan A', 1)
            """,
            (hash_password(DEMO_PASSWORD),),
        ).lastrowid
        conn.execute(
            """
            INSERT INTO users (username, password, role, display_name, can_login)
            VALUES ('visitor', ?, 'visitor', 'Fictional Visitor', 1)
            """,
            (hash_password(DEMO_PASSWORD),),
        )
        prior_id = conn.execute(
            """
            INSERT INTO users (username, password, role, display_name, can_login)
            VALUES ('prior-hold', ?, 'visitor', 'Synthetic prior hold', 0)
            """,
            (hash_password(DEMO_PASSWORD),),
        ).lastrowid
        artisan_id = conn.execute(
            """
            INSERT INTO artisans (user_id, pseudonym, locality, eligibility_note)
            VALUES (?, 'Artisan A', 'Liwa, Al Dhafra (fictional)', ?)
            """,
            (
                maker_id,
                "Synthetic profile. No real maker has been verified.",
            ),
        ).lastrowid
        product_id = conn.execute(
            """
            INSERT INTO products (artisan_id, name, description, approved_options)
            VALUES (?, 'Customizable woven pouch', ?, ?)
            """,
            (
                artisan_id,
                "A small carrying pouch in palm fiber. The maker keeps the "
                "construction and offers three dyes. Fictional craft for this "
                "demonstration, not a real artisan's listing.",
                json.dumps(list(APPROVED_OPTIONS)),
            ),
        ).lastrowid
        batch_id = conn.execute(
            """
            INSERT INTO production_batches (
                product_id, capacity, lead_time_days, committed_quantity, synthetic_label
            ) VALUES (?, 8, 14, 2, ?)
            """,
            (product_id, "Synthetic batch. Not a workshop record."),
        ).lastrowid
        commission_id = conn.execute(
            """
            INSERT INTO commissions (
                product_id, buyer_id, quantity, option_value, due_date, origin,
                parent_id, status, created_at
            ) VALUES (?, ?, 2, 'undyed', '2026-10-15', 'synthetic opening hold',
                      NULL, 'accepted', ?)
            """,
            (product_id, prior_id, _stamp(today)),
        ).lastrowid
        conn.execute(
            """
            INSERT INTO reservations (
                commission_id, batch_id, quote_version, quantity, status, created_at
            ) VALUES (?, ?, NULL, 2, 'active', ?)
            """,
            (commission_id, batch_id, _stamp(today)),
        )
        conn.execute(
            """
            INSERT INTO external_outcomes (commission_id, fulfillment, payment, note)
            VALUES (?, NULL, NULL, ?)
            """,
            (
                commission_id,
                "Synthetic opening hold. Payment and fulfillment are empty.",
            ),
        )
        _event(
            conn,
            commission_id,
            None,
            "opening_hold",
            "Synthetic opening hold of 2 units. Not a demo login and not income.",
            today,
        )
        conn.execute(
            """
            INSERT INTO consent_records (subject, purpose, granted, note)
            VALUES (?, ?, 0, ?)
            """,
            (
                "none",
                "synthetic demonstration",
                "No real person has consented. This demo did not involve a participant.",
            ),
        )
    return _ids_from_db(conn)


def _user(conn, user_id):
    return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def _batch_for_product(conn, product_id):
    # ponytail: one open batch per craft. Ceiling: a second batch needs an explicit chooser.
    return conn.execute(
        "SELECT * FROM production_batches WHERE product_id = ?",
        (product_id,),
    ).fetchone()


def _case(conn, commission_id):
    return conn.execute(
        """
        SELECT c.*, a.user_id AS maker_user_id, b.id AS batch_id,
               b.capacity, b.committed_quantity, b.lead_time_days, p.name AS product_name,
               p.approved_options
        FROM commissions c
        JOIN products p ON p.id = c.product_id
        JOIN artisans a ON a.id = p.artisan_id
        JOIN production_batches b ON b.product_id = p.id
        WHERE c.id = ?
        """,
        (commission_id,),
    ).fetchone()


def capacity_report(conn, product_id, quantity, desired_date, today):
    """Read-only feasibility. A quote is still not a reservation."""
    _whole_number(quantity, "Quantity")
    product = conn.execute(
        "SELECT id, name FROM products WHERE id = ?", (product_id,)
    ).fetchone()
    if product is None:
        raise DecisionError("Unknown craft.")
    batch = _batch_for_product(conn, product_id)
    if batch is None:
        raise DecisionError("Unknown batch.")
    due = _as_date(desired_date)
    earliest = today + dt.timedelta(days=batch["lead_time_days"])
    remaining = batch["capacity"] - batch["committed_quantity"]
    warnings = []
    feasible = True
    if due < today:
        feasible = False
        warnings.append("That date is in the past.")
    if due < earliest:
        feasible = False
        warnings.append(
            f"That date is too soon for the current lead time of {batch['lead_time_days']} days."
        )
    if quantity > remaining:
        feasible = False
        warnings.append("Quantity exceeds remaining capacity.")
    return {
        "product_id": product["id"],
        "product_name": product["name"],
        "batch_id": batch["id"],
        "remaining": remaining,
        "quantity": quantity,
        "desired_date": due.isoformat(),
        "earliest_completion": earliest.isoformat(),
        "feasible": feasible,
        "warnings": warnings,
    }


def remaining_capacity(conn, batch_id):
    row = conn.execute(
        """
        SELECT capacity - committed_quantity AS remaining
        FROM production_batches WHERE id = ?
        """,
        (batch_id,),
    ).fetchone()
    if row is None:
        raise DecisionError("Unknown batch.")
    return row["remaining"]


def inquiry_fallback(quantity, option):
    return (
        f"Please quote {quantity} {option} pouches. "
        "This is an inquiry. Nothing is reserved until I accept a quote the maker issues."
    )


def submit_request(
    conn, *, buyer_id, product_id, quantity, option, due_date, parent_id, today, note=""
):
    with _Txn(conn):
        buyer = _user(conn, buyer_id)
        if buyer is None or buyer["role"] != "visitor" or not buyer["can_login"]:
            raise DecisionError("Only a visitor can submit a request.")
        _whole_number(quantity, "Quantity")
        product = conn.execute(
            "SELECT * FROM products WHERE id = ?", (product_id,)
        ).fetchone()
        if product is None:
            raise DecisionError("Unknown craft.")
        approved = json.loads(product["approved_options"])
        if option not in approved:
            raise DecisionError("That option is not one the maker approved.")
        batch = _batch_for_product(conn, product_id)
        # ponytail: lead time is calendar days, not workshop days.
        # Ceiling: add a holiday calendar if a maker needs one.
        due = _as_date(due_date)
        earliest = today + dt.timedelta(days=batch["lead_time_days"])
        if due < earliest:
            raise DecisionError(
                f"That date is too soon for the current lead time of {batch['lead_time_days']} days."
            )
        if parent_id is not None:
            parent = conn.execute(
                "SELECT * FROM commissions WHERE id = ?", (parent_id,)
            ).fetchone()
            if (
                parent is None
                or parent["buyer_id"] != buyer_id
                or parent["product_id"] != product_id
            ):
                raise DecisionError("A repeat request must follow your own commission.")
        origin = "repeat request" if parent_id else "visitor encounter"
        commission_id = conn.execute(
            """
            INSERT INTO commissions (
                product_id, buyer_id, quantity, option_value, due_date, origin,
                parent_id, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'inquiry', ?)
            """,
            (
                product_id,
                buyer_id,
                quantity,
                option,
                due.isoformat(),
                origin,
                parent_id,
                _stamp(),
            ),
        ).lastrowid
        conn.execute(
            """
            INSERT INTO external_outcomes (commission_id, fulfillment, payment, note)
            VALUES (?, NULL, NULL, ?)
            """,
            (
                commission_id,
                "Synthetic record. Payment and fulfillment are empty.",
            ),
        )
        detail = (
            f"Inquiry for {units(quantity)}, option {option}, due {shown_date(due)}."
        )
        if parent_id:
            detail = f"Repeat of commission {parent_id}. " + detail + " Not accepted."
        cleaned = " ".join((note or "").split())
        if len(cleaned) > 500:
            cleaned = cleaned[:500].strip()
        if cleaned:
            detail += " Visitor note: " + cleaned
        _event(conn, commission_id, buyer_id, "request_submitted", detail)
        return commission_id


def issue_quote(
    conn,
    *,
    artisan_user_id,
    commission_id,
    unit_price_fils,
    expires_on,
    completion_date,
    today,
    capacity=None,
    lead_time_days=None,
):
    with _Txn(conn):
        maker = _user(conn, artisan_user_id)
        if maker is None or maker["role"] != "artisan":
            raise DecisionError("Only the maker can issue a quote.")
        case = _case(conn, commission_id)
        if case is None:
            raise DecisionError("Unknown request.")
        if case["maker_user_id"] != artisan_user_id:
            raise DecisionError("Only the maker of this craft can quote it.")
        if case["status"] not in OPEN_QUOTE_STATES:
            raise DecisionError("This request cannot be quoted in its current state.")
        _whole_number(unit_price_fils, "Price")
        new_capacity = case["capacity"]
        if capacity is not None:
            _whole_number(capacity, "Capacity", allow_zero=True)
            if capacity < case["committed_quantity"]:
                raise DecisionError(
                    "Capacity cannot drop below units already reserved."
                )
            new_capacity = capacity
        new_lead = case["lead_time_days"]
        if lead_time_days is not None:
            _whole_number(lead_time_days, "Lead time", allow_zero=True)
            new_lead = lead_time_days
        remaining = new_capacity - case["committed_quantity"]
        if case["quantity"] > remaining:
            raise DecisionError(
                "Not enough remaining capacity to quote this quantity."
            )
        expires = _as_date(expires_on)
        completion = _as_date(completion_date)
        if expires < today:
            raise DecisionError("Expiry must be today or later.")
        if completion < today + dt.timedelta(days=new_lead):
            raise DecisionError(
                "That completion date is not feasible for the lead time."
            )
        if capacity is not None:
            conn.execute(
                "UPDATE production_batches SET capacity = ? WHERE id = ?",
                (new_capacity, case["batch_id"]),
            )
        if lead_time_days is not None:
            conn.execute(
                "UPDATE production_batches SET lead_time_days = ? WHERE id = ?",
                (new_lead, case["batch_id"]),
            )
        version = conn.execute(
            """
            SELECT COALESCE(MAX(version), 0) + 1 AS version
            FROM quotation_versions WHERE commission_id = ?
            """,
            (commission_id,),
        ).fetchone()["version"]
        total = unit_price_fils * case["quantity"]
        spec = {
            "quantity": case["quantity"],
            "option": case["option_value"],
            "unit_price_fils": unit_price_fils,
            "completion_date": completion.isoformat(),
        }
        conn.execute(
            """
            INSERT INTO quotation_versions (
                commission_id, version, unit_price_fils, total_fils, delivery_date,
                expires_on, spec_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                commission_id,
                version,
                unit_price_fils,
                total,
                completion.isoformat(),
                expires.isoformat(),
                json.dumps(spec, sort_keys=True),
                _stamp(),
            ),
        )
        conn.execute(
            "UPDATE commissions SET status = 'quoted' WHERE id = ?",
            (commission_id,),
        )
        _event(
            conn,
            commission_id,
            artisan_user_id,
            "quote_issued",
            f"Version {version} at {format_aed(unit_price_fils)} per unit, "
            f"{format_aed(total)} total. Not revenue.",
        )
        return {
            "version": version,
            "unit_price_fils": unit_price_fils,
            "total_fils": total,
            "expires_on": expires.isoformat(),
            "delivery_date": completion.isoformat(),
        }


def accept_quote(conn, *, buyer_id, commission_id, version, today):
    with _Txn(conn):
        buyer = _user(conn, buyer_id)
        if buyer is None or buyer["role"] != "visitor":
            raise DecisionError("Only the buyer can accept a quote.")
        case = _case(conn, commission_id)
        if case is None:
            raise DecisionError("Unknown request.")
        if case["buyer_id"] != buyer_id:
            raise DecisionError("You can only accept your own quote.")
        if case["status"] != "quoted":
            raise DecisionError("Only the current open quote can be accepted.")
        current = conn.execute(
            """
            SELECT MAX(version) AS version
            FROM quotation_versions WHERE commission_id = ?
            """,
            (commission_id,),
        ).fetchone()["version"]
        if current is None or version != current:
            raise DecisionError("That quote version is not current.")
        quote = conn.execute(
            """
            SELECT expires_on FROM quotation_versions
            WHERE commission_id = ? AND version = ?
            """,
            (commission_id, version),
        ).fetchone()
        if today > _as_date(quote["expires_on"]):
            raise DecisionError("This quote has expired.")
        existing = conn.execute(
            "SELECT id FROM reservations WHERE commission_id = ?",
            (commission_id,),
        ).fetchone()
        if existing is not None:
            raise DecisionError("Capacity is already reserved for this request.")
        updated = conn.execute(
            """
            UPDATE production_batches
            SET committed_quantity = committed_quantity + ?
            WHERE id = ? AND committed_quantity + ? <= capacity
            """,
            (case["quantity"], case["batch_id"], case["quantity"]),
        )
        if updated.rowcount != 1:
            raise DecisionError("Not enough remaining capacity.")
        conn.execute(
            """
            INSERT INTO reservations (
                commission_id, batch_id, quote_version, quantity, status, created_at
            ) VALUES (?, ?, ?, ?, 'active', ?)
            """,
            (commission_id, case["batch_id"], version, case["quantity"], _stamp()),
        )
        conn.execute(
            "UPDATE commissions SET status = 'accepted' WHERE id = ?",
            (commission_id,),
        )
        _event(
            conn,
            commission_id,
            buyer_id,
            "quote_accepted",
            f"Version {version} reserved {units(case['quantity'])}. Simulated acceptance, not a payment.",
        )


def cancel_commission(conn, *, actor_id, commission_id):
    with _Txn(conn):
        case = _case(conn, commission_id)
        if case is None:
            raise DecisionError("Unknown request.")
        if actor_id not in (case["buyer_id"], case["maker_user_id"]):
            raise DecisionError("You cannot cancel this request.")
        if case["status"] == "cancelled":
            raise DecisionError("This request is already cancelled.")
        if case["status"] not in OPEN_QUOTE_STATES + ("accepted",):
            raise DecisionError("This request cannot be cancelled.")
        active = conn.execute(
            """
            SELECT * FROM reservations
            WHERE commission_id = ? AND status = 'active'
            """,
            (commission_id,),
        ).fetchone()
        if active is not None:
            released = conn.execute(
                """
                UPDATE production_batches
                SET committed_quantity = committed_quantity - ?
                WHERE id = ? AND committed_quantity >= ?
                """,
                (active["quantity"], active["batch_id"], active["quantity"]),
            )
            if released.rowcount != 1:
                raise DecisionError("Could not release capacity.")
            marked = conn.execute(
                """
                UPDATE reservations SET status = 'released'
                WHERE id = ? AND status = 'active'
                """,
                (active["id"],),
            )
            if marked.rowcount != 1:
                raise DecisionError("Could not release the reservation.")
        conn.execute(
            "UPDATE commissions SET status = 'cancelled' WHERE id = ?",
            (commission_id,),
        )
        _event(
            conn,
            commission_id,
            actor_id,
            "cancelled",
            "Cancelled. Eligible reserved units were released. Not an income adjustment.",
        )


def request_revision(conn, *, buyer_id, commission_id):
    with _Txn(conn):
        buyer = _user(conn, buyer_id)
        case = _case(conn, commission_id)
        if case is None:
            raise DecisionError("Unknown request.")
        if buyer is None or buyer["role"] != "visitor" or case["buyer_id"] != buyer_id:
            raise DecisionError("Only the buyer can ask for a revision.")
        if case["status"] != "quoted":
            raise DecisionError("There is no open quote to revise.")
        conn.execute(
            "UPDATE commissions SET status = 'revision_requested' WHERE id = ?",
            (commission_id,),
        )
        _event(
            conn,
            commission_id,
            buyer_id,
            "revision_requested",
            "Buyer asked for a new quote version. Capacity was not reserved.",
        )


def record_external_outcome(conn, *, actor_id, commission_id, payment, fulfillment):
    if payment != "none" or fulfillment != "none":
        raise DecisionError("This demo records payment and fulfillment only as none.")
    with _Txn(conn):
        case = _case(conn, commission_id)
        if case is None:
            raise DecisionError("Unknown request.")
        if actor_id not in (case["buyer_id"], case["maker_user_id"]):
            raise DecisionError("You cannot record this outcome.")
        updated = conn.execute(
            """
            UPDATE external_outcomes
            SET payment = ?, fulfillment = ?
            WHERE commission_id = ?
            """,
            ("none", "none", commission_id),
        )
        if updated.rowcount != 1:
            raise DecisionError("This request has no outcome row.")
        _event(
            conn,
            commission_id,
            actor_id,
            "outcome_recorded",
            "Payment recorded as none. Fulfillment recorded as none. Not income.",
        )


def evidence(conn, commission_id):
    row = conn.execute(
        """
        SELECT c.*, u.display_name AS buyer_name
        FROM commissions c
        JOIN users u ON u.id = c.buyer_id
        WHERE c.id = ?
        """,
        (commission_id,),
    ).fetchone()
    if row is None:
        raise DecisionError("Unknown request.")
    quotes = [
        dict(item)
        for item in conn.execute(
            """
            SELECT version, unit_price_fils, total_fils, delivery_date, expires_on
            FROM quotation_versions
            WHERE commission_id = ?
            ORDER BY version
            """,
            (commission_id,),
        ).fetchall()
    ]
    current = quotes[-1] if quotes else None
    outcome = conn.execute(
        """
        SELECT payment, fulfillment FROM external_outcomes
        WHERE commission_id = ?
        """,
        (commission_id,),
    ).fetchone()
    accepted = row["status"] == "accepted"
    return {
        "commission_id": row["id"],
        "synthetic": True,
        "income_claimed": False,
        "inquiry_quantity": row["quantity"],
        "option": row["option_value"],
        "status": row["status"],
        "origin": row["origin"],
        "buyer": row["buyer_name"],
        "parent_id": row["parent_id"],
        "due_date": row["due_date"],
        "product_name": conn.execute(
            "SELECT name FROM products WHERE id = ?", (row["product_id"],)
        ).fetchone()["name"],
        "quotes": quotes,
        "current_quote_version": None if current is None else current["version"],
        "current_quote_total_fils": None if current is None else current["total_fils"],
        "accepted": accepted,
        "acceptance_total_fils": current["total_fils"] if accepted and current else None,
        "payment": None if outcome is None else outcome["payment"],
        "fulfillment": None if outcome is None else outcome["fulfillment"],
    }


def _product(conn):
    return conn.execute(
        """
        SELECT p.*, b.lead_time_days, b.capacity, b.committed_quantity, b.id AS batch_id
        FROM products p
        JOIN production_batches b ON b.product_id = p.id
        ORDER BY p.id LIMIT 1
        """
    ).fetchone()


def _parties_ok(row):
    if g.user is None:
        return False
    return g.user["id"] in (row["buyer_id"], row["maker_user_id"])


def create_app(db_path=None):
    app = Flask(
        __name__,
        template_folder=str(ROOT / "templates"),
        static_folder=str(ROOT / "static"),
    )
    # ponytail: fixed demo session key. Ceiling: anyone who knows it can forge a cookie.
    # Replace it before any real account or personal record exists.
    app.secret_key = os.environ.get("SECRET_KEY") or "liwa-legacy-demo-not-for-real-records"
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    if os.environ.get("SESSION_COOKIE_SECURE") == "1":
        app.config["SESSION_COOKIE_SECURE"] = True
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
    path = Path(db_path) if db_path else Path(os.environ.get("DATABASE_PATH") or DEFAULT_DB)
    path.parent.mkdir(parents=True, exist_ok=True)
    setup = connect(path)
    try:
        init_db(setup)
        if os.environ.get("APP_MODE", "demo") != "pilot":
            seed_demo(setup, dt.date.today())
    finally:
        setup.close()
    app.config["DB_PATH"] = str(path)

    @app.before_request
    def open_request():
        g.db = connect(app.config["DB_PATH"])
        g.user = None
        user_id = session.get("user_id")
        if user_id is not None:
            g.user = g.db.execute(
                "SELECT * FROM users WHERE id = ? AND can_login = 1",
                (user_id,),
            ).fetchone()
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        if request.method == "POST" and request.form.get("csrf") != session.get("csrf"):
            abort(400)

    @app.teardown_request
    def close_request(_exc):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    @app.context_processor
    def inject():
        return {"csrf": session.get("csrf", ""), "current_user": getattr(g, "user", None)}

    app.jinja_env.filters["units"] = units
    app.jinja_env.filters["aed"] = format_aed
    app.jinja_env.filters["shown"] = shown_date
    app.jinja_env.filters["tidy"] = tidy_units
    app.jinja_env.filters["status_label"] = status_label

    @app.errorhandler(403)
    def forbidden(_exc):
        return render_template("denied.html"), 403

    @app.errorhandler(404)
    def missing(_exc):
        return render_template("denied.html", missing=True), 404

    @app.get("/favicon.ico")
    def favicon():
        return send_from_directory(app.static_folder, "favicon.svg", mimetype="image/svg+xml")

    def render_case(commission_id, error=None, code=200):
        row = _case(g.db, commission_id)
        if row is None:
            abort(404)
        if not _parties_ok(row):
            abort(403)
        report = evidence(g.db, commission_id)
        events = g.db.execute(
            """
            SELECT kind, detail, created_at FROM events
            WHERE commission_id = ? ORDER BY id
            """,
            (commission_id,),
        ).fetchall()
        today = dt.date.today()
        return (
            render_template(
                "commission.html",
                report=report,
                events=events,
                error=error,
                suggested_expiry=(today + dt.timedelta(days=7)).isoformat(),
                batch_capacity=row["capacity"],
                batch_lead=row["lead_time_days"],
                options=json.loads(row["approved_options"]),
                earliest=(today + dt.timedelta(days=row["lead_time_days"])).isoformat(),
                remaining=row["capacity"] - row["committed_quantity"],
            ),
            code,
        )

    @app.get("/")
    def home():
        if g.user is None:
            return redirect(url_for("login"))
        if g.user["role"] == "artisan":
            return redirect(url_for("dashboard"))
        return redirect(url_for("craft"))

    @app.route("/login", methods=("GET", "POST"))
    def login():
        error = None
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            user = g.db.execute(
                """
                SELECT * FROM users
                WHERE username = ? AND can_login = 1
                """,
                (username,),
            ).fetchone()
            if (
                user is None
                or username not in ("maker", "visitor")
                or not check_password(user["password"], password)
            ):
                error = "Those demo credentials are not valid."
            else:
                session.clear()
                session["user_id"] = user["id"]
                session["csrf"] = secrets.token_hex(16)
                target = "dashboard" if user["role"] == "artisan" else "craft"
                return redirect(url_for(target))
        status = 400 if error else 200
        return render_template("login.html", error=error), status

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.post("/switch")
    def switch_role():
        if g.user is None or g.user["username"] not in ("maker", "visitor"):
            abort(403)
        other = "visitor" if g.user["role"] == "artisan" else "maker"
        user = g.db.execute(
            "SELECT * FROM users WHERE username = ? AND can_login = 1",
            (other,),
        ).fetchone()
        if user is None or not check_password(user["password"], DEMO_PASSWORD):
            abort(403)
        nxt = _safe_next(request.form.get("next", ""))
        session.clear()
        session["user_id"] = user["id"]
        session["csrf"] = secrets.token_hex(16)
        return redirect(nxt)

    @app.get("/craft")
    def craft():
        product = _product(g.db)
        mine = []
        if g.user is not None and g.user["role"] == "visitor":
            mine = g.db.execute(
                """
                SELECT id, quantity, status, option_value
                FROM commissions WHERE buyer_id = ? ORDER BY id DESC
                """,
                (g.user["id"],),
            ).fetchall()
        return render_template(
            "craft.html",
            product=product,
            options=json.loads(product["approved_options"]),
            mine=mine,
            remaining=product["capacity"] - product["committed_quantity"],
        )

    @app.route("/request", methods=("GET", "POST"))
    def request_page():
        if g.user is None:
            return redirect(url_for("login"))
        if g.user["role"] != "visitor":
            abort(403)
        product = _product(g.db)
        options = json.loads(product["approved_options"])
        earliest = dt.date.today() + dt.timedelta(days=product["lead_time_days"])
        error = None
        note_value = ""
        quantity_value = ""
        selected_option = ""
        due_value = ""
        reading = None
        if request.method == "POST":
            intent = request.form.get("intent", "send")
            selected_option = request.form.get("option", "")
            due_value = request.form.get("due_date", "")
            note_value = request.form.get("visitor_note", "")
            quantity_value = request.form.get("quantity", "")
            try:
                quantity = int(quantity_value)
            except ValueError:
                quantity = None
            if intent == "interpret":
                from agents.tools import dispatch

                try:
                    reading = dispatch(
                        g.db,
                        "structure_commission_request",
                        g.user["id"],
                        {
                            "product_id": product["id"],
                            "text": request.form.get("free_text", ""),
                        },
                        dt.date.today(),
                    )
                except DecisionError as exc:
                    error = exc.message
                else:
                    extracted = reading["data"]["extracted"]
                    if extracted.get("quantity"):
                        quantity_value = str(extracted["quantity"])
                    if len(extracted.get("option_ids") or []) == 1:
                        selected_option = extracted["option_ids"][0]
                    if extracted.get("desired_date"):
                        due_value = extracted["desired_date"]
            elif intent == "draft":
                if type(quantity) is not int or quantity <= 0:
                    error = "Quantity must be a positive whole number."
                elif selected_option not in options:
                    error = "That option is not one the maker approved."
                else:
                    note_value = draft_text(
                        system=INQUIRY_SYSTEM,
                        facts=f"quantity={quantity}\noption={selected_option}",
                        fallback=inquiry_fallback(quantity, selected_option),
                        required_bits=(str(quantity), selected_option),
                        banned_phrases=BANNED_INQUIRY,
                    )
            else:
                try:
                    if quantity is None:
                        raise DecisionError("Quantity must be a positive whole number.")
                    commission_id = submit_request(
                        g.db,
                        buyer_id=g.user["id"],
                        product_id=product["id"],
                        quantity=quantity,
                        option=request.form.get("option", ""),
                        due_date=request.form.get("due_date", ""),
                        parent_id=None,
                        today=dt.date.today(),
                        note=note_value,
                    )
                except DecisionError as exc:
                    error = exc.message
                else:
                    from agents.orchestrator import on_commission_submitted

                    on_commission_submitted(
                        g.db, commission_id, g.user["id"], dt.date.today()
                    )
                    return redirect(url_for("commission", commission_id=commission_id))
        status = 400 if error else 200
        return (
            render_template(
                "request.html",
                product=product,
                options=options,
                earliest=earliest.isoformat(),
                error=error,
                remaining=product["capacity"] - product["committed_quantity"],
                note=note_value,
                quantity=quantity_value,
                selected_option=selected_option,
                due_date=due_value,
                reading=reading,
            ),
            status,
        )

    @app.get("/commissions/<int:commission_id>")
    def commission(commission_id):
        if g.user is None:
            return redirect(url_for("login"))
        return render_case(commission_id)

    @app.post("/commissions/<int:commission_id>/quote")
    def quote(commission_id):
        if g.user is None or g.user["role"] != "artisan":
            abort(403)
        # ponytail: the form takes whole dirhams and stores fils as aed * 100.
        # Ceiling: no fractional dirham. A fils field would lift it.
        # Capacity and lead time stay off the form. A posted value still applies.
        try:
            price = int(request.form["unit_price_aed"])
            if price <= 0:
                raise ValueError
        except (KeyError, ValueError):
            return render_case(commission_id, "Enter a whole dirham price.", 400)

        def blank_int(name):
            raw = request.form.get(name, "")
            if raw == "":
                return None
            return int(raw)

        try:
            capacity = blank_int("capacity")
            lead = blank_int("lead_time_days")
        except ValueError:
            return render_case(
                commission_id,
                "Capacity and lead time must be whole numbers.",
                400,
            )
        try:
            issue_quote(
                g.db,
                artisan_user_id=g.user["id"],
                commission_id=commission_id,
                unit_price_fils=price * 100,
                expires_on=request.form.get("expires_on", ""),
                completion_date=request.form.get("completion_date", ""),
                today=dt.date.today(),
                capacity=capacity,
                lead_time_days=lead,
            )
        except DecisionError as exc:
            return render_case(commission_id, exc.message, 400)
        return redirect(url_for("commission", commission_id=commission_id))

    @app.post("/commissions/<int:commission_id>/accept")
    def accept(commission_id):
        if g.user is None or g.user["role"] != "visitor":
            abort(403)
        try:
            version = int(request.form["version"])
        except (KeyError, ValueError):
            return render_case(commission_id, "Missing quote version.", 400)
        try:
            accept_quote(
                g.db,
                buyer_id=g.user["id"],
                commission_id=commission_id,
                version=version,
                today=dt.date.today(),
            )
        except DecisionError as exc:
            return render_case(commission_id, exc.message, 400)
        return redirect(url_for("commission", commission_id=commission_id))

    @app.post("/commissions/<int:commission_id>/cancel")
    def cancel(commission_id):
        if g.user is None:
            abort(403)
        try:
            cancel_commission(
                g.db, actor_id=g.user["id"], commission_id=commission_id
            )
        except DecisionError as exc:
            return render_case(commission_id, exc.message, 400)
        return redirect(url_for("commission", commission_id=commission_id))

    @app.post("/commissions/<int:commission_id>/outcome")
    def outcome(commission_id):
        if g.user is None:
            abort(403)
        try:
            record_external_outcome(
                g.db,
                actor_id=g.user["id"],
                commission_id=commission_id,
                payment=request.form.get("payment", ""),
                fulfillment=request.form.get("fulfillment", ""),
            )
        except DecisionError as exc:
            return render_case(commission_id, exc.message, 400)
        return redirect(url_for("commission", commission_id=commission_id))

    @app.post("/commissions/<int:commission_id>/revision")
    def revision(commission_id):
        if g.user is None or g.user["role"] != "visitor":
            abort(403)
        try:
            request_revision(
                g.db, buyer_id=g.user["id"], commission_id=commission_id
            )
        except DecisionError as exc:
            return render_case(commission_id, exc.message, 400)
        return redirect(url_for("commission", commission_id=commission_id))

    @app.post("/commissions/<int:commission_id>/repeat")
    def repeat(commission_id):
        if g.user is None or g.user["role"] != "visitor":
            abort(403)
        product = _product(g.db)
        try:
            quantity = int(request.form.get("quantity", ""))
        except ValueError:
            quantity = None
        try:
            if quantity is None:
                raise DecisionError("Quantity must be a positive whole number.")
            new_id = submit_request(
                g.db,
                buyer_id=g.user["id"],
                product_id=product["id"],
                quantity=quantity,
                option=request.form.get("option", ""),
                due_date=request.form.get("due_date", ""),
                parent_id=commission_id,
                today=dt.date.today(),
            )
        except DecisionError as exc:
            return render_case(commission_id, exc.message, 400)
        from agents.orchestrator import on_commission_submitted

        on_commission_submitted(g.db, new_id, g.user["id"], dt.date.today())
        return redirect(url_for("commission", commission_id=new_id))

    @app.get("/dashboard")
    def dashboard():
        if g.user is None or g.user["role"] != "artisan":
            abort(403)
        return render_dashboard()

    def render_dashboard(error=None):
        ids = g.db.execute(
            """
            SELECT c.id FROM commissions c
            JOIN products p ON p.id = c.product_id
            JOIN artisans a ON a.id = p.artisan_id
            WHERE a.user_id = ?
            ORDER BY c.id
            """,
            (g.user["id"],),
        ).fetchall()
        reports = [evidence(g.db, row["id"]) for row in ids]
        batch = g.db.execute(
            """
            SELECT b.* FROM production_batches b
            JOIN products p ON p.id = b.product_id
            JOIN artisans a ON a.id = p.artisan_id
            WHERE a.user_id = ?
            """,
            (g.user["id"],),
        ).fetchone()
        consent = g.db.execute(
            "SELECT note FROM consent_records ORDER BY id LIMIT 1"
        ).fetchone()
        from agents.orchestrator import pending_reviews, recent_runs

        status = 400 if error else 200
        return (
            render_template(
                "dashboard.html",
                reports=reports,
                batch=batch,
                remaining=batch["capacity"] - batch["committed_quantity"],
                consent_note=consent["note"] if consent else "",
                reviews=pending_reviews(g.db, g.user["id"]),
                runs=recent_runs(g.db, g.user["id"]),
                suggested_expiry=(dt.date.today() + dt.timedelta(days=7)).isoformat(),
                error=error,
            ),
            status,
        )

    @app.post("/reviews/<int:task_id>/approve")
    def approve_task(task_id):
        if g.user is None or g.user["role"] != "artisan":
            abort(403)
        try:
            price = int(request.form["unit_price_aed"])
            if price <= 0:
                raise ValueError
        except (KeyError, ValueError):
            return render_dashboard("Enter a whole dirham price.")
        from agents.orchestrator import approve_review

        try:
            approve_review(
                g.db,
                actor_id=g.user["id"],
                task_id=task_id,
                payload_hash=request.form.get("payload_hash", ""),
                unit_price_fils=price * 100,
                expires_on=request.form.get("expires_on", ""),
                completion_date=request.form.get("completion_date", ""),
                today=dt.date.today(),
            )
        except DecisionError as exc:
            return render_dashboard(exc.message)
        return redirect(url_for("dashboard"))

    return app


def serve_kwargs():
    return {
        "host": "127.0.0.1",
        "port": int(os.environ.get("PORT", "5000")),
        "debug": False,
        "use_reloader": False,
    }


if __name__ == "__main__":
    create_app().run(**serve_kwargs())
