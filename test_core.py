"""Decision tests for the synthetic Liwa Legacy commission core.

The numbers are the Check-in 2 worked example: batch of 8, 2 already
reserved, a request for 3, quote V1 at 15000 fils per unit (45000 total),
one reservation, and a later request for 4 that must stay unaccepted.
"""

import datetime as dt
import re
import sqlite3
import threading
from pathlib import Path

import pytest

from app import (
    DecisionError,
    accept_quote,
    cancel_commission,
    connect,
    create_app,
    evidence,
    format_aed,
    init_db,
    inquiry_fallback,
    issue_quote,
    record_external_outcome,
    remaining_capacity,
    request_revision,
    seed_demo,
    serve_kwargs,
    shown_date,
    submit_request,
    tidy_units,
    units,
)

TODAY = dt.date(2026, 12, 10)
LEAD_DAYS = 14


@pytest.fixture
def db(tmp_path):
    conn = connect(tmp_path / "synthetic.sqlite")
    init_db(conn)
    ids = seed_demo(conn, TODAY)
    try:
        yield conn, ids, TODAY
    finally:
        conn.close()


def _due(today, offset):
    return today + dt.timedelta(days=offset)


def _request(conn, ids, today, quantity=3, option="indigo", offset=20, parent_id=None):
    return submit_request(
        conn,
        buyer_id=ids["visitor_id"],
        product_id=ids["product_id"],
        quantity=quantity,
        option=option,
        due_date=_due(today, offset),
        parent_id=parent_id,
        today=today,
    )


def _quote(conn, ids, today, commission_id, unit_price_fils=15000, **extra):
    return issue_quote(
        conn,
        artisan_user_id=ids["maker_id"],
        commission_id=commission_id,
        unit_price_fils=unit_price_fils,
        expires_on=extra.pop("expires_on", _due(today, 7)),
        completion_date=extra.pop("completion_date", _due(today, 20)),
        today=today,
        **extra,
    )


def _active_reserved(conn):
    row = conn.execute(
        "SELECT COALESCE(SUM(quantity), 0) AS qty FROM reservations WHERE status = 'active'"
    ).fetchone()
    return row["qty"]


def _status(conn, commission_id):
    return conn.execute(
        "SELECT status FROM commissions WHERE id = ?", (commission_id,)
    ).fetchone()["status"]


def _commission_count(conn):
    return conn.execute("SELECT COUNT(*) AS n FROM commissions").fetchone()["n"]


def test_opening_batch_is_eight_with_two_already_reserved(db):
    # Break: the demo opens fully free, or the prior hold is only a label.
    conn, ids, _today = db
    batch = conn.execute(
        "SELECT capacity, committed_quantity FROM production_batches WHERE id = ?",
        (ids["batch_id"],),
    ).fetchone()
    name = conn.execute(
        "SELECT name FROM products WHERE id = ?", (ids["product_id"],)
    ).fetchone()["name"]
    assert name == "Customizable woven pouch"
    assert batch["capacity"] == 8
    assert batch["committed_quantity"] == 2
    assert remaining_capacity(conn, ids["batch_id"]) == 6
    assert _active_reserved(conn) == 2


@pytest.mark.parametrize(
    "quantity,option,offset",
    [
        (0, "indigo", 20),
        (-2, "indigo", 20),
        (True, "indigo", 20),
        (3.5, "indigo", 20),
        (3, "gold", 20),
        (3, "Indigo", 20),
        (3, "indigo", 13),
        (3, "indigo'); DROP TABLE commissions;--", 20),
    ],
)
def test_invalid_custom_request_is_refused(db, quantity, option, offset):
    # Break: bad quantity, an unapproved option, or a too-soon date is stored.
    conn, ids, today = db
    with pytest.raises(DecisionError):
        _request(conn, ids, today, quantity=quantity, option=option, offset=offset)
    assert _commission_count(conn) == 1
    assert remaining_capacity(conn, ids["batch_id"]) == 6
    assert _active_reserved(conn) == 2


def test_due_date_on_the_lead_time_boundary_is_feasible(db):
    # Break: a date the maker can still meet is rejected, or it reserves stock.
    conn, ids, today = db
    commission_id = _request(conn, ids, today, offset=LEAD_DAYS)
    assert _status(conn, commission_id) == "inquiry"
    assert remaining_capacity(conn, ids["batch_id"]) == 6


def test_artisan_cannot_file_a_visitor_request(db):
    # Break: the maker role can insert a buyer request.
    conn, ids, today = db
    with pytest.raises(DecisionError):
        submit_request(
            conn,
            buyer_id=ids["maker_id"],
            product_id=ids["product_id"],
            quantity=3,
            option="indigo",
            due_date=_due(today, 20),
            parent_id=None,
            today=today,
        )
    assert _commission_count(conn) == 1


