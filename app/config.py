import os
from decimal import Decimal


class Config:
    def __init__(self) -> None:
        self.SQLALCHEMY_DATABASE_URI = os.environ.get(
            "DATABASE_URL", "postgresql+psycopg://credits:credits@localhost:5433/credits"
        )
        self.SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}
        self.APP_TIMEZONE = os.environ.get("APP_TIMEZONE", "America/Bogota")
        self.MIN_CREDIT_SCORE = int(os.environ.get("MIN_CREDIT_SCORE", "600"))
        self.MAX_DEBT_RATIO = Decimal(os.environ.get("MAX_DEBT_RATIO", "0.40"))
        self.LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")
        self.TODAY = None
