from pathlib import Path

from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    Table,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase

from litewallet.db.base import SCHEMA, Base
from migrations import env
from tests.support import (
    PRIVATE_MARKER,
    copy_migration_environment,
    run_python,
)


def test_alembic_and_declarative_registry_share_metadata() -> None:
    assert issubclass(Base, DeclarativeBase)
    assert isinstance(Base.metadata, MetaData)
    assert env.target_metadata is Base.registry.metadata is Base.metadata
    assert Base.metadata.schema == SCHEMA == 'litewallet'


def test_naming_conventions_resolve_composite_constraints() -> None:
    metadata = MetaData(
        schema=Base.metadata.schema,
        naming_convention=Base.metadata.naming_convention,
    )
    Table(
        'fixture_parent',
        metadata,
        Column('identifier', Integer, primary_key=True),
        Column('part', Integer, primary_key=True),
    )
    child = Table(
        'fixture_child',
        metadata,
        Column('identifier', Integer, primary_key=True),
        Column('part', Integer, primary_key=True),
        Column('parent_id', Integer),
        Column('parent_part', Integer),
        ForeignKeyConstraint(
            ['parent_id', 'parent_part'],
            ['fixture_parent.identifier', 'fixture_parent.part'],
        ),
        UniqueConstraint('parent_id', 'part'),
        CheckConstraint('part >= 0', name='valid_part'),
        Index(None, 'parent_part', 'part'),
    )

    assert child.schema == 'litewallet'
    assert {constraint.name for constraint in child.constraints} == {
        'pk_fixture_child',
        'fk_fixture_child_parent_id_parent_part_fixture_parent',
        'uq_fixture_child_parent_id_part',
        'ck_fixture_child_valid_part',
    }
    assert {index.name for index in child.indexes} == {
        'ix_fixture_child_parent_part_part'
    }


def test_alembic_renders_offline_sql_without_database_credentials(
    tmp_path: Path,
) -> None:
    versions = copy_migration_environment(tmp_path)
    (versions / 'offline_probe.py').write_text(
        """
from alembic import op
from sqlalchemy import Column, Integer

revision = 'offline_probe'
down_revision = None

def upgrade():
    op.create_table(
        'offline_probe', Column('id', Integer), schema='litewallet'
    )
""",
        encoding='utf-8',
    )

    result = run_python(tmp_path, '-m', 'alembic', 'upgrade', 'head', '--sql')

    assert PRIVATE_MARKER not in result.stdout + result.stderr
    assert result.returncode == 0, result.stderr
    assert 'CREATE TABLE litewallet.offline_probe' in result.stdout
    assert 'litewallet.alembic_version' in result.stdout
    assert not result.stderr