def test_worked_example_reserves_once_and_repeat_stays_open(db):
    # Break: acceptance books twice, or a later request for 4 is auto-accepted.
    conn, ids, today = db
    assert remaining_capacity(conn, ids["batch_id"]) == 6

    commission_id = _request(conn, ids, today, quantity=3, option="indigo", offset=20)
    assert _status(conn, commission_id) == "inquiry"
    assert remaining_capacity(conn, ids["batch_id"]) == 6

    quote = _quote(
        conn,
        ids,
        today,
        commission_id,
        unit_price_fils=15000,
        capacity=8,
        lead_time_days=LEAD_DAYS,
    )
    assert quote["version"] == 1
    assert quote["unit_price_fils"] == 15000
    assert quote["total_fils"] == 45000
    stored = conn.execute(
        """
        SELECT version, unit_price_fils, total_fils
        FROM quotation_versions WHERE commission_id = ?
        """,
        (commission_id,),
    ).fetchone()
    assert stored["version"] == 1
    assert stored["unit_price_fils"] == 15000
    assert stored["total_fils"] == 45000
    assert _status(conn, commission_id) == "quoted"
    assert remaining_capacity(conn, ids["batch_id"]) == 6

    accept_quote(
        conn,
        buyer_id=ids["visitor_id"],
        commission_id=commission_id,
        version=1,
        today=today,
    )
    assert _status(conn, commission_id) == "accepted"
    assert remaining_capacity(conn, ids["batch_id"]) == 3
    batch = conn.execute(
        "SELECT capacity, committed_quantity FROM production_batches WHERE id = ?",
        (ids["batch_id"],),
    ).fetchone()
    assert batch["capacity"] == 8
    assert batch["committed_quantity"] == 5
    assert _active_reserved(conn) == 5

    with pytest.raises(DecisionError):
        accept_quote(
            conn,
            buyer_id=ids["visitor_id"],
            commission_id=commission_id,
            version=1,
            today=today,
        )
    assert remaining_capacity(conn, ids["batch_id"]) == 3
    assert _active_reserved(conn) == 5

    repeat_id = _request(
        conn,
        ids,
        today,
        quantity=4,
        option="madder",
        offset=30,
        parent_id=commission_id,
    )
    assert repeat_id != commission_id
    parent = conn.execute(
        "SELECT parent_id, status FROM commissions WHERE id = ?", (repeat_id,)
    ).fetchone()
    assert parent["parent_id"] == commission_id
    assert parent["status"] == "inquiry"
    assert (
        conn.execute(
            "SELECT COUNT(*) AS n FROM reservations WHERE commission_id = ?",
            (repeat_id,),
        ).fetchone()["n"]
        == 0
    )
    assert remaining_capacity(conn, ids["batch_id"]) == 3

    with pytest.raises(DecisionError):
        _quote(conn, ids, today, repeat_id, unit_price_fils=15000, capacity=8)
    assert _status(conn, repeat_id) == "inquiry"
    assert remaining_capacity(conn, ids["batch_id"]) == 3
    assert _active_reserved(conn) == 5

    booked = evidence(conn, commission_id)
    assert booked["synthetic"] is True
    assert booked["income_claimed"] is False
    assert booked["inquiry_quantity"] == 3
    assert booked["current_quote_version"] == 1
    assert booked["quotes"][0]["unit_price_fils"] == 15000
    assert booked["current_quote_total_fils"] == 45000
    assert booked["accepted"] is True
    assert booked["acceptance_total_fils"] == 45000
    assert booked["payment"] is None
    assert booked["fulfillment"] is None

    fresh = evidence(conn, repeat_id)
    assert fresh["inquiry_quantity"] == 4
    assert fresh["accepted"] is False
    assert fresh["acceptance_total_fils"] is None
    assert fresh["current_quote_total_fils"] is None
    assert fresh["payment"] is None
    assert fresh["fulfillment"] is None
    assert fresh["income_claimed"] is False
    assert fresh["parent_id"] == commission_id


