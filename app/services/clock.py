from datetime import date, datetime
from zoneinfo import ZoneInfo

from flask import current_app


def today() -> date:
    if current_app.config["TODAY"]:
        return current_app.config["TODAY"]
    return datetime.now(ZoneInfo(current_app.config["APP_TIMEZONE"])).date()
