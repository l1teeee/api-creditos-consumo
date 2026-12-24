from datetime import date
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask
from flask.json.provider import DefaultJSONProvider

from app.api import register_blueprints
from app.cli import register_commands
from app.config import Config
from app.errors import register_error_handlers
from app.extensions import db, migrate
from app.logs import configure_logging

MIGRATIONS_DIR = str(Path(__file__).resolve().parents[1] / "migrations")


class JsonProvider(DefaultJSONProvider):
    sort_keys = False

    @staticmethod
    def default(value):
        if isinstance(value, date):
            return value.isoformat()
        return DefaultJSONProvider.default(value)


def create_app(overrides: dict | None = None) -> Flask:
    load_dotenv()
    app = Flask(__name__)
    app.config.from_object(Config())
    app.config.update(overrides or {})
    app.json = JsonProvider(app)

    configure_logging(app)
    db.init_app(app)
    migrate.init_app(app, db, directory=MIGRATIONS_DIR, render_as_batch=False)
    register_error_handlers(app)
    register_blueprints(app)
    register_commands(app)
    return app
