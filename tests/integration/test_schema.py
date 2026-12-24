from pathlib import Path

from sqlalchemy import create_engine, make_url, text

from tests.conftest import TEST_DATABASE_URL, create_database

SCHEMA_SQL = Path(__file__).resolve().parents[2] / "sql" / "schema.sql"

CATALOG_QUERIES = [
    "SELECT table_name, column_name, udt_name, numeric_precision, numeric_scale, is_nullable, "
    "column_default, is_identity, generation_expression FROM information_schema.columns "
    "WHERE table_schema = 'public' ORDER BY 1, 2",
    "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) FROM pg_constraint "
    "WHERE connamespace = 'public'::regnamespace ORDER BY 1, 2",
    "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' ORDER BY 1",
    "SELECT tgname, pg_get_triggerdef(oid) FROM pg_trigger WHERE NOT tgisinternal ORDER BY 1",
    "SELECT proname, prosrc FROM pg_proc WHERE pronamespace = 'public'::regnamespace ORDER BY 1",
    "SELECT t.typname, e.enumlabel FROM pg_type t JOIN pg_enum e ON e.enumtypid = t.oid ORDER BY 1, 2",
    "SELECT c.relname, d.objsubid, d.description FROM pg_description d "
    "JOIN pg_class c ON c.oid = d.objoid AND d.classoid = 'pg_class'::regclass "
    "WHERE c.relnamespace = 'public'::regnamespace ORDER BY 1, 2",
    "SELECT code, name, nature::text FROM accounts ORDER BY code",
]


def catalog(engine) -> list:
    with engine.connect() as connection:
        return [connection.execute(text(query)).all() for query in CATALOG_QUERIES]


def test_sql_script_builds_the_same_schema_as_the_migrations(app):
    base = make_url(TEST_DATABASE_URL)
    url = base.set(database=base.database.removesuffix("_test") + "_schema_test")
    create_database(url)
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        connection.exec_driver_sql("DROP SCHEMA public CASCADE")
        connection.exec_driver_sql("CREATE SCHEMA public")
        cursor = connection.connection.cursor()
        cursor.execute(SCHEMA_SQL.read_text(encoding="utf-8"))

    migrated = create_engine(TEST_DATABASE_URL)
    try:
        assert catalog(engine) == catalog(migrated)
    finally:
        engine.dispose()
        migrated.dispose()