def test_second_version_does_not_rewrite_or_accept_the_first(db):
    # Break: a new price overwrites V1, or the buyer can accept the stale version.
    conn, ids, today = db
    commission_id = _request(conn, ids, today)
    _quote(conn, ids, today, commission_id, unit_price_fils=15000)
    _quote(conn, ids, today, commission_id, unit_price_fils=18000)
    v1 = conn.execute(
        """
        SELECT unit_price_fils, total_fils FROM quotation_versions
        WHERE commission_id = ? AND version = 1
        """,
        (commission_id,),
    ).fetchone()
    v2 = conn.execute(
        """
        SELECT unit_price_fils, total_fils FROM quotation_versions
        WHERE commission_id = ? AND version = 2
        """,
        (commission_id,),
    ).fetchone()
    assert v1["unit_price_fils"] == 15000
    assert v1["total_fils"] == 45000
    assert v2["unit_price_fils"] == 18000
    assert v2["total_fils"] == 54000
    with pytest.raises(DecisionError):
        accept_quote(
            conn,
            buyer_id=ids["visitor_id"],
            commission_id=commission_id,
            version=1,
            today=today,
        )
    assert remaining_capacity(conn, ids["batch_id"]) == 6
    accept_quote(
        conn,
        buyer_id=ids["visitor_id"],
        commission_id=commission_id,
        version=2,
        today=today,
    )
    assert remaining_capacity(conn, ids["batch_id"]) == 3
    assert evidence(conn, commission_id)["current_quote_version"] == 2
    assert evidence(conn, commission_id)["acceptance_total_fils"] == 54000


def test_expired_quote_does_not_reserve(db):
    # Break: a quote is still acceptable the day after it expires.
    conn, ids, today = db
    commission_id = _request(conn, ids, today)
    _quote(conn, ids, today, commission_id, expires_on=today)
    with pytest.raises(DecisionError):
        accept_quote(
            conn,
            buyer_id=ids["visitor_id"],
            commission_id=commission_id,
            version=1,
            today=today + dt.timedelta(days=1),
        )
    assert _status(conn, commission_id) == "quoted"
    assert remaining_capacity(conn, ids["batch_id"]) == 6


def test_other_visitor_cannot_accept(db):
    # Break: any logged-in visitor can reserve someone else's quote.
    conn, ids, today = db
    commission_id = _request(conn, ids, today)
    _quote(conn, ids, today, commission_id)
    other_id = conn.execute(
        """
        INSERT INTO users (username, password, role, display_name, can_login)
        VALUES ('other', 'demo', 'visitor', 'Other visitor', 1)
        """
    ).lastrowid
    with pytest.raises(DecisionError):
        accept_quote(
            conn,
            buyer_id=other_id,
            commission_id=commission_id,
            version=1,
            today=today,
        )
    assert remaining_capacity(conn, ids["batch_id"]) == 6
    assert _status(conn, commission_id) == "quoted"


def test_visitor_cannot_issue_a_quote(db):
    # Break: the buyer can price their own request.
    conn, ids, today = db
    commission_id = _request(conn, ids, today)
    with pytest.raises(DecisionError):
        issue_quote(
            conn,
            artisan_user_id=ids["visitor_id"],
            commission_id=commission_id,
            unit_price_fils=15000,
            expires_on=_due(today, 7),
            completion_date=_due(today, 20),
            today=today,
        )
    assert (
        conn.execute(
            "SELECT COUNT(*) AS n FROM quotation_versions WHERE commission_id = ?",
            (commission_id,),
        ).fetchone()["n"]
        == 0
    )
    assert _status(conn, commission_id) == "inquiry"


def test_quote_over_remaining_capacity_is_refused(db):
    # Break: a quote is issued, or stock is reserved, for more than what remains.
    conn, ids, today = db
    commission_id = _request(conn, ids, today, quantity=7)
    assert _status(conn, commission_id) == "inquiry"
    with pytest.raises(DecisionError):
        _quote(conn, ids, today, commission_id)
    assert _status(conn, commission_id) == "inquiry"
    assert remaining_capacity(conn, ids["batch_id"]) == 6
    assert (
        conn.execute(
            "SELECT COUNT(*) AS n FROM quotation_versions WHERE commission_id = ?",
            (commission_id,),
        ).fetchone()["n"]
        == 0
    )


def test_maker_cannot_set_capacity_below_what_is_reserved(db):
    # Break: capacity drops under the opening hold of 2 and the change sticks.
    conn, ids, today = db
    commission_id = _request(conn, ids, today)
    with pytest.raises(DecisionError):
        _quote(conn, ids, today, commission_id, capacity=1)
    batch = conn.execute(
        "SELECT capacity, committed_quantity FROM production_batches WHERE id = ?",
        (ids["batch_id"],),
    ).fetchone()
    assert batch["capacity"] == 8
    assert batch["committed_quantity"] == 2
    assert _status(conn, commission_id) == "inquiry"


