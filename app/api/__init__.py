from flask import Flask

from app.api.health import bp as health_bp
from app.api.loans import bp as loans_bp
from app.api.payments import bp as payments_bp


def register_blueprints(app: Flask) -> None:
    app.register_blueprint(health_bp)
    app.register_blueprint(loans_bp, url_prefix="/api/v1/loans")
    app.register_blueprint(payments_bp, url_prefix="/api/v1/loans")
