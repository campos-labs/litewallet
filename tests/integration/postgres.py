import json
import os
import re
import secrets
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from tests.support import PROJECT

BOOTSTRAP = 'litewallet_bootstrap'
MIGRATOR = 'litewallet_migrator'
API = 'litewallet_api'
LOOPBACK = '127.0.0.1'
POSTGRES_MAJOR = 17
MAX_TCP_PORT = 65535
DOCKER = ('docker', '--host', 'unix:///var/run/docker.sock')


def clear_libpq_environment(patch: pytest.MonkeyPatch) -> None:
    for key in tuple(os.environ):
        if key.startswith('PG'):
            patch.delenv(key)


@dataclass(frozen=True)
class Postgres:
    port: int
    admin_database: str
    bootstrap_password: str = field(repr=False)
    migrator_password: str = field(repr=False)
    api_password: str = field(repr=False)

    def admin(self, database: str | None = None) -> psycopg.Connection:
        return self.connect(
            database or self.admin_database, BOOTSTRAP, self.bootstrap_password
        )

    def connect(
        self, database: str, role: str, password: str
    ) -> psycopg.Connection:
        return psycopg.connect(
            host=LOOPBACK,
            port=self.port,
            dbname=database,
            user=role,
            password=password,
            sslmode='disable',
            connect_timeout=2,
            autocommit=True,
        )


@dataclass(frozen=True)
class Database:
    server: Postgres
    name: str

    def admin(self) -> psycopg.Connection:
        return self.server.admin(self.name)

    def migrator(self) -> psycopg.Connection:
        return self.server.connect(
            self.name, MIGRATOR, self.server.migrator_password
        )

    def api(self) -> psycopg.Connection:
        return self.server.connect(self.name, API, self.server.api_password)

    def environment(self, *, migrator: bool = False) -> dict[str, str]:
        role, password, prefix = (
            (MIGRATOR, self.server.migrator_password, 'POSTGRES_MIGRATOR')
            if migrator
            else (API, self.server.api_password, 'POSTGRES')
        )
        return {
            'APP_ENV': 'test',
            'POSTGRES_HOST': LOOPBACK,
            'POSTGRES_PORT': str(self.server.port),
            'POSTGRES_DB': self.name,
            'DATABASE_SSLMODE': 'disable',
            f'{prefix}_USER': role,
            f'{prefix}_PASSWORD': password,
        }

    def set_api_access(self, *, allowed: bool) -> None:
        permission = (
            sql.SQL('GRANT CONNECT ON DATABASE {} TO {}')
            if allowed
            else sql.SQL('REVOKE CONNECT ON DATABASE {} FROM {}')
        )
        with self.admin() as connection:
            connection.execute(
                permission.format(
                    sql.Identifier(self.name), sql.Identifier(API)
                )
            )
            if not allowed:
                terminated = connection.execute(
                    'SELECT pg_terminate_backend(pid, 2000) '
                    'FROM pg_stat_activity WHERE datname = current_database() '
                    'AND usename = %s',
                    (API,),
                ).fetchall()
                assert all(success for (success,) in terminated)


