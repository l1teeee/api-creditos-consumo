import json
from datetime import timedelta
from decimal import Decimal

import click
from flask import Flask
from flask.cli import AppGroup, with_appcontext
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import UsuryRate
from app.seed import seed_data
from app.services.clock import today
from app.services.daily import run_daily_close
from app.services.loans import add_legal_cost
from app.services.reconciliation import reconcile

usury_group = AppGroup("usury", help="Usury rate maintenance.")
legal_cost_group = AppGroup("legal-cost", help="Judicial costs charged to loans.")

ISO_DATE = click.DateTime(formats=["%Y-%m-%d"])


def echo_json(data) -> None:
    click.echo(json.dumps(data, default=str, indent=2))


@click.command("seed", help="Load demo clients and usury rates.")
@with_appcontext
def seed_command() -> None:
    echo_json(seed_data())


@usury_group.command("set", help="Register the certified usury rate (EA) for a period.")
@click.option("--from", "valid_from", type=ISO_DATE, required=True)
@click.option("--to", "valid_to", type=ISO_DATE, required=True)
@click.option("--rate", type=Decimal, required=True)
@click.option("--source", default="Superfinanciera")
def set_usury(valid_from, valid_to, rate, source) -> None:
    db.session.add(
        UsuryRate(valid_from=valid_from.date(), valid_to=valid_to.date(), rate_percent=rate, source=source)
    )
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise click.ClickException("The period is invalid or overlaps a registered usury rate") from error
    click.echo(f"Usury rate {rate}% registered from {valid_from.date()} to {valid_to.date()}")


@click.command("accrue", help="Daily close: accrue interest and refresh loan status.")
@click.option("--date", "as_of", type=ISO_DATE, help="Accrue up to this date (default: yesterday).")
@with_appcontext
def accrue_command(as_of) -> None:
    day = as_of.date() if as_of else today() - timedelta(days=1)
    if day > today():
        raise click.ClickException("The accrual date cannot be in the future")
    summary = run_daily_close(day)
    echo_json(summary)
    if summary["failed_loans"]:
        raise click.exceptions.Exit(1)


@click.command("reconcile", help="Run the accounting reconciliation checks.")
@with_appcontext
def reconcile_command() -> None:
    results = reconcile()
    echo_json(results)
    if any(results.values()):
        raise click.exceptions.Exit(1)


@legal_cost_group.command("add", help="Charge a judicial cost to a loan.")
@click.option("--loan", "loan_id", type=int, required=True)
@click.option("--amount", type=Decimal, required=True)
@click.option("--description", required=True)
def add_cost(loan_id, amount, description) -> None:
    cost = add_legal_cost(loan_id, amount, description, today())
    click.echo(f"Legal cost {cost.id} of {cost.amount} charged to loan {loan_id}")


def register_commands(app: Flask) -> None:
    app.cli.add_command(seed_command)
    app.cli.add_command(usury_group)
    app.cli.add_command(accrue_command)
    app.cli.add_command(reconcile_command)
    app.cli.add_command(legal_cost_group)
