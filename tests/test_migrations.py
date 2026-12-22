import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import psycopg
import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory

pytestmark = pytest.mark.integration
PROJECT_ROOT = Path(__file__).resolve().parents[1]
REVISION_ID = 'abc123'
REVISION_SOURCE = """from alembic import op
import sqlalchemy as sa

revision = 'abc123'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'migration_sample', sa.Column('id', sa.Integer(), primary_key=True)
    )


def downgrade():
    op.drop_table('migration_sample')
"""


@pytest.fixture
def alembic_runner(empty_database, tmp_path):
    settings = empty_database
    env = {
        'POSTGRES_HOST': settings.postgres_host,
        'POSTGRES_PORT': str(settings.postgres_port),
        'POSTGRES_DB': settings.postgres_db,
        'POSTGRES_USER': settings.postgres_user,
        'POSTGRES_PASSWORD': settings.postgres_password.get_secret_value(),
    }

    def run_alembic(*args, config=PROJECT_ROOT / 'alembic.ini'):
        command = [sys.executable, '-m', 'alembic', '-c', str(config), *args]
        result = subprocess.run(
            command,
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        return result.stdout

    return run_alembic


@pytest.fixture
def migration_connection(empty_database):
    settings = empty_database
    with psycopg.connect(
        host=settings.postgres_host,
        port=settings.postgres_port,
        dbname=settings.postgres_db,
        user=settings.postgres_user,
        password=settings.postgres_password.get_secret_value(),
        autocommit=True,
    ) as connection:
        yield connection


def tables(connection):
    rows = connection.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
    ).fetchall()
    return {name for (name,) in rows}


def test_official_migrations_on_empty_database(
    alembic_runner, migration_connection
):
    assert tables(migration_connection) == set()
    for _ in range(2):
        alembic_runner('upgrade', 'head')
        assert tables(migration_connection) == {'alembic_version'}
        assert not migration_connection.execute(
            'SELECT version_num FROM alembic_version'
        ).fetchall()

    alembic_runner('current', '--check-heads')
    alembic_runner('check')


@pytest.fixture
def migration_source(request, tmp_path):
    source = PROJECT_ROOT / 'migrations'
    if not request.param:
        yield source
        return

    with TemporaryDirectory(dir=tmp_path) as directory:
        simulated_source = Path(directory)
        versions = simulated_source / 'versions'
        versions.mkdir()
        for filename in ('env.py', 'script.py.mako'):
            shutil.copy2(source / filename, simulated_source / filename)
        (versions / 'def456.py').write_text(
            REVISION_SOURCE.replace(REVISION_ID, 'def456')
        )
        assert ScriptDirectory(simulated_source).get_heads() == ['def456']
        yield simulated_source


@pytest.fixture
def temporary_alembic_config(tmp_path, migration_source):
    with TemporaryDirectory(dir=tmp_path) as directory:
        root = Path(directory)
        migrations = root / 'migrations'
        versions = migrations / 'versions'
        versions.mkdir(parents=True)
        for filename in ('env.py', 'script.py.mako'):
            shutil.copy2(migration_source / filename, migrations / filename)
        config = root / 'alembic.ini'
        config.write_text(
            (PROJECT_ROOT / 'alembic.ini')
            .read_text()
            .replace(
                'prepend_sys_path = %(here)s',
                f'prepend_sys_path = {PROJECT_ROOT}',
            )
        )
        (versions / f'{REVISION_ID}.py').write_text(REVISION_SOURCE)
        yield config


@pytest.mark.parametrize(
    'migration_source',
    [False, True],
    ids=['project-source', 'simulated-official-revision'],
    indirect=True,
)
def test_temporary_revision_upgrades_and_downgrades(
    alembic_runner, migration_connection, temporary_alembic_config
):
    config = temporary_alembic_config
    assert ScriptDirectory.from_config(Config(config)).get_heads() == [
        REVISION_ID
    ]
    assert tables(migration_connection) == set()
    for _ in range(2):
        alembic_runner('upgrade', 'head', config=config)
        assert tables(migration_connection) == {
            'alembic_version',
            'migration_sample',
        }
        current = alembic_runner('current', '--check-heads', config=config)
        assert REVISION_ID in current

    alembic_runner('downgrade', 'base', config=config)
    assert tables(migration_connection) == {'alembic_version'}
    assert not migration_connection.execute(
        'SELECT version_num FROM alembic_version'
    ).fetchall()
    assert not alembic_runner('current', config=config).strip()
