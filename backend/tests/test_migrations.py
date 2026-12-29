import pytest
from alembic import command
from sqlalchemy import create_engine, inspect

from pharmaback import auth, directory, serials  # noqa: F401  (registers tables on the shared metadata)
from pharmaback.db import metadata
from pharmaback.migrations_check import alembic_config, require_migrated


def kind(t):
    n = type(t).__name__.upper()
    if n in ("VARCHAR", "STRING", "CHAR"):
        return ("str", t.length)
    for k, names in {"text": ("TEXT",), "int": ("INTEGER", "INT", "BIGINT", "SMALLINT"), "float": ("FLOAT", "REAL", "DOUBLE", "DOUBLE_PRECISION"),
                     "bool": ("BOOLEAN",), "json": ("JSON",)}.items():
        if n in names:
            return (k, None)
    raise AssertionError(f"unmapped type {n}")


@pytest.fixture
def migrated(tmp_path):
    url = f"sqlite:///{tmp_path}/m.db"
    command.upgrade(alembic_config(url), "head")
    return url


def test_upgrade_creates_exactly_the_modelled_tables(migrated):
    assert set(inspect(create_engine(migrated)).get_table_names()) == set(metadata.tables) | {"alembic_version"}
    assert len(metadata.tables) == 6


def test_migrated_schema_matches_model_definitions(migrated):
    insp = inspect(create_engine(migrated))
    for name, table in metadata.tables.items():
        cols = {c["name"]: c for c in insp.get_columns(name)}
        assert set(cols) == set(table.c.keys()), name
        for col in table.c:
            assert cols[col.name]["nullable"] == col.nullable, f"{name}.{col.name} nullable"
            assert kind(cols[col.name]["type"]) == kind(col.type), f"{name}.{col.name} type"
        assert set(insp.get_pk_constraint(name)["constrained_columns"]) == {c.name for c in table.primary_key.columns}, name
        want = {(i.name, tuple(c.name for c in i.columns)) for i in table.indexes}
        got = {(i["name"], tuple(i["column_names"])) for i in insp.get_indexes(name) if i["name"].startswith("ix_")}
        assert got == want, f"{name} indexes"


def test_downgrade_removes_everything_and_upgrade_is_repeatable(migrated):
    cfg, eng = alembic_config(migrated), create_engine(migrated)
    command.downgrade(cfg, "base")
    assert inspect(eng).get_table_names() == ["alembic_version"]
    command.upgrade(cfg, "head")
    command.upgrade(cfg, "head")  # already at head: no-op
    assert set(inspect(eng).get_table_names()) == set(metadata.tables) | {"alembic_version"}


def test_require_migrated(tmp_path):
    url = f"sqlite:///{tmp_path}/r.db"
    eng = create_engine(url)
    with pytest.raises(RuntimeError, match="alembic upgrade head"):
        require_migrated(eng)
    command.upgrade(alembic_config(url), "head")
    require_migrated(eng)


def test_percent_signs_in_urls_survive_config_escaping():
    url = "postgresql+psycopg://u:p%40ss@h:5432/db"
    assert alembic_config(url).get_main_option("sqlalchemy.url") == url
