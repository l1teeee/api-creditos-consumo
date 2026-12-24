from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

DUE_DATES = ["2026-04-01", "2026-05-01", "2026-06-01", "2026-07-01", "2026-08-01"]


def pay_first_five(pay, loan_id):
    for number, day in enumerate(DUE_DATES, start=1):
        pay(loan_id, "1891191.93", f"PSE-{number}", day)


def test_sixth_installment_paid_fifteen_days_late(
    http, create_loan, pay, set_today, query, account_balance
):
    loan_id = create_loan()["id"]
    pay_first_five(pay, loan_id)
    set_today("2026-09-16")

    before = http.get(f"/api/v1/loans/{loan_id}/statement").get_json()
    assert before["summary"]["days_past_due"] == 15
    assert before["summary"]["late_interest_due"] == "16901.78"
    assert before["summary"]["principal_balance"] == "12239777.31"
    assert before["summary"]["amount_to_get_current"] == "1908093.71"
    assert query("SELECT COUNT(*) FROM interest_accruals WHERE kind = 'MORA'")[0][0] == 0

    body = pay(loan_id, "1908093.71", "PSE-6", "2026-09-16")

    assert body["applied_by_concept"] == {
        "MORA": "16901.78",
        "CORRIENTE": "244795.55",
        "CAPITAL": "1646396.38",
    }
    assert body["loan"] == {"status": "AL_DIA", "outstanding_principal": "10593380.93"}

    statement = http.get(f"/api/v1/loans/{loan_id}/statement").get_json()
    assert len(statement["paid_installments"]) == 6
    assert len(statement["pending_installments"]) == 6
    assert statement["summary"]["late_interest_due"] == "0.00"
    assert statement["summary"]["accrued_unpaid_interest"] == "105933.81"

    assert account_balance("137010", loan_id) == Decimal("10593380.93")
    assert account_balance("13451001", loan_id) == Decimal("105933.81")
    assert account_balance("13451002", loan_id) == 0
    assert account_balance("41502002", loan_id) == Decimal("-16901.78")


def test_partial_payment_records_each_concept_and_keeps_the_arrears(http, create_loan, pay, set_today):
    loan_id = create_loan()["id"]

    body = pay(loan_id, "500000", "PSE-PARTIAL", "2026-04-11")

    applied = body["applied_by_concept"]
    assert list(applied) == ["MORA", "CORRIENTE", "CAPITAL"]
    assert applied["CORRIENTE"] == "400000.00"
    assert sum(Decimal(value) for value in applied.values()) == Decimal("500000")
    assert body["loan"]["status"] == "EN_MORA"

    set_today("2026-04-16")
    statement = http.get(f"/api/v1/loans/{loan_id}/statement").get_json()
    first = statement["pending_installments"][0]
    assert first["status"] == "PARCIAL"
    assert statement["summary"]["days_past_due"] == 15
    assert Decimal(statement["summary"]["late_interest_due"]) > 0
    assert Decimal(first["paid"]["principal"]) == Decimal(applied["CAPITAL"])


def test_repeated_reference_is_applied_only_once(http, create_loan, pay, query):
    loan_id = create_loan()["id"]

    first = pay(loan_id, "1891191.93", "PSE-777", "2026-04-01")
    again = pay(loan_id, "1891191.93", "PSE-777", "2026-04-01", expected=200)
    other_amount = pay(loan_id, "100000", "PSE-777", "2026-04-01", expected=409)

    assert again["replayed"] is True
    assert again["payment"]["id"] == first["payment"]["id"]
    assert other_amount["error"]["code"] == "reference_conflict"
    assert query("SELECT COUNT(*) FROM payments")[0][0] == 1
    assert query("SELECT COUNT(*) FROM journal_entries WHERE entry_type = 'RECAUDO'")[0][0] == 1


def test_concurrent_callbacks_apply_the_payment_once(app, create_loan, set_today, query):
    loan_id = create_loan()["id"]
    set_today("2026-04-01")
    payload = {"amount": "1891191.93", "reference": "PSE-RACE", "method": "PSE"}

    def send(_):
        return app.test_client().post(f"/api/v1/loans/{loan_id}/payments", json=payload).status_code

    with ThreadPoolExecutor(max_workers=4) as executor:
        statuses = sorted(executor.map(send, range(4)))

    assert statuses == [200, 200, 200, 201]
    assert query("SELECT COUNT(*) FROM payments")[0][0] == 1
    assert query("SELECT outstanding_principal FROM loans")[0][0] == Decimal("18508808.07")