def test_longer_lead_time_rejects_completion_and_rolls_back(db):
    # Break: an infeasible completion is saved, or lead time changes anyway.
    conn, ids, today = db
    commission_id = _request(conn, ids, today, offset=30)
    with pytest.raises(DecisionError):
        _quote(
            conn,
            ids,
            today,
            commission_id,
            lead_time_days=25,
            completion_date=_due(today, 20),
        )
    lead = conn.execute(
        "SELECT lead_time_days FROM production_batches WHERE id = ?",
        (ids["batch_id"],),
    ).fetchone()["lead_time_days"]
    assert lead == LEAD_DAYS
    assert _status(conn, commission_id) == "inquiry"


def test_acceptance_rechecks_capacity_after_the_batch_shrinks(db):
    # Break: an earlier quote reserves units that no longer remain.
    conn, ids, today = db
    large_id = _request(conn, ids, today, quantity=3)
    _quote(conn, ids, today, large_id)
    small_id = _request(conn, ids, today, quantity=1, option="undyed", offset=21)
    _quote(conn, ids, today, small_id, capacity=4)
    with pytest.raises(DecisionError):
        accept_quote(
            conn,
            buyer_id=ids["visitor_id"],
            commission_id=large_id,
            version=1,
            today=today,
        )
    assert _status(conn, large_id) == "quoted"
    assert remaining_capacity(conn, ids["batch_id"]) == 2
    assert (
        conn.execute(
            "SELECT COUNT(*) AS n FROM reservations WHERE commission_id = ?",
            (large_id,),
        ).fetchone()["n"]
        == 0
    )


def test_cancel_after_acceptance_releases_once(db):
    # Break: cancel leaves the units held, or a second cancel frees them again.
    conn, ids, today = db
    commission_id = _request(conn, ids, today)
    _quote(conn, ids, today, commission_id)
    accept_quote(
        conn,
        buyer_id=ids["visitor_id"],
        commission_id=commission_id,
        version=1,
        today=today,
    )
    assert remaining_capacity(conn, ids["batch_id"]) == 3
    cancel_commission(conn, actor_id=ids["visitor_id"], commission_id=commission_id)
    assert _status(conn, commission_id) == "cancelled"
    assert remaining_capacity(conn, ids["batch_id"]) == 6
    assert _active_reserved(conn) == 2
    with pytest.raises(DecisionError):
        cancel_commission(conn, actor_id=ids["visitor_id"], commission_id=commission_id)
    assert remaining_capacity(conn, ids["batch_id"]) == 6
    assert _active_reserved(conn) == 2


def test_declining_an_unaccepted_quote_does_not_change_capacity(db):
    # Break: declining a proposal releases the opening hold or still allows accept.
    conn, ids, today = db
    commission_id = _request(conn, ids, today)
    _quote(conn, ids, today, commission_id)
    cancel_commission(conn, actor_id=ids["maker_id"], commission_id=commission_id)
    assert _status(conn, commission_id) == "cancelled"
    assert remaining_capacity(conn, ids["batch_id"]) == 6
    with pytest.raises(DecisionError):
        accept_quote(
            conn,
            buyer_id=ids["visitor_id"],
            commission_id=commission_id,
            version=1,
            today=today,
        )
    assert remaining_capacity(conn, ids["batch_id"]) == 6


def test_revision_does_not_accept_or_reserve(db):
    # Break: asking for a revision accepts the quote or holds capacity.
    conn, ids, today = db
    commission_id = _request(conn, ids, today)
    _quote(conn, ids, today, commission_id, unit_price_fils=15000)
    request_revision(conn, buyer_id=ids["visitor_id"], commission_id=commission_id)
    assert _status(conn, commission_id) == "revision_requested"
    assert remaining_capacity(conn, ids["batch_id"]) == 6
    _quote(conn, ids, today, commission_id, unit_price_fils=16000)
    v1 = conn.execute(
        """
        SELECT unit_price_fils, total_fils FROM quotation_versions
        WHERE commission_id = ? AND version = 1
        """,
        (commission_id,),
    ).fetchone()
    assert v1["unit_price_fils"] == 15000
    assert v1["total_fils"] == 45000
    assert _status(conn, commission_id) == "quoted"
    assert remaining_capacity(conn, ids["batch_id"]) == 6
    assert evidence(conn, commission_id)["accepted"] is False
    assert evidence(conn, commission_id)["payment"] is None
    assert evidence(conn, commission_id)["fulfillment"] is None


def _csrf(html):
    match = re.search(br'name="csrf" value="([^"]+)"', html)
    assert match, "csrf token missing"
    return match.group(1).decode()


