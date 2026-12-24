import logging
from pathlib import Path

from sqlalchemy import text

from app.extensions import db
from app.services.clock import today

CHECKS_DIR = Path(__file__).resolve().parents[2] / "sql" / "checks"

logger = logging.getLogger(__name__)


def run_checks() -> dict[str, list[dict]]:
    db.session.execute(text("SELECT set_config('app.today', :day, true)"), {"day": today().isoformat()})
    results = {}
    for path in sorted(CHECKS_DIR.glob("*.sql")):
        rows = db.session.execute(text(path.read_text(encoding="utf-8"))).mappings()
        results[path.stem] = [dict(row) for row in rows]
    return results


def reconcile() -> dict[str, list[dict]]:
    results = run_checks()
    for check, rows in results.items():
        if rows:
            context = {"check": check, "count": len(rows), "sample": rows[:5]}
            logger.error("reconciliation_mismatch", extra={"context": context})
        else:
            logger.info("reconciliation_ok", extra={"context": {"check": check}})
    return results