def _docker(
    directory: Path, operation: str, *args: str, timeout: int = 30
) -> str:
    try:
        result = subprocess.run(
            [*DOCKER, *args],
            cwd=directory,
            env={
                'PATH': os.environ.get('PATH', os.defpath),
                'DOCKER_CONFIG': str(directory / 'docker'),
                'COMPOSE_DISABLE_ENV_FILE': '1',
            },
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError:
        pytest.fail('PostgreSQL de teste: Docker CLI ausente.', pytrace=False)
    except subprocess.TimeoutExpired:
        pytest.fail(
            f'PostgreSQL de teste: {operation} excedeu {timeout}s.',
            pytrace=False,
        )
    except OSError:
        pytest.fail(
            f'PostgreSQL de teste: falha ao executar Docker ({operation}).',
            pytrace=False,
        )
    if result.returncode:
        pytest.fail(
            f'PostgreSQL de teste: {operation} falhou (código '
            f'{result.returncode}). Verifique o daemon local, o Compose '
            'e a disponibilidade de postgres:17-bookworm.',
            pytrace=False,
        )
    return result.stdout.strip()


def _published_port(directory: Path, project: str, container: str) -> int:
    if not re.fullmatch(r'[0-9a-f]{64}', container):
        pytest.fail(
            'Contêiner PostgreSQL de teste não identificado.', pytrace=False
        )
    description = _docker(
        directory,
        'inspecionar o contêiner',
        'inspect',
        '--format',
        '{{json .Config.Labels}}\n{{json .NetworkSettings.Ports}}',
        container,
    )
    try:
        raw_labels, raw_ports = description.splitlines()
        labels = json.loads(raw_labels)
        [binding] = json.loads(raw_ports)['5432/tcp']
        port = int(binding['HostPort'])
        valid = (
            labels['com.docker.compose.project'] == project
            and labels['com.docker.compose.service'] == 'postgres'
            and binding['HostIp'] == LOOPBACK
            and 0 < port <= MAX_TCP_PORT
        )
    except KeyError, TypeError, ValueError:
        valid = False
    if not valid:
        pytest.fail(
            'PostgreSQL de teste: identidade ou porta publicada inesperada.',
            pytrace=False,
        )
    return port


def _provision_roles(server: Postgres) -> None:
    with pytest.MonkeyPatch.context() as patch:
        clear_libpq_environment(patch)
        try:
            with server.admin() as connection:
                if connection.info.server_version // 10_000 != POSTGRES_MAJOR:
                    pytest.fail(
                        'PostgreSQL de teste requer a versão 17.',
                        pytrace=False,
                    )
                for role, password in (
                    (MIGRATOR, server.migrator_password),
                    (API, server.api_password),
                ):
                    connection.execute(
                        sql.SQL(
                            'CREATE ROLE {} LOGIN NOINHERIT NOSUPERUSER '
                            'NOCREATEDB NOCREATEROLE NOREPLICATION '
                            'NOBYPASSRLS PASSWORD {}'
                        ).format(sql.Identifier(role), sql.Literal(password))
                    )
        except psycopg.Error as error:
            pytest.fail(
                'PostgreSQL de teste: falha ao confirmar a conexão ou criar '
                f'os papéis ({type(error).__name__}).',
                pytrace=False,
            )


@contextmanager
def compose_postgres(directory: Path) -> Iterator[Postgres]:
    project = f'litewallet-test-{secrets.token_hex(8)}'
    admin_database = project.replace('-', '_')
    bootstrap_password = secrets.token_urlsafe(24)
    env_file = directory / 'compose.env'
    env_file.write_text(
        f'LITEWALLET_TEST_ADMIN_DB={admin_database}\n'
        f'LITEWALLET_TEST_BOOTSTRAP_PASSWORD={bootstrap_password}\n',
        encoding='utf-8',
    )
    compose = (
        'compose',
        '--project-name',
        project,
        '--env-file',
        str(env_file),
        '--file',
        str(PROJECT / 'tests/compose.yml'),
    )
    _docker(
        directory, 'verificar o daemon local', 'info', '--format', '{{.ID}}'
    )
    _docker(directory, 'verificar o Compose', *compose, 'version')
    try:
        _docker(
            directory,
            'iniciar o PostgreSQL',
            *compose,
            'up',
            '-d',
            '--wait',
            '--wait-timeout',
            '35',
            timeout=120,
        )
        container = _docker(
            directory,
            'identificar o contêiner',
            *compose,
            'ps',
            '-q',
            'postgres',
        )
        server = Postgres(
            _published_port(directory, project, container),
            admin_database,
            bootstrap_password,
            secrets.token_urlsafe(24),
            secrets.token_urlsafe(24),
        )
        _provision_roles(server)
        yield server
    finally:
        try:
            _docker(directory, 'remover o projeto de teste', *compose, 'down')
        except pytest.fail.Exception:
            _docker(
                directory,
                f'repetir a remoção de {project}',
                *compose,
                'down',
            )


def provision_schema(database: Database) -> None:
    name = sql.Identifier(database.name)
    api = sql.Identifier(API)
    migrator = sql.Identifier(MIGRATOR)
    with database.admin() as connection, connection.transaction():
        connection.execute(
            sql.SQL(
                'REVOKE CONNECT, TEMPORARY ON DATABASE {} FROM PUBLIC'
            ).format(name)
        )
        connection.execute('REVOKE CREATE ON SCHEMA public FROM PUBLIC')
        connection.execute(
            sql.SQL('CREATE SCHEMA litewallet AUTHORIZATION {}').format(
                migrator
            )
        )
        connection.execute(
            sql.SQL('GRANT CONNECT ON DATABASE {} TO {}, {}').format(
                name, api, migrator
            )
        )
        connection.execute(
            sql.SQL('GRANT USAGE ON SCHEMA litewallet TO {}').format(api)
        )