def test_payment_above_the_total_balance_is_rejected(create_loan, pay, query):
    loan_id = create_loan()["id"]

    body = pay(loan_id, "30000000", "PSE-BIG", "2026-03-15", expected=422)

    assert body["error"]["code"] == "overpayment"
    assert body["error"]["details"] == {"maximum_amount": "20400000.00"}
    assert query("SELECT COUNT(*) FROM payments")[0][0] == 0
    assert query("SELECT COUNT(*) FROM interest_accruals")[0][0] == 0


def test_extra_money_prepays_capital_and_recalculates_the_schedule(http, create_loan, pay, query):
    loan_id = create_loan()["id"]

    body = pay(loan_id, "5000000", "PSE-EXTRA", "2026-03-15")

    assert body["applied_by_concept"] == {
        "CORRIENTE": "400000.00",
        "CAPITAL": "1491191.93",
        "ABONO_CAPITAL": "3108808.07",
    }
    assert body["loan"]["outstanding_principal"] == "15400000.00"

    pending = http.get(f"/api/v1/loans/{loan_id}/statement").get_json()["pending_installments"]
    assert len(pending) == 11
    assert pending[0]["interest"] == "308000.00"
    assert sum(Decimal(row["principal"]) for row in pending) == Decimal("15400000.00")


def test_paying_everything_closes_the_loan(http, create_loan, pay, account_balance):
    loan_id = create_loan()["id"]

    body = pay(loan_id, "20400000", "PSE-PAYOFF", "2026-03-15")

    assert body["loan"] == {"status": "PAGADO", "outstanding_principal": "0.00"}
    assert account_balance("137010", loan_id) == 0
    assert account_balance("13451001", loan_id) == 0
    rejected = pay(loan_id, "1000", "PSE-AFTER", "2026-03-15", expected=422)
    assert rejected["error"]["code"] == "closed_loan"


def test_legal_costs_are_collected_before_anything_else(app, create_loan, pay):
    loan_id = create_loan()["id"]
    app.config["TODAY"] = app.config["TODAY"].replace(month=4, day=1)
    result = app.test_cli_runner().invoke(
        args=["legal-cost", "add", "--loan", str(loan_id), "--amount", "100000", "--description", "Demanda"]
    )
    assert result.exit_code == 0, result.output

    body = pay(loan_id, "600000", "PSE-COSTS", "2026-04-01")

    assert body["applied_by_concept"] == {
        "COSTAS": "100000.00",
        "CORRIENTE": "400000.00",
        "CAPITAL": "100000.00",
    }


def test_daily_close_accrues_interest_and_moves_loans_into_arrears(app, create_loan, set_today, query):
    create_loan()
    set_today("2026-05-15")

    result = app.test_cli_runner().invoke(args=["accrue"])

    assert result.exit_code == 0, result.output
    assert query("SELECT status::text FROM loans")[0][0] == "EN_MORA"
    assert query("SELECT risk_category::text FROM clients")[0][0] == "B"
    rows = query("SELECT kind::text, COUNT(*) FROM interest_accruals GROUP BY kind ORDER BY kind::text")
    assert dict(rows) == {"CORRIENTE": 74, "MORA": 56}
    assert app.test_cli_runner().invoke(args=["reconcile"]).exit_code == 0


def test_statement_shows_arrears_even_before_the_daily_close(http, create_loan, pay, set_today):
    loan_id = create_loan()["id"]
    pay(loan_id, "1891191.93", "PSE-1", "2026-04-01")
    set_today("2026-05-20")

    statement = http.get(f"/api/v1/loans/{loan_id}/statement").get_json()

    assert statement["loan"]["status"] == "EN_MORA"
    assert statement["summary"]["days_past_due"] == 19


def test_daily_close_rejects_future_dates(app, create_loan, query):
    create_loan()

    result = app.test_cli_runner().invoke(args=["accrue", "--date", "2026-08-01"])

    assert result.exit_code == 1
    assert query("SELECT COUNT(*) FROM interest_accruals")[0][0] == 0
