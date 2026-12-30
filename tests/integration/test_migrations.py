from pathlib import Path
from subprocess import CompletedProcess

import psycopg
import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory

from tests.integration.postgres import API, MIGRATOR, Database
from tests.support import (
    PRIVATE_MARKER,
    PROJECT,
    copy_migration_environment,
    run_python,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def versions(tmp_path: Path) -> Path:
    return copy_migration_environment(tmp_path)


def alembic(
    database: Database,
    cwd: Path,
    *args: str,
    native_logs: bool = False,
) -> CompletedProcess[str]:
    command = ('-m', 'alembic')
    if native_logs:
        command = (
            '-c',
            """
import logging
import sys

from alembic.config import main

root = logging.getLogger()
handler = logging.StreamHandler()
root.addHandler(handler)
main(argv=sys.argv[1:])
assert root.handlers == [handler]
root.warning('alembic-root-still-active')
""",
        )
    result = run_python(
        cwd, *command, *args, env=database.environment(migrator=True)
    )
    output = result.stdout + result.stderr
    if any(
        secret in output
        for secret in (
            PRIVATE_MARKER,
            database.server.migrator_password,
            database.server.api_password,
            database.server.bootstrap_password,
        )
    ):
        pytest.fail('A saída do Alembic contém valor sensível.', pytrace=False)
    return result


def applied_revisions(database: Database) -> set[str]:
    with database.admin() as connection:
        return {
            revision
            for (revision,) in connection.execute(
                'SELECT version_num FROM litewallet.alembic_version'
            )
        }


def write_probe_revision(versions: Path) -> None:
    (versions / 'fixture_probe.py').write_text(
        """
import logging

from alembic import op
from sqlalchemy import Column, Integer

from tests.support import PRIVATE_MARKER

revision = 'fixture_probe'
down_revision = None

def upgrade():
    try:
        raise ValueError(PRIVATE_MARKER)
    except ValueError:
        for namespace in ('sqlalchemy.engine', 'sqlalchemy.pool', 'psycopg'):
            log = logging.getLogger(namespace + '.probe')
            log.exception('driver %s', PRIVATE_MARKER)
    op.create_table(
        'fixture_probe', Column('id', Integer), schema='litewallet'
    )

def downgrade():
    op.drop_table('fixture_probe', schema='litewallet')
""",
        encoding='utf-8',
    )


def test_repository_migrations_apply_and_match_current_heads(
    database: Database, tmp_path: Path
) -> None:
    config = PROJECT / 'alembic.ini'
    history = ScriptDirectory.from_config(Config(str(config)))
    for _ in range(2):
        result = alembic(
            database, tmp_path, '-c', str(config), 'upgrade', 'head'
        )
        assert result.returncode == 0, result.stderr
        assert applied_revisions(database) == set(history.get_heads())

    result = alembic(database, tmp_path, '-c', str(config), 'check')
    assert result.returncode == 0, result.stdout + result.stderr


def test_empty_history_is_repeatable_with_separate_owners_and_grants(
    database: Database, tmp_path: Path, versions: Path
) -> None:
    for _ in range(2):
        result = alembic(database, tmp_path, 'upgrade', 'head')
        assert result.returncode == 0, result.stderr
        assert 'migration.started' in result.stderr
        assert 'migration.completed' in result.stderr
        assert applied_revisions(database) == set()

    with database.admin() as connection:
        owners = connection.execute(
            'SELECT pg_get_userbyid(n.nspowner), pg_get_userbyid(c.relowner) '
            'FROM pg_namespace n JOIN pg_class c ON c.relnamespace = n.oid '
            "WHERE n.nspname = 'litewallet' AND c.relname = 'alembic_version'"
        ).fetchone()
        assert owners == (MIGRATOR, MIGRATOR)
        roles = connection.execute(
            'SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, '
            'rolinherit, rolreplication, rolbypassrls, '
            'EXISTS (SELECT FROM pg_auth_members WHERE member = oid) '
            'FROM pg_roles WHERE rolname IN (%s, %s)',
            (API, MIGRATOR),
        ).fetchall()
        assert (
            roles
            == [(True, False, False, False, False, False, False, False)] * 2
        )
    with database.api() as connection:
        grants = connection.execute(
            "SELECT has_database_privilege(current_database(), 'CONNECT'), "
            "has_database_privilege(current_database(), 'CREATE,TEMP'), "
            "has_schema_privilege('litewallet', 'USAGE'), "
            "has_schema_privilege('litewallet', 'CREATE'), "
            "has_schema_privilege('public', 'CREATE'), "
            "has_table_privilege('litewallet.alembic_version', "
            "'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')"
        ).fetchone()
        assert grants == (True, False, True, False, False, False)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute(
                'SELECT version_num FROM litewallet.alembic_version'
            )
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute('CREATE TABLE litewallet.forbidden (id int)')


def test_autogenerate_detects_only_managed_schema_differences(
    database: Database, tmp_path: Path, versions: Path
) -> None:
    env_path = versions.parent / 'env.py'
    original = env_path.read_text(encoding='utf-8')
    module_list = 'MODEL_MODULES: tuple[str, ...] = ()'
    assert original.count(module_list) == 1
    env_path.write_text(
        original.replace(module_list, "MODEL_MODULES = ('fixture_models',)"),
        encoding='utf-8',
    )
    (tmp_path / 'fixture_models.py').write_text(
        """
from sqlalchemy.orm import Mapped, mapped_column

from litewallet.db.base import Base

class FixtureRecord(Base):
    __tablename__ = 'fixture_record'
    id: Mapped[int] = mapped_column(primary_key=True)

class OutsideModel(Base):
    __tablename__ = 'outside_model'
    __table_args__ = {'schema': 'outside_fixture'}
    id: Mapped[int] = mapped_column(primary_key=True)
""",
        encoding='utf-8',
    )
    with database.admin() as connection:
        connection.execute(
            'CREATE SCHEMA outside_fixture AUTHORIZATION litewallet_migrator'
        )
    with database.migrator() as connection:
        connection.execute('CREATE TABLE outside_fixture.unmanaged (id int)')

    result = alembic(database, tmp_path, 'check')
    assert result.returncode != 0
    assert 'add_table' in result.stdout + result.stderr
    assert 'fixture_record' in result.stdout + result.stderr
    assert 'unmanaged' not in result.stdout + result.stderr
    assert 'outside_model' not in result.stdout + result.stderr

    result = alembic(
        database,
        tmp_path,
        'revision',
        '--autogenerate',
        '--rev-id',
        'fixture_model',
        '-m',
        'fixture model',
    )
    assert result.returncode == 0, result.stderr
    [revision] = versions.glob('*.py')
    source = revision.read_text(encoding='utf-8')
    assert "op.create_table('fixture_record'" in source
    assert "schema='litewallet'" in source
    assert 'unmanaged' not in source
    assert 'outside_model' not in source

    result = alembic(database, tmp_path, 'upgrade', 'head')
    assert result.returncode == 0, result.stderr
    result = alembic(database, tmp_path, 'check')
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'No new upgrade operations detected' in result.stdout
    with database.migrator() as connection:
        assert connection.execute(
            'SELECT count(*) FROM outside_fixture.unmanaged'
        ).fetchone() == (0,)


def test_synthetic_upgrade_downgrade_and_reapply_filter_native_logs(
    database: Database, tmp_path: Path, versions: Path
) -> None:
    write_probe_revision(versions)
    for operation, target, expected in (
        ('upgrade', 'head', {'fixture_probe'}),
        ('downgrade', 'base', set()),
        ('upgrade', 'head', {'fixture_probe'}),
    ):
        result = alembic(
            database, tmp_path, operation, target, native_logs=True
        )
        assert result.returncode == 0, result.stderr
        assert 'alembic-root-still-active' in result.stderr
        assert 'migration.completed' in result.stderr
        assert applied_revisions(database) == expected
        with database.migrator() as connection:
            (table,) = connection.execute(
                "SELECT to_regclass('litewallet.fixture_probe')"
            ).fetchone()
            assert (table is not None) == bool(expected)


def test_failed_migration_rolls_back_ddl_and_keeps_previous_revision(
    database: Database, tmp_path: Path, versions: Path
) -> None:
    write_probe_revision(versions)
    before = alembic(database, tmp_path, 'upgrade', 'fixture_probe')
    assert before.returncode == 0, before.stderr
    (versions / 'broken_probe.py').write_text(
        """
from alembic import op
from sqlalchemy import Column, Integer

from tests.support import PRIVATE_MARKER

revision = 'broken_probe'
down_revision = 'fixture_probe'

def upgrade():
    op.create_table(
        'rollback_probe', Column('id', Integer), schema='litewallet'
    )
    raise RuntimeError(PRIVATE_MARKER)
""",
        encoding='utf-8',
    )
    result = alembic(database, tmp_path, 'upgrade', 'head')
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert 'migration.failed' in output
    assert (
        'Alembic operation failed. Verify the database and revision.' in output
    )
    assert 'Traceback' not in output
    assert 'migration.completed' not in output
    assert applied_revisions(database) == {'fixture_probe'}
    with database.migrator() as connection:
        assert connection.execute(
            "SELECT to_regclass('litewallet.rollback_probe')"
        ).fetchone() == (None,)