def _login(client, username):
    page = client.get("/login")
    assert page.status_code == 200
    return client.post(
        "/login",
        data={"csrf": _csrf(page.data), "username": username, "password": "demo"},
        follow_redirects=False,
    )


def test_http_invalid_request_stays_unbooked(tmp_path):
    # Break: the form route stores an infeasible request and answers success.
    app = create_app(tmp_path / "http.sqlite")
    client = app.test_client()
    login_page = client.get("/login")
    assert b"maker" in login_page.data
    assert b"visitor" in login_page.data
    assert b"demo" in login_page.data
    assert b"Synthetic" in login_page.data
    _login(client, "visitor")
    form = client.get("/request")
    too_soon = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    refused = client.post(
        "/request",
        data={
            "csrf": _csrf(form.data),
            "quantity": "3",
            "option": "indigo",
            "due_date": too_soon,
        },
    )
    assert refused.status_code == 400
    assert b'role="alert"' in refused.data
    zero = client.post(
        "/request",
        data={
            "csrf": _csrf(refused.data),
            "quantity": "0",
            "option": "indigo",
            "due_date": (dt.date.today() + dt.timedelta(days=21)).isoformat(),
        },
    )
    assert zero.status_code == 400
    conn = connect(tmp_path / "http.sqlite")
    try:
        assert conn.execute("SELECT COUNT(*) AS n FROM commissions").fetchone()["n"] == 1
        assert remaining_capacity(conn, 1) == 6
    finally:
        conn.close()


def test_http_request_quote_accept_and_repeat(tmp_path):
    # Break: the screens skip a check the decision functions enforce.
    app = create_app(tmp_path / "http.sqlite")
    client = app.test_client()
    _login(client, "visitor")
    form = client.get("/request")
    assert b"woven pouch" in form.data.lower() or b"Woven pouch" in client.get("/craft").data
    due = (dt.date.today() + dt.timedelta(days=21)).isoformat()
    created = client.post(
        "/request",
        data={
            "csrf": _csrf(form.data),
            "quantity": "3",
            "option": "indigo",
            "due_date": due,
        },
        follow_redirects=False,
    )
    assert created.status_code == 302
    location = created.headers["Location"]
    denied = client.post(
        location + "/quote",
        data={
            "csrf": _csrf(client.get(location).data),
            "capacity": "8",
            "lead_time_days": "14",
            "unit_price_aed": "150",
            "expires_on": (dt.date.today() + dt.timedelta(days=7)).isoformat(),
            "completion_date": due,
        },
    )
    assert denied.status_code == 403

    client.post("/logout", data={"csrf": _csrf(client.get(location).data)})
    _login(client, "maker")
    review = client.get(location)
    assert review.status_code == 200
    quoted = client.post(
        location + "/quote",
        data={
            "csrf": _csrf(review.data),
            "capacity": "8",
            "lead_time_days": "14",
            "unit_price_aed": "150",
            "expires_on": (dt.date.today() + dt.timedelta(days=7)).isoformat(),
            "completion_date": due,
        },
        follow_redirects=True,
    )
    assert quoted.status_code == 200
    assert b"AED 450" in quoted.data
    maker_accept = client.post(
        location + "/accept",
        data={"csrf": _csrf(quoted.data), "version": "1"},
    )
    assert maker_accept.status_code == 403

    client.post("/logout", data={"csrf": _csrf(client.get("/dashboard").data)})
    _login(client, "visitor")
    buyer = client.get(location)
    accepted = client.post(
        location + "/accept",
        data={"csrf": _csrf(buyer.data), "version": "1"},
        follow_redirects=True,
    )
    assert accepted.status_code == 200
    again = client.post(
        location + "/accept",
        data={"csrf": _csrf(accepted.data), "version": "1"},
    )
    assert again.status_code == 400

    repeat_due = (dt.date.today() + dt.timedelta(days=30)).isoformat()
    repeated = client.post(
        location + "/repeat",
        data={
            "csrf": _csrf(again.data),
            "quantity": "4",
            "option": "madder",
            "due_date": repeat_due,
        },
        follow_redirects=False,
    )
    assert repeated.status_code == 302
    repeat_location = repeated.headers["Location"]
    assert repeat_location != location
    repeat_page = client.get(repeat_location)
    assert b"inquiry" in repeat_page.data.lower()

    client.post("/logout", data={"csrf": _csrf(repeat_page.data)})
    _login(client, "maker")
    blocked = client.post(
        repeat_location + "/quote",
        data={
            "csrf": _csrf(client.get(repeat_location).data),
            "capacity": "8",
            "lead_time_days": "14",
            "unit_price_aed": "150",
            "expires_on": (dt.date.today() + dt.timedelta(days=7)).isoformat(),
            "completion_date": repeat_due,
        },
    )
    assert blocked.status_code == 400

    dashboard = client.get("/dashboard")
    assert dashboard.status_code == 200
    body = dashboard.data.decode()
    assert "Synthetic" in body
    assert "AED 450" in body
    assert "Inquiry" in body
    assert "Quote" in body
    assert "Acceptance" in body
    assert "Payment" in body
    assert "Fulfillment" in body
    assert "none" in body.lower()
    assert "No income is claimed" in body

    conn = connect(tmp_path / "http.sqlite")
    try:
        assert remaining_capacity(conn, 1) == 3
        rows = conn.execute(
            "SELECT quantity, status FROM commissions ORDER BY id"
        ).fetchall()
        assert [(row["quantity"], row["status"]) for row in rows] == [
            (2, "accepted"),
            (3, "accepted"),
            (4, "inquiry"),
        ]
        payment = conn.execute(
            "SELECT payment, fulfillment FROM external_outcomes WHERE commission_id = 2"
        ).fetchone()
        assert payment["payment"] is None
        assert payment["fulfillment"] is None
    finally:
        conn.close()


