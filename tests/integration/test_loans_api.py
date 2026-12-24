from decimal import Decimal

from sqlalchemy import text

from app.extensions import db


def test_simulate_returns_the_schedule_and_both_rates(http):
    response = http.post(
        "/api/v1/loans/simulate",
        json={
            "amount": "20000000",
            "rate_percent": "24",
            "rate_type": "NMV",
            "term_months": 12,
            "amortization_type": "CUOTA_FIJA",
            "start_date": "2026-03-01",
        },
    )

    body = response.get_json()
    assert response.status_code == 200
    assert body["effective_annual_percent"] == "26.824179"
    assert body["totals"]["interest"] == "2694303.21"
    assert body["schedule"][0]["due_date"] == "2026-04-01"
    assert body["schedule"][-1]["balance"] == "0.00"


def test_create_loan_stores_the_schedule_and_the_disbursement_entry(create_loan, query, account_balance):
    loan = create_loan()

    assert loan["status"] == "DESEMBOLSADO"
    assert loan["outstanding_principal"] == "20000000.00"
    assert len(loan["schedule"]) == 12
    assert query("SELECT COUNT(*) FROM installments")[0][0] == 12
    assert account_balance("137010", loan["id"]) == Decimal("20000000.00")
    assert account_balance("111005", loan["id"]) == Decimal("-20000000.00")


def test_ineligible_application_lists_every_reason(http, loan_payload, make_client):
    client_id = make_client(score=600, income="2500000")

    response = http.post("/api/v1/loans", json=loan_payload(client_id=client_id, rate_percent="30"))

    error = response.get_json()["error"]
    assert response.status_code == 422
    assert error["code"] == "loan_rejected"
    assert {item["code"] for item in error["details"]} == {
        "credit_score_too_low",
        "debt_capacity_exceeded",
        "usury_rate_exceeded",
    }


def test_client_with_an_overdue_loan_cannot_get_another(http, create_loan, loan_payload, set_today):
    first = create_loan(amount="1000000")
    set_today("2026-04-15")

    response = http.post(
        "/api/v1/loans", json=loan_payload(client_id=first["client_id"], disbursement_date="2026-04-15")
    )

    assert response.status_code == 422
    assert "overdue_loans" in [item["code"] for item in response.get_json()["error"]["details"]]


def test_invalid_payload_returns_field_errors_in_english(http):
    response = http.post("/api/v1/loans", json={"amount": "-1", "rate_type": "XX"})

    error = response.get_json()["error"]
    assert response.status_code == 400
    assert error["code"] == "validation_error"
    assert {"amount", "rate_type", "client_id"} <= {item["field"] for item in error["details"]}


def test_missing_resources_return_404(http, loan_payload):
    unknown_client = http.post("/api/v1/loans", json=loan_payload(client_id=999))
    unknown_loan = http.get("/api/v1/loans/999/statement")

    assert unknown_client.status_code == 404
    assert unknown_loan.status_code == 404
    assert unknown_loan.get_json()["error"]["code"] == "loan_not_found"


def test_disbursement_without_a_certified_usury_rate_is_rejected(http, loan_payload, set_today):
    set_today("2027-01-10")

    response = http.post("/api/v1/loans", json=loan_payload(disbursement_date="2027-01-05"))

    assert response.status_code == 422
    assert response.get_json()["error"]["code"] == "usury_rate_unavailable"


def test_client_with_a_written_off_loan_cannot_get_another(app, http, create_loan, loan_payload):
    first = create_loan(amount="1000000")
    with app.app_context():
        db.session.execute(text("UPDATE loans SET status = 'CASTIGADO'"))
        db.session.commit()

    response = http.post("/api/v1/loans", json=loan_payload(client_id=first["client_id"], amount="1000000"))

    assert response.status_code == 422
    assert [item["code"] for item in response.get_json()["error"]["details"]] == ["overdue_loans"]


def test_out_of_range_values_are_client_errors(http, create_loan, loan_payload):
    loan_id = create_loan()["id"]
    huge = 10**30
    payment = {"amount": "1000", "reference": "a\x00b", "method": "PSE"}

    assert http.get(f"/api/v1/loans/{huge}/statement").status_code == 404
    assert http.post("/api/v1/loans", json=loan_payload(client_id=huge)).status_code == 400
    assert http.post(f"/api/v1/loans/{loan_id}/payments", json=payment).status_code == 400
    assert http.get(f"/api/v1/loans/{loan_id}/statement?as_of=9999-01-01").status_code == 400
