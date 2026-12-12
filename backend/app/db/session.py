import logging
from collections.abc import Iterator
from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.models import Base

log = logging.getLogger(__name__)

_engine: Engine | None = None
_SessionLocal: sessionmaker | None = None


def _make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        engine = create_engine(url, connect_args={"check_same_thread": False})

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _):  # enforce foreign keys in SQLite
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

        return engine
    return create_engine(url, pool_pre_ping=True)


MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"


class SchemaMismatch(RuntimeError):
    pass


def _alembic_config(connection) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    cfg.attributes["connection"] = connection
    return cfg


def schema_differences(connection) -> list:
    """What differs between the live database and app/db/models.py (empty = in step)."""
    ctx = MigrationContext.configure(connection, opts={"compare_type": True})
    return compare_metadata(ctx, Base.metadata)


def _shape(conn) -> dict[str, frozenset[str]]:
    insp = inspect(conn)
    return {t: frozenset(c["name"] for c in insp.get_columns(t))
            for t in insp.get_table_names() if t != "alembic_version"}


def _matching_revision(conn) -> str | None:
    """For a database made before migrations existed: the newest migration whose tables and
    columns are exactly the database's. Each revision is built in a scratch in-memory database."""
    revisions = [r.revision for r in ScriptDirectory(str(MIGRATIONS)).walk_revisions()]  # newest first
    live = _shape(conn)
    for rev in revisions:
        scratch = create_engine("sqlite://")
        with scratch.begin() as sc:
            command.upgrade(_alembic_config(sc), rev)
            if _shape(sc) == live:
                return rev
    return None


def migrate(engine: Engine) -> None:
    """Bring the database to the newest migration.

    A database made before migrations existed (tables, but no alembic_version) is stamped at
    the migration it matches exactly, then upgraded. If it matches none, this stops with a
    message rather than guess at changes to live data."""
    with engine.begin() as conn:
        tables = set(inspect(conn).get_table_names())
        cfg = _alembic_config(conn)
        if tables and "alembic_version" not in tables:
            rev = _matching_revision(conn)
            if rev is None:
                raise SchemaMismatch(
                    "This database was created before migrations and doesn't match any migration's schema. "
                    "Back it up, then either recreate it (development) or bring it in line by hand and run "
                    "`alembic stamp <revision>`.")
            command.stamp(cfg, rev)
            log.warning("Database made before migrations matched revision %s; stamped it there.", rev)
        command.upgrade(cfg, "head")


def init_db(url: str | None = None) -> Engine:
    """Create the engine and apply migrations."""
    global _engine, _SessionLocal
    _engine = _make_engine(url or get_settings().database_url)
    _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)
    migrate(_engine)
    return _engine


def session_factory() -> sessionmaker:
    if _SessionLocal is None:
        init_db()
    assert _SessionLocal is not None
    return _SessionLocal


def get_db() -> Iterator[Session]:
    db = session_factory()()
    try:
        yield db
    finally:
        db.close()