def test_concurrent_accepts_cannot_oversell(tmp_path):
    # Break: two overlapping accepts both reserve, or the loser crashes the lock.
    path = tmp_path / "race.sqlite"
    conn = connect(path)
    init_db(conn)
    ids = seed_demo(conn, TODAY)
    first = _request(conn, ids, TODAY, quantity=4, option="indigo", offset=20)
    second = _request(conn, ids, TODAY, quantity=4, option="undyed", offset=21)
    _quote(conn, ids, TODAY, first)
    _quote(conn, ids, TODAY, second)
    conn.close()
    barrier = threading.Barrier(2)
    results = []

    def accept(commission_id):
        worker = connect(path)
        try:
            barrier.wait(timeout=5)
            accept_quote(
                worker,
                buyer_id=ids["visitor_id"],
                commission_id=commission_id,
                version=1,
                today=TODAY,
            )
            results.append("ok")
        except DecisionError:
            results.append("no")
        finally:
            worker.close()

    threads = [
        threading.Thread(target=accept, args=(first,)),
        threading.Thread(target=accept, args=(second,)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert not any(thread.is_alive() for thread in threads)
    assert sorted(results) == ["no", "ok"]
    check = connect(path)
    try:
        assert remaining_capacity(check, ids["batch_id"]) == 2
        assert check.execute(
            "SELECT committed_quantity FROM production_batches WHERE id = ?",
            (ids["batch_id"],),
        ).fetchone()["committed_quantity"] == 6
    finally:
        check.close()


def test_outcome_record_stores_none_and_refuses_a_payment(db):
    conn, ids, _today = db
    with pytest.raises(DecisionError, match="cannot record"):
        record_external_outcome(
            conn,
            actor_id=ids["visitor_id"],
            commission_id=ids["prior_commission_id"],
            payment="none",
            fulfillment="none",
        )
    record_external_outcome(
        conn,
        actor_id=ids["maker_id"],
        commission_id=ids["prior_commission_id"],
        payment="none",
        fulfillment="none",
    )
    recorded = evidence(conn, ids["prior_commission_id"])
    assert recorded["payment"] == "none"
    assert recorded["fulfillment"] == "none"
    with pytest.raises(DecisionError, match="only as none"):
        record_external_outcome(
            conn,
            actor_id=ids["maker_id"],
            commission_id=ids["prior_commission_id"],
            payment="paid",
            fulfillment="none",
        )
    assert evidence(conn, ids["prior_commission_id"])["payment"] == "none"


def test_serve_kwargs_reads_port_and_keeps_the_debugger_off(monkeypatch):
    monkeypatch.delenv("PORT", raising=False)
    assert serve_kwargs()["debug"] is False
    assert serve_kwargs()["use_reloader"] is False
    assert serve_kwargs()["host"] == "127.0.0.1"
    assert serve_kwargs()["port"] == 5000
    monkeypatch.setenv("PORT", "5010")
    assert serve_kwargs()["port"] == 5010


def test_visitor_inquiry_page_tells_them_to_switch_to_the_maker(tmp_path):
    app = create_app(tmp_path / "http.sqlite")
    client = app.test_client()
    _login(client, "visitor")
    due = (dt.date.today() + dt.timedelta(days=14)).isoformat()
    form = client.get("/request")
    sent = client.post(
        "/request",
        data={
            "csrf": _csrf(form.data),
            "quantity": "3",
            "option": "madder",
            "due_date": due,
        },
        follow_redirects=True,
    )
    body = sent.data.decode()
    assert "Continue as maker" in body
    assert "Nothing is reserved" in body
    assert "The maker types the price" in body


def test_repeat_form_uses_approved_dyes_and_a_minimum_date(tmp_path):
    app = create_app(tmp_path / "http.sqlite")
    client = app.test_client()
    _login(client, "visitor")
    due = (dt.date.today() + dt.timedelta(days=21)).isoformat()
    form = client.get("/request")
    created = client.post(
        "/request",
        data={
            "csrf": _csrf(form.data),
            "quantity": "3",
            "option": "indigo",
            "due_date": due,
        },
        follow_redirects=False,
    )
    location = created.headers["Location"]
    client.post("/logout", data={"csrf": _csrf(client.get(location).data)})
    _login(client, "maker")
    review = client.get(location)
    client.post(
        location + "/quote",
        data={
            "csrf": _csrf(review.data),
            "capacity": "8",
            "lead_time_days": "14",
            "unit_price_aed": "150",
            "expires_on": (dt.date.today() + dt.timedelta(days=7)).isoformat(),
            "completion_date": due,
        },
        follow_redirects=True,
    )
    client.post("/logout", data={"csrf": _csrf(client.get("/dashboard").data)})
    _login(client, "visitor")
    buyer = client.get(location)
    accepted = client.post(
        location + "/accept",
        data={"csrf": _csrf(buyer.data), "version": "1"},
        follow_redirects=True,
    )
    body = accepted.data.decode()
    assert "Remaining in the synthetic batch: 3" in body
    assert 'min="' in body
    assert '<option value="madder" selected>' not in body
    assert 'value="undyed"' in body
    assert 'value="indigo"' in body
    assert 'value="madder"' in body
    assert 'value="150"' not in body


def test_request_page_picks_a_dye_from_the_swatch(tmp_path):
    app = create_app(tmp_path / "http.sqlite")
    client = app.test_client()
    _login(client, "visitor")
    page = client.get("/request").get_data(as_text=True)
    assert 'type="radio"' in page
    assert 'name="option"' in page
    assert 'value="undyed"' in page
    assert 'value="indigo"' in page
    assert 'value="madder"' in page
    assert '<select id="option"' not in page


def test_dashboard_draws_the_opening_weave(tmp_path):
    app = create_app(tmp_path / "http.sqlite")
    client = app.test_client()
    _login(client, "maker")
    page = client.get("/dashboard").get_data(as_text=True)
    assert page.count('class="held"') == 2
    assert page.count('class="open"') == 6


def test_display_units_dirhams_and_dates():
    assert units(1) == "1 unit"
    assert units(4) == "4 units"
    assert format_aed(1900) == "AED 19"
    assert format_aed(45000) == "AED 450"
    assert format_aed(15050) == "AED 150.50"
    assert shown_date("2026-12-15") == "15 Dec 2026"
    assert shown_date("2026-12-10T09:44:19") == "10 Dec 2026, 09:44"
    assert tidy_units("Inquiry for 1 units, due 2027-04-15, and 11 units.") == (
        "Inquiry for 1 unit, due 15 Apr 2027, and 11 units."
    )
    assert tidy_units("1900 fils per unit, 1900 fils total.") == (
        "AED 19 per unit, AED 19 total."
    )


def test_switch_returns_to_the_case_and_rejects_an_open_redirect(tmp_path):
    app = create_app(tmp_path / "http.sqlite")
    client = app.test_client()
    _login(client, "visitor")
    due = (dt.date.today() + dt.timedelta(days=21)).isoformat()
    form = client.get("/request")
    created = client.post(
        "/request",
        data={
            "csrf": _csrf(form.data),
            "quantity": "3",
            "option": "indigo",
            "due_date": due,
        },
        follow_redirects=False,
    )
    location = created.headers["Location"]
    switched = client.post(
        "/switch",
        data={"csrf": _csrf(client.get(location).data), "next": location},
        follow_redirects=False,
    )
    assert switched.status_code == 302
    assert switched.headers["Location"] == location
    page = client.get(location).get_data(as_text=True)
    assert "Issue a quote" in page
    bounced = client.post(
        "/switch",
        data={
            "csrf": _csrf(client.get(location).data),
            "next": "https://evil.example/phish",
        },
        follow_redirects=False,
    )
    assert bounced.headers["Location"].startswith("/")
    assert "evil.example" not in bounced.headers["Location"]


def test_wrong_role_stays_in_the_sheet(tmp_path):
    app = create_app(tmp_path / "http.sqlite")
    client = app.test_client()
    _login(client, "visitor")
    denied = client.get("/dashboard")
    assert denied.status_code == 403
    body = denied.get_data(as_text=True)
    assert "Liwa" in body
    assert "ledger" in body
    assert "You don't have the permission" not in body
    _login(client, "maker")
    blocked = client.get("/request")
    assert blocked.status_code == 403
    text = blocked.get_data(as_text=True)
    assert "visitor" in text
    assert "You don't have the permission" not in text


def test_motion_respects_reduced_motion():
    css = (Path(__file__).resolve().parent / "static" / "style.css").read_text(encoding="utf-8")
    assert "prefers-reduced-motion" in css
    assert ".mark i" in css
    assert ".weave" in css


def test_draft_without_a_key_does_not_open_a_socket(monkeypatch):
    monkeypatch.delenv("AI_API_KEY", raising=False)

    def explode(*_args, **_kwargs):
        raise AssertionError("network")

    monkeypatch.setattr("ai_draft.urllib.request.urlopen", explode)
    from ai_draft import BANNED_INQUIRY, INQUIRY_SYSTEM, draft_text

    text = draft_text(
        system=INQUIRY_SYSTEM,
        facts="quantity=3\noption=madder",
        fallback=inquiry_fallback(3, "madder"),
        required_bits=("3", "madder"),
        banned_phrases=BANNED_INQUIRY,
    )
    assert text == (
        "Please quote 3 madder pouches. "
        "This is an inquiry. Nothing is reserved until I accept a quote the maker issues."
    )


def test_draft_discards_a_price_and_keeps_a_clean_reply(monkeypatch):
    from ai_draft import BANNED_INQUIRY, INQUIRY_SYSTEM, draft_text

    class Fake:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def __init__(self, payload):
            self.payload = payload

        def read(self):
            return self.payload

    replies = iter(
        [
            b'{"choices":[{"message":{"content":"Please quote 3 madder pouches for the visit."}}]}',
            b'{"choices":[{"message":{"content":"Please quote 3 madder pouches at AED 150."}}]}',
        ]
    )

    def fake_open(*_args, **_kwargs):
        return Fake(next(replies))

    monkeypatch.setenv("AI_API_KEY", "test-key")
    monkeypatch.setattr("ai_draft.urllib.request.urlopen", fake_open)
    fallback = inquiry_fallback(3, "madder")
    clean = draft_text(INQUIRY_SYSTEM, "quantity=3\noption=madder", fallback, ("3", "madder"), BANNED_INQUIRY)
    priced = draft_text(INQUIRY_SYSTEM, "quantity=3\noption=madder", fallback, ("3", "madder"), BANNED_INQUIRY)
    assert clean == "Please quote 3 madder pouches for the visit."
    assert priced == fallback


def test_draft_intent_does_not_create_a_commission_and_send_stores_the_note(tmp_path, monkeypatch):
    monkeypatch.delenv("AI_API_KEY", raising=False)
    app = create_app(tmp_path / "http.sqlite")
    client = app.test_client()
    _login(client, "visitor")
    due = (dt.date.today() + dt.timedelta(days=14)).isoformat()
    form = client.get("/request")
    drafted = client.post(
        "/request",
        data={
            "csrf": _csrf(form.data),
            "intent": "draft",
            "quantity": "3",
            "option": "madder",
            "due_date": due,
        },
    )
    assert drafted.status_code == 200
    assert b"Please quote 3 madder pouches." in drafted.data
    conn = connect(tmp_path / "http.sqlite")
    try:
        assert conn.execute("SELECT COUNT(*) AS n FROM commissions").fetchone()["n"] == 1
    finally:
        conn.close()
    sent = client.post(
        "/request",
        data={
            "csrf": _csrf(drafted.data),
            "intent": "send",
            "quantity": "3",
            "option": "madder",
            "due_date": due,
            "visitor_note": "Please quote 3 madder pouches.",
        },
        follow_redirects=False,
    )
    assert sent.status_code == 302
    conn = connect(tmp_path / "http.sqlite")
    try:
        commission_id = conn.execute(
            "SELECT id FROM commissions WHERE origin = 'visitor encounter'"
        ).fetchone()["id"]
        detail = conn.execute(
            "SELECT detail FROM events WHERE commission_id = ? AND kind = 'request_submitted'",
            (commission_id,),
        ).fetchone()["detail"]
        quotes = conn.execute(
            "SELECT COUNT(*) AS n FROM quotation_versions WHERE commission_id = ?",
            (commission_id,),
        ).fetchone()["n"]
    finally:
        conn.close()
    assert "Visitor note: Please quote 3 madder pouches." in detail
    assert quotes == 0
