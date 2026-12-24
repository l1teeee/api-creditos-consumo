import argparse
import json
from datetime import date, timedelta

from app import create_app
from app.services.clock import today
from app.services.reconciliation import reconcile
from app.services.repair import repair


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Annul duplicates, rebuild balances, regenerate wrong entries and accrue missing days"
    )
    parser.add_argument("--dry-run", action="store_true", help="Report what would change and roll back")
    parser.add_argument("--as-of", type=date.fromisoformat, help="Accrue up to this date, default yesterday")
    args = parser.parse_args()

    with create_app().app_context():
        current = today()
        if args.as_of and args.as_of > current:
            parser.error("--as-of cannot be in the future")
        report = repair(args.as_of or current - timedelta(days=1), current, dry_run=args.dry_run)
        pending = {}
        if not args.dry_run:
            pending = {check: len(rows) for check, rows in reconcile().items() if rows}
        print(json.dumps({"repair": report, "pending_after_repair": pending}, default=str, indent=2))


if __name__ == "__main__":
    main()
