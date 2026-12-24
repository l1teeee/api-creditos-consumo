from flask import Blueprint, request

from app.api.schemas import PaymentRequest
from app.api.serializers import payment_detail
from app.services.payments import register_payment

bp = Blueprint("payments", __name__)


@bp.post("/<int:loan_id>/payments")
def create(loan_id: int):
    payload = PaymentRequest.model_validate_json(request.get_data())
    result = register_payment(loan_id, payload)
    status = 200 if result.replayed else 201
    return payment_detail(result.payment, result.replayed), status
