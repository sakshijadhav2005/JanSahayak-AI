"""Migrations must produce exactly the schema in app/db/models.py."""
import pytest
from alembic import command
from sqlalchemy import create_engine, inspect

from app.db.models import Base
from app.db.session import SchemaMismatch, _alembic_config, migrate, schema_differences


def _engine(tmp_path, name="m.db"):
    return create_engine(f"sqlite:///{(tmp_path / name).as_posix()}")


def test_migrations_match_the_models(tmp_path):
    engine = _engine(tmp_path)
    migrate(engine)
    with engine.connect() as conn:
        assert schema_differences(conn) == [], "models changed: run `alembic revision --autogenerate`"
        assert "alembic_version" in inspect(conn).get_table_names()


def test_downgrade_to_empty_and_back(tmp_path):
    engine = _engine(tmp_path)
    migrate(engine)
    with engine.begin() as conn:
        command.downgrade(_alembic_config(conn), "base")
        assert set(inspect(conn).get_table_names()) == {"alembic_version"}
    migrate(engine)
    with engine.connect() as conn:
        assert schema_differences(conn) == []


def test_old_create_all_database_is_stamped_when_it_matches(tmp_path):
    engine = _engine(tmp_path)
    Base.metadata.create_all(engine)  # how databases were made before migrations
    migrate(engine)
    with engine.connect() as conn:
        assert conn.exec_driver_sql("select version_num from alembic_version").scalar()


def test_database_from_before_migrations_is_stamped_at_its_revision_and_upgraded(tmp_path):
    engine = _engine(tmp_path)
    with engine.begin() as conn:
        command.upgrade(_alembic_config(conn), "0001")  # the schema the app had before migrations
        conn.exec_driver_sql("DROP TABLE alembic_version")
    migrate(engine)
    with engine.connect() as conn:
        assert schema_differences(conn) == []
        assert "scheme_checklists" in inspect(conn).get_table_names()


def test_old_database_with_missing_columns_is_refused(tmp_path):
    engine = _engine(tmp_path)
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE users DROP COLUMN mfa_failures")
    with pytest.raises(SchemaMismatch, match="doesn't match any migration"):
        migrate(engine)


def test_upgrade_keeps_existing_rows(tmp_path):
    """Columns added later get a value for rows that already exist."""
    engine = _engine(tmp_path)
    with engine.begin() as conn:
        command.upgrade(_alembic_config(conn), "0003")
        conn.exec_driver_sql(
            "INSERT INTO source_documents (id, source_id, title, publisher, source_url, document_type, jurisdiction,"
            " language, sha256, page_count, pages_needing_ocr, review_status, version_label, retrieved_at, created_at)"
            " VALUES ('d1','S1','t','p','https://x.gov.in/a.pdf','guideline','Maharashtra','en','abc',1,'[]',"
            "'approved','v1','2026-01-01','2026-01-01')")
    migrate(engine)
    with engine.connect() as conn:
        assert conn.exec_driver_sql("select pages_ocr from source_documents").scalar() == "[]"


def test_rule_authors_are_filled_in_from_the_audit_log(tmp_path):
    """0006 records who drafted each existing rule, so four-eyes review works for drafts made before it."""
    engine = _engine(tmp_path)
    with engine.begin() as conn:
        command.upgrade(_alembic_config(conn), "0005")
        for rid in ("r1", "r2"):
            conn.exec_driver_sql(
                "INSERT INTO eligibility_rules (id, rule_id, version, scheme_id, conditions, source_document_id,"
                f" source_pages, status, created_at) VALUES ('{rid}','RULE-{rid}',1,'s','[]','d','[1]','draft','2026-01-01')")
        conn.exec_driver_sql(
            "INSERT INTO audit_events (id, actor_id, action, entity_type, entity_id, detail, timestamp)"
            " VALUES ('a1','author-1','rule.create_draft','eligibility_rule','r1','{}','2026-01-01')")
    migrate(engine)
    with engine.connect() as conn:
        rows = dict(conn.exec_driver_sql("select id, created_by from eligibility_rules").all())
    assert rows == {"r1": "author-1", "r2": None}
